import asyncio
import hashlib
import logging
import re
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urlparse, urlunparse

from sqlalchemy import select

from app.database import async_session
from app.models.project import Project
from app.models.project_credential import ProjectCredential
from app.models.issue import Issue
from app.models.issue_group import IssueGroup
from app.models.pending_issue import PendingIssue
from app.models.analysis_run import AnalysisRun
from app.models.integration import Integration
from app.models.integration_credential import IntegrationCredential
from app.models.session_processing_log import SessionProcessingLog
from app.services.posthog_client import PostHogClient
from app.services.analyzer import SessionAnalyzer
from app.services.analysis_progress import (
    complete_run_progress,
    fail_run_progress,
    update_run_progress,
)
from app.routers.integrations import get_valid_posthog_token
from app.config import settings as app_settings
from app.services.slack_client import SlackClient
from app.services.llm_client import traced, current_span
from src.posthog_pipeline.client.posthog_client import PipelinePostHogClient
from src.posthog_pipeline.client.types import SessionRecordingMetadata
from src.posthog_pipeline.detection.engine import run_all_detectors, DetectorStats
from src.posthog_pipeline.detection.models import Finding
from src.posthog_pipeline.extraction.models import SessionStreams
from src.posthog_pipeline.extraction.pipeline import extract_all_streams
from src.posthog_pipeline.ingestion.orchestrator import ingest_session_for_analysis
from src.posthog_pipeline.models.rrweb import ParsedBlobEvent
from src.posthog_pipeline.ingestion.session_discovery import (
    build_manual_ui_context,
    discover_sessions,
    DiscoveryTriggerMode,
    SessionDiscoveryContext,
)
from app.models.detector_metric import DetectorRunMetric
from app.models.project_context import ProjectContext
from app.models.feedback_rule import FeedbackRule
from src.posthog_pipeline.filtering.feedback_filter import (
    FeedbackRuleDTO,
    apply_feedback_rules,
    compute_severity_boost,
)
from src.posthog_pipeline.verification.unified_prompt import render_product_context

logger = logging.getLogger(__name__)


@dataclass
class SessionResult:
    session_id: str
    status: str  # "success" | "failed" | "skipped"
    issues: list[dict] = field(default_factory=list)
    error: Optional[str] = None
    duration_ms: Optional[int] = None
    detection_source: Optional[str] = None  # "heuristic" | "llm" | "none" | "skipped"
    replay_url: Optional[str] = None
    detector_stats: list[DetectorStats] = field(default_factory=list)


@dataclass
class ProjectMemory:
    """Loaded product context and feedback rules for a project."""
    product_context_text: Optional[str] = None
    feedback_rules: list[FeedbackRuleDTO] = field(default_factory=list)


async def _load_project_memory(project_id: uuid.UUID, db) -> ProjectMemory:
    """Load product context and active feedback rules from the DB."""
    memory = ProjectMemory()

    ctx_result = await db.execute(
        select(ProjectContext).where(ProjectContext.project_id == project_id)
    )
    ctx = ctx_result.scalar_one_or_none()
    if ctx and ctx.product_description:
        memory.product_context_text = render_product_context(
            ctx.product_description,
        )

    rules_result = await db.execute(
        select(FeedbackRule).where(
            FeedbackRule.project_id == project_id,
            FeedbackRule.active.is_(True),
        )
    )
    for r in rules_result.scalars().all():
        memory.feedback_rules.append(FeedbackRuleDTO(
            id=str(r.id),
            rule_type=r.rule_type,
            signal=r.signal,
            url_pattern=r.url_pattern,
            element_pattern=r.element_pattern,
            source_feedback=r.source_feedback,
            feedback_note=r.feedback_note,
            match_count=r.match_count,
        ))

    return memory


async def _load_project_clients(project_id: str, db):
    """Load project, credentials, and build API clients. Shared by all entry points."""
    result = await db.execute(select(Project).where(Project.id == uuid.UUID(project_id)))
    project = result.scalar_one_or_none()
    if not project:
        raise ValueError(f"Project {project_id} not found")

    credentials_result = await db.execute(
        select(ProjectCredential).where(ProjectCredential.project_id == project.id)
    )
    credentials = credentials_result.scalar_one_or_none()
    if not credentials:
        raise ValueError(f"Project credentials missing for {project_id}")

    oauth_token = await get_valid_posthog_token(project.id, db)
    api_key = oauth_token or credentials.posthog_api_key

    posthog = PostHogClient(
        api_key=api_key,
        host=project.posthog_host,
        project_id=project.posthog_project_id,
    )
    retrieval_client = PipelinePostHogClient(
        api_key=api_key,
        host=project.posthog_host,
        project_id=project.posthog_project_id,
        timeout_seconds=60.0,
    )
    return project, posthog, retrieval_client


# ---------------------------------------------------------------------------
# Cloud Tasks entry point: process a single session
# ---------------------------------------------------------------------------

async def process_single_session(
    project_id: str,
    run_id: str,
    session_id: str,
    detection_mode: str = "unified",
) -> None:
    """Process one session end-to-end. Called by the /internal/process-session endpoint."""
    from app.services.analysis_progress import try_complete_run

    async with async_session() as db:
        try:
            project, posthog, retrieval_client = await _load_project_clients(project_id, db)
            analyzer = SessionAnalyzer()
            memory = await _load_project_memory(project.id, db)

            result_obj = await db.execute(select(AnalysisRun).where(AnalysisRun.id == uuid.UUID(run_id)))
            run = result_obj.scalar_one_or_none()
            if not run:
                logger.error("Analysis run %s not found", run_id)
                return

            recording_meta = await retrieval_client.get_recording(session_id)
            if not recording_meta:
                logger.error("Recording %s not found in PostHog", session_id)
                log = SessionProcessingLog(
                    project_id=project.id,
                    run_id=run.id,
                    session_id=session_id,
                    status="failed",
                    issues_found=0,
                    error_message="Recording not found in PostHog",
                    detection_source=None,
                )
                db.add(log)
                await db.commit()
                await try_complete_run(run_id)
                return

            session_result = await _process_single_recording(
                run_id=run_id,
                posthog_sharing_client=posthog,
                retrieval_client=retrieval_client,
                analyzer=analyzer,
                recording=recording_meta,
                session_index=0,
                session_total=run.sessions_total,
                project_id=project.id,
                detection_mode=detection_mode,
                memory=memory,
            )

            await _persist_session_result(db, session_result, recording_meta, project.id, run)
            await db.commit()

        except Exception as e:
            logger.exception("Failed to process session %s", session_id)
            try:
                log = SessionProcessingLog(
                    project_id=uuid.UUID(project_id),
                    run_id=uuid.UUID(run_id),
                    session_id=session_id,
                    status="failed",
                    issues_found=0,
                    error_message=str(e),
                    detection_source=None,
                )
                db.add(log)
                await db.commit()
            except Exception:
                pass

        # Always try to mark the run as complete if we were the last session
        try:
            await try_complete_run(run_id)
        except Exception:
            logger.exception("Error checking run completion for %s", run_id)


# ---------------------------------------------------------------------------
# Cloud Tasks entry point: discover sessions and enqueue individual tasks
# ---------------------------------------------------------------------------

async def discover_and_enqueue(
    project_id: str,
    run_id: str,
    session_count: int = 25,
    force_reprocess: bool = False,
    session_ids: Optional[list[str]] = None,
    detection_mode: str = "unified",
) -> None:
    """Discover sessions for a run and enqueue Cloud Tasks for each one."""
    from app.services.cloud_tasks import enqueue_process_session

    async with async_session() as db:
        try:
            project, _posthog, retrieval_client = await _load_project_clients(project_id, db)

            result = await db.execute(select(AnalysisRun).where(AnalysisRun.id == uuid.UUID(run_id)))
            run = result.scalar_one_or_none()
            if not run:
                logger.error("Analysis run %s not found", run_id)
                return

            if session_ids:
                logger.info("Discovering %d explicitly selected sessions...", len(session_ids))
                discovery_context = SessionDiscoveryContext(
                    trigger_mode=DiscoveryTriggerMode.ON_DEMAND_SELECTION,
                    session_limit=len(session_ids),
                    selected_session_ids=session_ids,
                    date_from="-30d",
                    min_completed_age_hours=0,
                )
            else:
                logger.info("Discovering up to %d completed recordings...", session_count)
                discovery_context = build_manual_ui_context(
                    session_limit=session_count,
                    date_from="-7d",
                )
            recordings = await discover_sessions(retrieval_client, discovery_context)

            # Dedup: skip sessions already processed successfully
            skipped_duplicates: list[SessionRecordingMetadata] = []
            if not force_reprocess and recordings:
                recording_ids = [r.id for r in recordings]
                existing_result = await db.execute(
                    select(SessionProcessingLog.session_id)
                    .where(
                        SessionProcessingLog.project_id == project.id,
                        SessionProcessingLog.session_id.in_(recording_ids),
                        SessionProcessingLog.status == "success",
                    )
                )
                already_processed = set(existing_result.scalars().all())
                if already_processed:
                    logger.info(
                        "Skipping %d already-processed sessions (force_reprocess=False)",
                        len(already_processed),
                    )
                    new_recordings = []
                    for rec in recordings:
                        if rec.id in already_processed:
                            skipped_duplicates.append(rec)
                        else:
                            new_recordings.append(rec)
                    recordings = new_recordings

            run.sessions_total = len(recordings) + len(skipped_duplicates)
            await db.commit()

            for rec in skipped_duplicates:
                log = SessionProcessingLog(
                    project_id=project.id,
                    run_id=run.id,
                    session_id=rec.id,
                    status="skipped_duplicate",
                    issues_found=0,
                    session_start_time=_parse_ts(rec.start_time),
                    session_end_time=_parse_ts(rec.end_time),
                    session_duration=rec.recording_duration,
                    session_url=rec.start_url,
                    detection_source="skipped",
                )
                db.add(log)
            if skipped_duplicates:
                await db.commit()

            if not recordings:
                logger.info("No eligible sessions found for run %s", run_id)
                run.status = "completed"
                run.completed_at = datetime.now(timezone.utc)
                await db.commit()
                return

            enqueued = 0
            for rec in recordings:
                enqueue_process_session(
                    project_id=project_id,
                    run_id=run_id,
                    session_id=rec.id,
                    detection_mode=detection_mode,
                )
                enqueued += 1

            logger.info(
                "Run %s: discovered %d sessions, skipped %d duplicates, enqueued %d tasks",
                run_id, len(recordings), len(skipped_duplicates), enqueued,
            )

        except Exception as e:
            logger.exception("discover_and_enqueue failed for run %s", run_id)
            fail_run_progress(run_id, error_message=repr(e))
            try:
                result = await db.execute(select(AnalysisRun).where(AnalysisRun.id == uuid.UUID(run_id)))
                run = result.scalar_one_or_none()
                if run:
                    run.status = "failed"
                    run.completed_at = datetime.now(timezone.utc)
                    await db.commit()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Local dev entry point (BackgroundTasks fallback, original batch processing)
# ---------------------------------------------------------------------------

async def process_replays(
    project_id: str,
    run_id: str,
    session_count: int = 25,
    force_reprocess: bool = False,
    session_ids: Optional[list[str]] = None,
    detection_mode: str = "unified",
):
    """Background task: fetch recordings from PostHog, analyze them, save issues.

    Used in local dev when Cloud Tasks is not configured.
    """
    async with async_session() as db:
        try:
            project, posthog, retrieval_client = await _load_project_clients(project_id, db)
            analyzer = SessionAnalyzer()
            memory = await _load_project_memory(project.id, db)

            result = await db.execute(select(AnalysisRun).where(AnalysisRun.id == uuid.UUID(run_id)))
            run = result.scalar_one_or_none()
            if not run:
                logger.error(f"Analysis run {run_id} not found")
                return

            # Phase 0: discovery
            update_run_progress(
                run_id=run_id,
                phase="phase0_discovery",
                message="Phase 0: discovering completed sessions",
                current_session_index=0,
                current_session_total=session_count,
            )
            if session_ids:
                logger.info(f"Discovering {len(session_ids)} explicitly selected sessions...")
                discovery_context = SessionDiscoveryContext(
                    trigger_mode=DiscoveryTriggerMode.ON_DEMAND_SELECTION,
                    session_limit=len(session_ids),
                    selected_session_ids=session_ids,
                    date_from="-30d",
                    min_completed_age_hours=0,
                )
            else:
                logger.info(f"Discovering up to {session_count} completed recordings...")
                discovery_context = build_manual_ui_context(
                    session_limit=session_count,
                    date_from="-7d",
                )
            recordings = await discover_sessions(retrieval_client, discovery_context)

            logger.info(
                "process_replays: discover_sessions returned %d recordings "
                "(session_ids=%s, force_reprocess=%s)",
                len(recordings),
                session_ids,
                force_reprocess,
            )
            for rec in recordings[:5]:
                logger.debug(
                    "  discovered: id=%s ongoing=%s duration=%s start=%s end=%s url=%s",
                    rec.id, rec.ongoing, rec.recording_duration,
                    rec.start_time, rec.end_time, rec.start_url,
                )

            # Dedup: skip sessions already processed successfully
            skipped_duplicates: list[SessionRecordingMetadata] = []
            if not force_reprocess and recordings:
                recording_ids = [r.id for r in recordings]
                existing_result = await db.execute(
                    select(SessionProcessingLog.session_id)
                    .where(
                        SessionProcessingLog.project_id == project.id,
                        SessionProcessingLog.session_id.in_(recording_ids),
                        SessionProcessingLog.status == "success",
                    )
                )
                already_processed = set(existing_result.scalars().all())
                if already_processed:
                    logger.info(
                        "Dedup: %d of %d sessions already processed: %s",
                        len(already_processed), len(recordings),
                        list(already_processed)[:5],
                    )
                    new_recordings = []
                    for rec in recordings:
                        if rec.id in already_processed:
                            skipped_duplicates.append(rec)
                        else:
                            new_recordings.append(rec)
                    recordings = new_recordings

            run.sessions_total = len(recordings) + len(skipped_duplicates)
            await db.commit()

            # Log skipped duplicates
            for rec in skipped_duplicates:
                log = SessionProcessingLog(
                    project_id=project.id,
                    run_id=run.id,
                    session_id=rec.id,
                    status="skipped_duplicate",
                    issues_found=0,
                    session_start_time=_parse_ts(rec.start_time),
                    session_end_time=_parse_ts(rec.end_time),
                    session_duration=rec.recording_duration,
                    session_url=rec.start_url,
                    detection_source="skipped",
                )
                db.add(log)
            if skipped_duplicates:
                await db.commit()

            total_issues_found = 0
            if not recordings:
                logger.warning(
                    "process_replays: no eligible sessions after discovery + dedup "
                    "(run_id=%s, project_id=%s)",
                    run_id, project_id,
                )
                update_run_progress(
                    run_id=run_id,
                    phase="phase0_discovery",
                    message="No eligible sessions found after discovery filters",
                    current_session_index=0,
                    current_session_total=0,
                )

            # Process recordings in batches
            batch_size = 3
            for i in range(0, len(recordings), batch_size):
                batch = recordings[i:i + batch_size]

                tasks = [
                    _process_single_recording(
                        run_id=run_id,
                        posthog_sharing_client=posthog,
                        retrieval_client=retrieval_client,
                        analyzer=analyzer,
                        recording=rec,
                        session_index=i + idx + 1,
                        session_total=len(recordings),
                        project_id=project.id,
                        detection_mode=detection_mode,
                        memory=memory,
                    )
                    for idx, rec in enumerate(batch)
                ]
                results = await asyncio.gather(*tasks, return_exceptions=True)

                for idx, result in enumerate(results):
                    rec = batch[idx]

                    if isinstance(result, Exception):
                        logger.error(f"Error processing recording: {result}")
                        log = SessionProcessingLog(
                            project_id=project.id,
                            run_id=run.id,
                            session_id=rec.id,
                            status="failed",
                            issues_found=0,
                            error_message=str(result),
                            session_start_time=_parse_ts(rec.start_time),
                            session_end_time=_parse_ts(rec.end_time),
                            session_duration=rec.recording_duration,
                            session_url=rec.start_url,
                            detection_source=None,
                        )
                        db.add(log)
                    elif isinstance(result, SessionResult):
                        await _persist_session_result(db, result, rec, project.id, run)
                        total_issues_found += len(result.issues)

                run.sessions_processed = min(i + batch_size, len(recordings)) + len(skipped_duplicates)
                run.issues_found = total_issues_found
                await db.commit()

                batch_had_errors = any(isinstance(r, Exception) for r in results)
                await asyncio.sleep(5.0 if batch_had_errors else 0.5)

            # Mark as completed
            run.status = "completed"
            run.completed_at = datetime.now(timezone.utc)
            run.issues_found = total_issues_found
            run.sessions_processed = len(recordings) + len(skipped_duplicates)
            await db.commit()

            # Send Slack notifications if configured
            try:
                update_run_progress(
                    run_id=run_id,
                    phase="notifying",
                    message="Sending integration notifications",
                    current_session_index=len(recordings),
                    current_session_total=len(recordings),
                )
                new_issues_result = await db.execute(
                    select(Issue)
                    .where(Issue.project_id == project.id)
                    .where(Issue.created_at >= run.started_at)
                )
                new_issues = list(new_issues_result.scalars().all())
                await _send_slack_notifications(
                    project.id, len(recordings), new_issues, db
                )
            except Exception as e:
                logger.error(f"Slack notification failed: {e}")

            logger.info(
                f"Analysis complete: {len(recordings)} sessions processed, "
                f"{len(skipped_duplicates)} skipped (duplicate), "
                f"{total_issues_found} issues found"
            )
            complete_run_progress(run_id, issues_found=total_issues_found)

        except Exception as e:
            logger.exception("Analysis failed")
            fail_run_progress(run_id, error_message=repr(e))
            try:
                result = await db.execute(select(AnalysisRun).where(AnalysisRun.id == uuid.UUID(run_id)))
                run = result.scalar_one_or_none()
                if run:
                    run.status = "failed"
                    run.completed_at = datetime.now(timezone.utc)
                    await db.commit()
            except Exception:
                pass


async def _persist_session_result(
    db, session_result: SessionResult, recording: SessionRecordingMetadata,
    project_id: uuid.UUID, run: AnalysisRun,
) -> None:
    """Write a SessionResult to the database (issues, logs, metrics)."""
    if session_result.status != "failed":
        project = await db.get(Project, project_id)
        for issue_dict in session_result.issues:
            if project and project.review_required:
                pending_dict = {
                    k: v for k, v in issue_dict.items()
                    if k not in ("status", "linear_issue_id", "group_id")
                }
                pending_dict["recording_metadata"] = recording.model_dump(mode="json")
                pending = PendingIssue(**pending_dict)
                db.add(pending)
            else:
                issue = Issue(**issue_dict)
                db.add(issue)
                await db.flush()
                await _upsert_issue_group(db, issue, issue_dict, recording)

    log = SessionProcessingLog(
        project_id=project_id,
        run_id=run.id,
        session_id=session_result.session_id,
        status=session_result.status,
        issues_found=len(session_result.issues),
        error_message=session_result.error,
        session_start_time=_parse_ts(recording.start_time),
        session_end_time=_parse_ts(recording.end_time),
        session_duration=recording.recording_duration,
        session_url=recording.start_url,
        replay_url=session_result.replay_url,
        processing_duration_ms=session_result.duration_ms,
        detection_source=session_result.detection_source,
    )
    db.add(log)

    for ds in session_result.detector_stats:
        db.add(DetectorRunMetric(
            run_id=run.id,
            project_id=project_id,
            session_id=session_result.session_id,
            detector_name=ds.detector_name,
            findings_raw_count=ds.findings_count,
            findings_deduped_count=ds.findings_deduped_count,
            signals=ds.signals,
            severity_counts=ds.severity_counts,
            execution_time_ms=ds.execution_time_ms,
            error=ds.error,
        ))


async def _send_slack_notifications(
    project_id, sessions_processed: int, all_issues: list, db
) -> None:
    """Send Slack notifications if auto_notify is enabled."""
    result = await db.execute(
        select(Integration)
        .where(Integration.project_id == project_id)
        .where(Integration.type == "slack")
    )
    integration = result.scalar_one_or_none()
    if not integration:
        return

    creds_result = await db.execute(
        select(IntegrationCredential)
        .where(IntegrationCredential.project_id == project_id)
        .where(IntegrationCredential.type == "slack")
    )
    credentials = creds_result.scalar_one_or_none()
    if not credentials:
        return

    config = credentials.config or {}
    if not config.get("auto_notify"):
        return

    bot_token = config.get("bot_token", "")
    channel_id = config.get("channel_id", "")
    if not bot_token or not channel_id:
        return

    client = SlackClient(bot_token, channel_id)

    dashboard_url = f"{app_settings.FRONTEND_URL}/dashboard"
    await client.send_analysis_summary(sessions_processed, all_issues, dashboard_url=dashboard_url)

    notify_severities = config.get("notify_severities", ["critical", "high"])
    matching = [
        i for i in all_issues if i.severity in notify_severities
    ][:5]
    for issue in matching:
        await client.send_critical_alert(issue)


_SEVERITY_RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}
_RANK_SEVERITY = {v: k for k, v in _SEVERITY_RANK.items()}
_ESCALATION_THRESHOLDS = [(50, "critical"), (15, "high"), (5, "medium")]


def _auto_escalate(current_severity: str, session_count: int) -> str:
    """Return the new severity, never downgrading from *current_severity*."""
    current_rank = _SEVERITY_RANK.get(current_severity, 1)
    new_rank = current_rank
    for threshold, sev in _ESCALATION_THRESHOLDS:
        if session_count >= threshold:
            new_rank = max(new_rank, _SEVERITY_RANK[sev])
            break
    return _RANK_SEVERITY.get(new_rank, current_severity)


async def _upsert_issue_group(
    db,
    issue: Issue,
    issue_dict: dict,
    recording: SessionRecordingMetadata,
) -> None:
    """Create or update an IssueGroup row for the given issue occurrence."""
    fingerprint = issue_dict.get("fingerprint")
    if not fingerprint:
        return

    project_id = issue.project_id
    now = datetime.now(timezone.utc)
    person_label = _person_display(recording)
    occurrence_count = (issue_dict.get("technical_details") or {}).get("occurrence_count", 1)

    result = await db.execute(
        select(IssueGroup).where(
            IssueGroup.project_id == project_id,
            IssueGroup.fingerprint == fingerprint,
        )
    )
    group = result.scalar_one_or_none()

    if group:
        group.last_seen = now
        group.occurrence_count = (group.occurrence_count or 0) + occurrence_count
        group.session_count = (group.session_count or 0) + 1
        group.sample_replay_url = issue_dict.get("replay_url") or group.sample_replay_url

        users: list = group.affected_users or []
        if person_label and person_label not in users:
            users = users + [person_label]
            group.affected_users = users

        samples: list = group.sample_session_ids or []
        sid = issue_dict.get("session_id")
        if sid and sid not in samples:
            samples = (samples + [sid])[-10:]
            group.sample_session_ids = samples

        group.severity = _auto_escalate(group.severity, group.session_count)
    else:
        group = IssueGroup(
            project_id=project_id,
            fingerprint=fingerprint,
            type=issue_dict.get("type", "unknown"),
            severity=issue_dict.get("severity", "medium"),
            title=_normalize_group_title(issue_dict.get("title", ""))[:500],
            description=issue_dict.get("description"),
            affected_element=issue_dict.get("affected_element"),
            first_seen=now,
            last_seen=now,
            occurrence_count=occurrence_count,
            session_count=1,
            affected_users=[person_label] if person_label else [],
            sample_session_ids=[issue_dict["session_id"]],
            sample_replay_url=issue_dict.get("replay_url"),
            status="open",
            source=issue_dict.get("source"),
        )
        db.add(group)
        await db.flush()

    issue.group_id = group.id


def _llm_issues_to_issue_dicts(
    llm_issues: list[dict],
    *,
    project_id: uuid.UUID,
    session_id: str,
    embed_url: Optional[str],
    embed_token: Optional[str],
    blob_events_count: int,
    session_metadata: dict,
    detection_source: str = "unified",
) -> list[dict]:
    """Convert LLM-produced issue dicts into Issue-compatible dicts."""
    results: list[dict] = []
    for issue_data in llm_issues:
        issue_type = issue_data.get("type", "unknown")
        title = (issue_data.get("title") or "")[:500]
        affected = issue_data.get("affected_element")
        replay_ts_ms = issue_data.get("replay_timestamp_ms")

        if issue_type == "unknown":
            logger.warning("Rejecting issue with type 'unknown': %s", title or "(no title)")
            continue
        if not title or title == "Untitled Issue":
            logger.warning("Rejecting issue without descriptive title (type=%s)", issue_type)
            continue
        if replay_ts_ms is None:
            logger.warning("Rejecting issue without replay_timestamp_ms: %s", title)
            continue

        tech = {
            "raw_analysis": issue_data.get("technical_details", ""),
            "blob_events_count": blob_events_count,
            "source": detection_source,
        }
        if replay_ts_ms is not None:
            tech["replay_timestamp_ms"] = replay_ts_ms
            total_secs = int(replay_ts_ms) // 1000
            mins, secs = divmod(total_secs, 60)
            tech["replay_timestamp"] = f"{mins}m {secs}s"

        results.append({
            "project_id": project_id,
            "session_id": session_id,
            "type": issue_type,
            "severity": issue_data.get("severity", "medium"),
            "title": title,
            "description": issue_data.get("description"),
            "affected_element": affected,
            "user_journey": issue_data.get("user_journey", []),
            "technical_details": tech,
            "replay_url": embed_url,
            "replay_embed_token": embed_token,
            "session_metadata": session_metadata,
            "fingerprint": _compute_fingerprint(
                issue_type, issue_type, None, affected,
            ),
            "source": f"unified:{detection_source}",
        })
    return results


@traced
async def _process_single_recording(
    run_id: str,
    posthog_sharing_client: PostHogClient,
    retrieval_client: PipelinePostHogClient,
    analyzer: SessionAnalyzer,
    recording: SessionRecordingMetadata,
    session_index: int,
    session_total: int,
    project_id: uuid.UUID,
    detection_mode: str = "unified",
    memory: Optional[ProjectMemory] = None,
) -> SessionResult:
    """Process a single recording through the unified detection pipeline."""
    from app.services.llm_client import create_llm_client
    from src.posthog_pipeline.detection.clustering import cluster_findings
    from src.posthog_pipeline.rendering.frame_capture import (
        capture_cluster_frames,
        capture_navigation_frames,
    )
    from src.posthog_pipeline.verification.unified_analyzer import (
        analyze_clusters,
        analyze_general,
    )

    session_id = recording.id
    logger.info(f"Processing session: {session_id}")
    t_start = time.monotonic()

    span = current_span()
    span.log(
        metadata={
            "session_id": session_id,
            "project_id": str(project_id),
            "run_id": run_id,
            "detection_mode": detection_mode,
            "session_url": recording.start_url,
            "session_duration_s": recording.recording_duration,
        }
    )

    try:
        # Phase 1: Ingestion
        update_run_progress(
            run_id=run_id,
            phase="phase1_ingestion",
            message=f"Phase 1: ingesting session {session_index}/{session_total}",
            current_session_id=session_id,
            current_session_index=session_index,
            current_session_total=session_total,
        )
        ingestion_result = await ingest_session_for_analysis(
            client=retrieval_client,
            recording=recording,
        )
        events = ingestion_result.analyzer_events
        parity = ingestion_result.parity_diagnostics
        parity_capture_enabled = bool(ingestion_result.blob_events)
        if parity is not None:
            logger.info(
                "Session %s parity diagnostics: windows=%d, events=%d, full=%d, meta=%d, "
                "synthetic_meta=%d, dropped_duplicates=%d, replayable=%s",
                session_id,
                parity.total_windows,
                parity.total_events,
                parity.total_full_snapshots,
                parity.total_meta,
                parity.synthetic_meta_added,
                parity.duplicate_events_dropped,
                parity.is_replayable,
            )
            parity_capture_enabled = parity.is_replayable

        if not parity_capture_enabled:
            logger.warning(
                "Session %s: parity diagnostics indicate non-replayable snapshot stream; "
                "frame capture will be skipped",
                session_id,
            )

        if not events and not ingestion_result.blob_events:
            elapsed = int((time.monotonic() - t_start) * 1000)
            if ingestion_result.ingestion_failed:
                logger.warning(f"Ingestion failed for session {session_id}, marking as failed_ingestion")
                return SessionResult(
                    session_id=session_id,
                    status="failed_ingestion",
                    error="Ingestion produced no data due to API errors",
                    duration_ms=elapsed,
                    detection_source=None,
                )
            logger.info(f"No events found for session {session_id}, skipping")
            return SessionResult(
                session_id=session_id,
                status="skipped",
                duration_ms=elapsed,
                detection_source="skipped",
            )

        session_duration = recording.recording_duration or 0
        if session_duration < 30:
            elapsed = int((time.monotonic() - t_start) * 1000)
            logger.info("Session %s: skipping — too short (%.1fs < 30s)", session_id, session_duration)
            return SessionResult(
                session_id=session_id,
                status="skipped",
                duration_ms=elapsed,
                detection_source="too_short",
            )

        embed_token = None
        embed_url = None
        try:
            embed_token = await posthog_sharing_client.enable_sharing(session_id)
            if embed_token:
                embed_url = posthog_sharing_client.get_embed_url(embed_token)
        except Exception as e:
            logger.debug("Could not enable sharing for %s (falling back to direct URL): %s", session_id, e)
        if not embed_url:
            embed_url = posthog_sharing_client.get_direct_replay_url(session_id)

        # Phase 2: Extract typed streams
        update_run_progress(
            run_id=run_id,
            phase="phase2_extraction",
            message=f"Phase 2: extracting event streams {session_index}/{session_total}",
            current_session_id=session_id,
            current_session_index=session_index,
            current_session_total=session_total,
        )
        streams = extract_all_streams(
            ingestion_result.blob_events,
            query_events=events,
        )

        # Phase 3: Run all heuristic detectors (signal generators)
        update_run_progress(
            run_id=run_id,
            phase="phase3_detection",
            message=f"Phase 3: running detectors {session_index}/{session_total}",
            current_session_id=session_id,
            current_session_index=session_index,
            current_session_total=session_total,
        )
        detection_result = run_all_detectors(streams, query_events=events)
        raw_findings = detection_result.findings
        detector_stats = detection_result.detector_stats
        all_findings = _dedup_findings(raw_findings)

        deduped_by_detector: dict[str, int] = defaultdict(int)
        for f in all_findings:
            deduped_by_detector[f.detector] += 1
        for stats in detector_stats:
            stats.findings_deduped_count = deduped_by_detector.get(stats.detector_name, 0)

        if memory and memory.feedback_rules:
            filter_result = apply_feedback_rules(all_findings, memory.feedback_rules)
            all_findings = filter_result.findings
            logger.info(
                "Session %s: feedback filter removed %d, deprioritized %d findings",
                session_id, filter_result.suppressed_count, filter_result.deprioritized_count,
            )

        logger.info(
            "Session %s: detectors produced %d findings (%d after dedup)",
            session_id, len(raw_findings), len(all_findings),
        )

        session_duration = recording.recording_duration or 0
        pages = ", ".join([
            e.get("properties", {}).get("$current_url", "")
            for e in (events or []) if e.get("event") == "$pageview"
        ][:10]) or "Unknown"

        person_label = _person_display(recording)
        session_meta = {
            "duration": recording.recording_duration,
            "start_time": recording.start_time,
            "end_time": recording.end_time,
            "click_count": recording.click_count,
            "keypress_count": recording.keypress_count,
            "person": person_label,
            "console_error_count": recording.console_error_count,
            "start_url": recording.start_url,
            "activity_score": recording.activity_score,
        }
        session_start_ms = _session_start_epoch_ms(session_meta)

        llm_client = create_llm_client()
        llm_issues: list[dict] = []
        detection_source = "none"

        if all_findings:
            # --- Main path: signal-guided analysis ---
            clusters = cluster_findings(all_findings, session_start_ms=session_start_ms)
            logger.info(
                "Session %s: %d findings clustered into %d groups",
                session_id, len(all_findings), len(clusters),
            )

            # Capture frames per cluster
            update_run_progress(
                run_id=run_id,
                phase="phase4_frame_capture",
                message=f"Phase 4: capturing frames for {len(clusters)} clusters {session_index}/{session_total}",
                current_session_id=session_id,
                current_session_index=session_index,
                current_session_total=session_total,
            )
            try:
                if parity_capture_enabled:
                    cluster_frames = await capture_cluster_frames(
                        ingestion_result.blob_events, clusters,
                    )
                else:
                    cluster_frames = {}
            except Exception:
                logger.exception("Session %s: cluster frame capture failed, proceeding without frames", session_id)
                cluster_frames = {}

            # LLM analysis per cluster (timeline scoped per cluster)
            update_run_progress(
                run_id=run_id,
                phase="phase5_llm_analysis",
                message=f"Phase 5: LLM analysis of {len(clusters)} clusters {session_index}/{session_total}",
                current_session_id=session_id,
                current_session_index=session_index,
                current_session_total=session_total,
            )
            llm_issues = await analyze_clusters(
                clusters=clusters,
                cluster_frames=cluster_frames,
                raw_events=events,
                session_duration=session_duration,
                session_start_ms=session_start_ms,
                llm_client=llm_client,
                product_context=memory.product_context_text if memory else None,
                feedback_rules=memory.feedback_rules if memory else None,
                session_id=session_id,
            )
            if llm_issues:
                detection_source = "unified"
        else:
            # --- Fallback: general LLM scan with navigation screenshots ---
            logger.info("Session %s: no heuristic signals, running general LLM fallback", session_id)

            events_timeline = analyzer.format_events_timeline(events) if events else "No events recorded"
            console_errors = analyzer.extract_console_errors(events) if events else "None"
            network_failures = analyzer.extract_network_failures(events) if events else "None"

            update_run_progress(
                run_id=run_id,
                phase="phase4_fallback_capture",
                message=f"Phase 4: capturing navigation screenshots {session_index}/{session_total}",
                current_session_id=session_id,
                current_session_index=session_index,
                current_session_total=session_total,
            )
            try:
                if parity_capture_enabled:
                    frames = await capture_navigation_frames(
                        ingestion_result.blob_events,
                        streams.navigation,
                    )
                else:
                    frames = []
            except Exception:
                logger.exception("Session %s: nav frame capture failed", session_id)
                frames = []

            update_run_progress(
                run_id=run_id,
                phase="phase5_llm_fallback",
                message=f"Phase 5: general LLM analysis {session_index}/{session_total}",
                current_session_id=session_id,
                current_session_index=session_index,
                current_session_total=session_total,
            )
            llm_issues = await analyze_general(
                frames=frames,
                events_timeline=events_timeline,
                console_errors=console_errors,
                network_failures=network_failures,
                session_duration=session_duration,
                pages=pages,
                llm_client=llm_client,
                product_context=memory.product_context_text if memory else None,
            )
            if llm_issues:
                detection_source = "unified_fallback"

        # Convert LLM issues to issue dicts
        issue_dicts = _llm_issues_to_issue_dicts(
            llm_issues,
            project_id=project_id,
            session_id=session_id,
            embed_url=embed_url,
            embed_token=embed_token,
            blob_events_count=ingestion_result.blob_events_count,
            session_metadata=session_meta,
            detection_source=detection_source,
        )

        if issue_dicts:
            from src.posthog_pipeline.verification.issue_filter import filter_top_session_issues
            update_run_progress(
                run_id=run_id,
                phase="phase6_issue_filtering",
                message=f"Phase 6: filtering top issues {session_index}/{session_total}",
                current_session_id=session_id,
                current_session_index=session_index,
                current_session_total=session_total,
            )
            issue_dicts = await filter_top_session_issues(issue_dicts, llm_client)

        elapsed = int((time.monotonic() - t_start) * 1000)
        logger.info(f"Session {session_id}: found {len(issue_dicts)} issues in {elapsed}ms")
        return SessionResult(
            session_id=session_id,
            status="success",
            issues=issue_dicts,
            duration_ms=elapsed,
            detection_source=detection_source,
            replay_url=embed_url,
            detector_stats=detector_stats,
        )

    except Exception as e:
        elapsed = int((time.monotonic() - t_start) * 1000)
        logger.error(f"Error processing session {session_id}: {e}")
        return SessionResult(
            session_id=session_id,
            status="failed",
            error=str(e),
            duration_ms=elapsed,
        )


def _dedup_findings(findings: list[Finding]) -> list[Finding]:
    """Collapse duplicate findings within a single session.

    Groups by (detector, signal, evidence.url) and keeps the first
    occurrence.  The surviving finding gets an ``_occurrence_count``
    attribute so downstream code can record how many duplicates were
    collapsed.
    """
    groups: dict[tuple[str, str, str | None], list[Finding]] = defaultdict(list)
    for f in findings:
        key = (f.detector, f.signal, f.evidence.url)
        groups[key].append(f)

    deduped: list[Finding] = []
    for group in groups.values():
        first = group[0]
        first._occurrence_count = len(group)  # type: ignore[attr-defined]
        deduped.append(first)

    deduped.sort(key=lambda f: f.timestamp)
    return deduped


def _session_start_epoch_ms(session_metadata: dict) -> Optional[int]:
    """Parse session start_time into epoch milliseconds, or None on failure."""
    raw = session_metadata.get("start_time")
    if not raw:
        return None
    try:
        st = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        return int(st.timestamp() * 1000)
    except (ValueError, AttributeError, TypeError):
        return None


def _findings_to_issue_dicts(
    findings: list[Finding],
    *,
    project_id: uuid.UUID,
    session_id: str,
    embed_url: Optional[str],
    embed_token: Optional[str],
    blob_events_count: int,
    session_metadata: dict,
    source_prefix: str = "heuristic",
    feedback_rules: list[FeedbackRuleDTO] | None = None,
) -> list[dict]:
    """Convert Finding objects into Issue-compatible dicts."""
    session_start_ms = _session_start_epoch_ms(session_metadata)

    results: list[dict] = []
    for f in findings:
        evidence = f.evidence.model_dump(mode="json")
        affected = evidence.get("text_content") or evidence.get("url")
        title = f.description[:500]
        occurrence_count = getattr(f, "_occurrence_count", 1)

        severity = f.severity
        if feedback_rules:
            severity = compute_severity_boost(f.signal, severity, feedback_rules)

        tech = {
            "signal": f.signal,
            "category": f.category,
            "confidence": f.confidence,
            "confidence_tier": f.confidence_tier,
            "verification_status": f.verification_status,
            "verification_explanation": f.verification_explanation,
            "evidence": evidence,
            "blob_events_count": blob_events_count,
            "occurrence_count": occurrence_count,
            "source": source_prefix,
        }

        if session_start_ms is not None and f.timestamp > 0:
            offset_ms = max(0, f.timestamp - session_start_ms)
            tech["replay_timestamp_ms"] = offset_ms
            total_secs = offset_ms // 1000
            mins, secs = divmod(total_secs, 60)
            tech["replay_timestamp"] = f"{mins}m {secs}s"

        results.append({
            "project_id": project_id,
            "session_id": session_id,
            "type": f.detector,
            "severity": severity,
            "title": title,
            "description": f.description,
            "affected_element": affected,
            "user_journey": [],
            "technical_details": tech,
            "replay_url": embed_url,
            "replay_embed_token": embed_token,
            "session_metadata": session_metadata,
            "fingerprint": _compute_fingerprint(
                f.detector, f.signal, evidence.get("url"), affected,
            ),
            "source": f"{source_prefix}:{f.detector}",
        })
    return results


def _person_display(recording: SessionRecordingMetadata) -> Optional[str]:
    person = recording.person
    if person is None:
        return None
    if person.name:
        return person.name
    distinct_ids = person.distinct_ids
    if isinstance(distinct_ids, list) and distinct_ids:
        return str(distinct_ids[0])
    if isinstance(distinct_ids, str):
        return distinct_ids
    return None


_DYNAMIC_SEGMENT_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"  # UUIDs
    r"|\d{6,}"  # long numeric IDs
    r"|[0-9a-f]{24,}",  # mongo-style hex IDs
    re.IGNORECASE,
)


def _normalize_url(url: Optional[str]) -> str:
    """Strip query/fragment and replace dynamic path segments with placeholders."""
    if not url:
        return ""
    try:
        parsed = urlparse(url)
        path = _DYNAMIC_SEGMENT_RE.sub("*", parsed.path)
        return urlunparse((parsed.scheme, parsed.netloc, path, "", "", ""))
    except Exception:
        return url or ""


_SESSION_NUMERIC_RE = re.compile(
    r"\bfor\s+[\d,.]+\s*(?:seconds?|s|milliseconds?|ms|minutes?|min)\b",
    re.IGNORECASE,
)
_TRAILING_NUMERIC_RE = re.compile(
    r"\b[\d,.]+\s*(?:seconds?|s|milliseconds?|ms|minutes?|min|bytes?|KB|MB|GB)\b",
    re.IGNORECASE,
)


def _normalize_group_title(title: str) -> str:
    """Strip session-specific numeric values from a title for group display.

    Individual issue titles keep their specifics; this is only applied when
    setting the canonical IssueGroup title so it stays meaningful across
    multiple occurrences / sessions.
    """
    result = _SESSION_NUMERIC_RE.sub("", title)
    result = _TRAILING_NUMERIC_RE.sub("", result)
    result = re.sub(r"\s{2,}", " ", result).strip(" .,;:-")
    return result or title


def _compute_fingerprint(
    issue_type: str,
    signal: str,
    url: Optional[str],
    affected_element: Optional[str],
) -> str:
    """Stable hash so the same logical bug across sessions shares a fingerprint."""
    if issue_type == "performance":
        return hashlib.sha256(b"performance|general").hexdigest()[:16]

    normalized_url = _normalize_url(url)
    parts = f"{issue_type}|{signal}|{normalized_url}|{affected_element or ''}"
    return hashlib.sha256(parts.encode()).hexdigest()[:16]


def _parse_ts(value: Optional[str]) -> Optional[datetime]:
    """Best-effort parse of an ISO timestamp string from PostHog."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None
