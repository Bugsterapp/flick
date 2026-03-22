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

import sentry_sdk
from sqlalchemy import select

from app.database import async_session, db_retry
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
    mark_run_failed,
    update_run_progress,
)
from app.routers.integrations import get_valid_posthog_token
from app.config import settings as app_settings
from app.services.slack_client import SlackClient
from app.services.llm_client import traced, current_span
from src.posthog_pipeline.client.posthog_client import PipelinePostHogClient, PostHogPermissionError
from src.posthog_pipeline.client.types import SessionDiscoveryFilters, SessionRecordingMetadata
from src.posthog_pipeline.detection.engine import run_all_detectors, DetectorStats
from src.posthog_pipeline.detection.models import Finding
from src.posthog_pipeline.extraction.models import SessionStreams
from src.posthog_pipeline.extraction.pipeline import extract_all_streams
from src.posthog_pipeline.ingestion.orchestrator import ingest_session_for_analysis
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


async def _log_session_failure(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    session_id: str,
    error_message: str,
) -> None:
    async def _do_log(db):
        db.add(
            SessionProcessingLog(
                project_id=project_id,
                run_id=run_id,
                session_id=session_id,
                status="failed",
                issues_found=0,
                error_message=error_message,
                detection_source=None,
            )
        )

    await db_retry(_do_log)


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


async def _flag_project_posthog_error(project_id: uuid.UUID, error_message: str) -> None:
    """Set posthog_status to 'error' on the project so the dashboard shows a warning."""
    try:
        async def _do_flag(db):
            project = await db.get(Project, project_id)
            if project:
                project.posthog_status = "error"
                project.posthog_status_message = error_message
        await db_retry(_do_flag)
    except Exception as e:
        sentry_sdk.capture_exception(e)
        logger.error("Failed to flag PostHog error on project %s: %s", project_id, e)


# ---------------------------------------------------------------------------
# Cloud Tasks entry point: process a single session
# ---------------------------------------------------------------------------

async def process_single_session(
    project_id: str,
    run_id: str,
    session_id: str,
    detection_mode: str = "unified",
    custom_event: Optional[str] = None,
    investigation_context: Optional[str] = None,
) -> None:
    """Process one session end-to-end. Called by the /internal/process-session endpoint."""
    from app.services.analysis_progress import try_complete_run

    project_uuid = uuid.UUID(project_id)
    run_uuid = uuid.UUID(run_id)

    try:
        async with async_session() as db:
            project, posthog, retrieval_client = await _load_project_clients(project_id, db)
            analyzer = SessionAnalyzer()
            memory = await _load_project_memory(project.id, db)

            result_obj = await db.execute(select(AnalysisRun).where(AnalysisRun.id == run_uuid))
            run = result_obj.scalar_one_or_none()
            if not run:
                logger.error("Analysis run %s not found", run_id)
                return
            sessions_total = run.sessions_total

        recording_meta = await retrieval_client.get_recording(session_id)
        if not recording_meta:
            logger.error("Recording %s not found in PostHog", session_id)
            await _log_session_failure(
                project_id=project.id,
                run_id=run_uuid,
                session_id=session_id,
                error_message="Recording not found in PostHog",
            )
            await try_complete_run(run_id)
            return

        session_result = await _process_single_recording(
            run_id=run_id,
            posthog_sharing_client=posthog,
            retrieval_client=retrieval_client,
            analyzer=analyzer,
            recording=recording_meta,
            session_index=0,
            session_total=sessions_total,
            project_id=project.id,
            detection_mode=detection_mode,
            memory=memory,
            custom_event=custom_event,
            investigation_context=investigation_context,
        )

        async def _do_persist(db):
            run = await db.get(AnalysisRun, run_uuid)
            if not run:
                logger.error("Analysis run %s disappeared before persistence", run_id)
                return
            await _persist_session_result(db, session_result, recording_meta, project.id, run)

        await db_retry(_do_persist)

    except PostHogPermissionError as e:
        sentry_sdk.capture_exception(e)
        logger.error("PostHog permission error for project %s: %s", project_id, e)
        error_msg = f"PostHog API key error: missing '{e.scope_hint}' permission. Please update your API key in PostHog."
        await _flag_project_posthog_error(project_uuid, error_msg)
        if not await mark_run_failed(run_id, error_message=error_msg):
            fail_run_progress(run_id, error_message=error_msg)

    except Exception as e:
        sentry_sdk.capture_exception(e)
        logger.exception("Failed to process session %s", session_id)
        try:
            await _log_session_failure(
                project_id=project_uuid,
                run_id=run_uuid,
                session_id=session_id,
                error_message=str(e),
            )
        except Exception as db_err:
            sentry_sdk.capture_exception(db_err)

    # Always try to mark the run as complete if we were the last session
    try:
        await try_complete_run(run_id)
    except Exception as e:
        sentry_sdk.capture_exception(e)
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
    filters: Optional[dict] = None,
    custom_event: Optional[str] = None,
    investigation_context: Optional[str] = None,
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

            parsed_filters = (
                SessionDiscoveryFilters.model_validate(filters)
                if filters
                else None
            )

            already_processed: set[str] = set()
            if not force_reprocess:
                existing_result = await db.execute(
                    select(SessionProcessingLog.session_id)
                    .where(
                        SessionProcessingLog.project_id == project.id,
                        SessionProcessingLog.status == "success",
                    )
                )
                already_processed = set(existing_result.scalars().all())
                if already_processed:
                    logger.info(
                        "Found %d already-processed sessions for project %s, "
                        "will exclude from discovery",
                        len(already_processed), project_id,
                    )

            if session_ids:
                logger.info("Discovering %d explicitly selected sessions...", len(session_ids))
                discovery_context = SessionDiscoveryContext(
                    trigger_mode=DiscoveryTriggerMode.ON_DEMAND_SELECTION,
                    session_limit=len(session_ids),
                    selected_session_ids=session_ids,
                    date_from="-30d",
                    min_completed_age_hours=0,
                    exclude_session_ids=already_processed or None,
                )
            else:
                logger.info("Discovering up to %d unprocessed recordings...", session_count)
                discovery_context = build_manual_ui_context(
                    session_limit=session_count,
                    date_from="-45d",
                    filters=parsed_filters,
                    exclude_session_ids=already_processed or None,
                )
            recordings = await discover_sessions(retrieval_client, discovery_context)

            run.sessions_total = len(recordings)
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
                    custom_event=custom_event,
                    investigation_context=investigation_context,
                )
                enqueued += 1

            logger.info(
                "Run %s: discovered %d unprocessed sessions, enqueued %d tasks",
                run_id, len(recordings), enqueued,
            )

        except PostHogPermissionError as e:
            sentry_sdk.capture_exception(e)
            logger.error("PostHog permission error during discovery for project %s: %s", project_id, e)
            error_msg = f"PostHog API key error: missing '{e.scope_hint}' permission. Please update your API key in PostHog."
            await _flag_project_posthog_error(uuid.UUID(project_id), error_msg)
            if not await mark_run_failed(run_id, error_message=error_msg):
                fail_run_progress(run_id, error_message=error_msg)

        except Exception as e:
            sentry_sdk.capture_exception(e)
            logger.exception("discover_and_enqueue failed for run %s", run_id)
            if not await mark_run_failed(run_id, error_message=repr(e)):
                fail_run_progress(run_id, error_message=repr(e))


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
    filters: Optional[dict] = None,
    custom_event: Optional[str] = None,
    investigation_context: Optional[str] = None,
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
            parsed_filters = (
                SessionDiscoveryFilters.model_validate(filters)
                if filters
                else None
            )

            already_processed: set[str] = set()
            if not force_reprocess:
                existing_result = await db.execute(
                    select(SessionProcessingLog.session_id)
                    .where(
                        SessionProcessingLog.project_id == project.id,
                        SessionProcessingLog.status == "success",
                    )
                )
                already_processed = set(existing_result.scalars().all())
                if already_processed:
                    logger.info(
                        "Found %d already-processed sessions for project %s, "
                        "will exclude from discovery",
                        len(already_processed), project_id,
                    )

            if session_ids:
                logger.info(f"Discovering {len(session_ids)} explicitly selected sessions...")
                discovery_context = SessionDiscoveryContext(
                    trigger_mode=DiscoveryTriggerMode.ON_DEMAND_SELECTION,
                    session_limit=len(session_ids),
                    selected_session_ids=session_ids,
                    date_from="-30d",
                    min_completed_age_hours=0,
                    exclude_session_ids=already_processed or None,
                )
            else:
                logger.info(f"Discovering up to {session_count} unprocessed recordings...")
                discovery_context = build_manual_ui_context(
                    session_limit=session_count,
                    date_from="-45d",
                    filters=parsed_filters,
                    exclude_session_ids=already_processed or None,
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

            run.sessions_total = len(recordings)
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
                        custom_event=custom_event,
                        investigation_context=investigation_context,
                    )
                    for idx, rec in enumerate(batch)
                ]
                results = await asyncio.gather(*tasks, return_exceptions=True)

                for idx, result in enumerate(results):
                    rec = batch[idx]

                    if isinstance(result, Exception):
                        sentry_sdk.capture_exception(result)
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

                run.sessions_processed = min(i + batch_size, len(recordings))
                run.issues_found = total_issues_found
                await db.commit()

                batch_had_errors = any(isinstance(r, Exception) for r in results)
                await asyncio.sleep(5.0 if batch_had_errors else 0.5)

            # Mark as completed
            run.status = "completed"
            run.completed_at = datetime.now(timezone.utc)
            run.issues_found = total_issues_found
            run.sessions_processed = len(recordings)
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
                sentry_sdk.capture_exception(e)
                logger.error(f"Slack notification failed: {e}")

            logger.info(
                f"Analysis complete: {len(recordings)} sessions processed, "
                f"{len(already_processed)} excluded (already processed), "
                f"{total_issues_found} issues found"
            )
            complete_run_progress(run_id, issues_found=total_issues_found)

        except PostHogPermissionError as e:
            sentry_sdk.capture_exception(e)
            logger.error("PostHog permission error during analysis for project %s: %s", project_id, e)
            error_msg = f"PostHog API key error: missing '{e.scope_hint}' permission. Please update your API key in PostHog."
            await _flag_project_posthog_error(uuid.UUID(project_id), error_msg)
            if not await mark_run_failed(run_id, error_message=error_msg):
                fail_run_progress(run_id, error_message=error_msg)

        except Exception as e:
            sentry_sdk.capture_exception(e)
            logger.exception("Analysis failed")
            if not await mark_run_failed(run_id, error_message=repr(e)):
                fail_run_progress(run_id, error_message=repr(e))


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

                fingerprint = pending_dict.get("fingerprint")
                if fingerprint:
                    existing = await db.execute(
                        select(PendingIssue.id).where(
                            PendingIssue.project_id == project_id,
                            PendingIssue.fingerprint == fingerprint,
                            PendingIssue.review_status == "pending",
                        ).limit(1)
                    )
                    if existing.scalar_one_or_none():
                        logger.info(
                            "Skipping duplicate pending issue (fingerprint=%s, session=%s)",
                            fingerprint, issue_dict.get("session_id"),
                        )
                        continue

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
    if not app_settings.SLACK_AUTO_NOTIFY_ENABLED:
        return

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
    """Delegate to the extracted lightweight module."""
    from app.services.issue_group_upsert import upsert_issue_group
    await upsert_issue_group(db, issue, issue_dict, recording)


_CONTEXT_WINDOW_BEFORE_MS = 30_000  # 30s before bug moment
_CONTEXT_WINDOW_AFTER_MS = 5_000    # 5s after bug moment
_MAX_CONTEXT_ENTRIES = 100
_NEAREST_CONTEXT_MAX_DISTANCE_MS = 120_000


def _timestamped_entries(entries: Optional[list[dict]]) -> list[dict]:
    return [
        e for e in (entries or [])
        if isinstance(e.get("timestamp"), (int, float))
    ]


def _window_context_entries(
    entries: list[dict],
    *,
    window_start: int,
    window_end: int,
) -> list[dict]:
    return [
        e for e in entries
        if window_start <= int(e["timestamp"]) <= window_end
    ][:_MAX_CONTEXT_ENTRIES]


def _nearest_context_entries(
    entries: list[dict],
    *,
    bug_epoch_ms: int,
) -> list[dict]:
    nearest = [
        e
        for e in sorted(
            entries,
            key=lambda e: (abs(int(e["timestamp"]) - bug_epoch_ms), int(e["timestamp"])),
        )
        if abs(int(e["timestamp"]) - bug_epoch_ms) <= _NEAREST_CONTEXT_MAX_DISTANCE_MS
    ][:_MAX_CONTEXT_ENTRIES]
    return sorted(nearest, key=lambda e: int(e["timestamp"]))


def _before_bug_context_entries(
    entries: list[dict],
    *,
    bug_epoch_ms: int,
) -> list[dict]:
    prior = [
        e for e in entries
        if int(e["timestamp"]) <= bug_epoch_ms
    ]
    latest = sorted(prior, key=lambda e: int(e["timestamp"]), reverse=True)[:_MAX_CONTEXT_ENTRIES]
    return sorted(latest, key=lambda e: int(e["timestamp"]))


def _select_issue_context_entries(
    entries: Optional[list[dict]],
    *,
    bug_epoch_ms: int,
    window_start: int,
    window_end: int,
) -> tuple[list[dict], str]:
    timestamped = _timestamped_entries(entries)
    if not timestamped:
        return [], "window"

    in_window = _window_context_entries(
        timestamped, window_start=window_start, window_end=window_end,
    )
    if in_window:
        return in_window, "window"

    nearest = _nearest_context_entries(timestamped, bug_epoch_ms=bug_epoch_ms)
    if nearest:
        return nearest, "nearest"

    before_bug = _before_bug_context_entries(timestamped, bug_epoch_ms=bug_epoch_ms)
    if before_bug:
        return before_bug, "before_bug"

    return timestamped[:_MAX_CONTEXT_ENTRIES], "all_fallback"


def _combine_context_modes(
    console_mode: str,
    network_mode: str,
    *,
    has_console_source: bool,
    has_network_source: bool,
) -> str:
    modes = []
    if has_console_source:
        modes.append(console_mode)
    if has_network_source:
        modes.append(network_mode)
    if not modes:
        return "window"
    if "all_fallback" in modes:
        return "all_fallback"
    if "before_bug" in modes:
        return "before_bug"
    if "nearest" in modes:
        return "nearest"
    return "window"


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
    braintrust_trace_id: Optional[str] = None,
    braintrust_trace_url: Optional[str] = None,
    all_console_entries: Optional[list[dict]] = None,
    all_network_requests: Optional[list[dict]] = None,
    session_start_ms: Optional[int] = None,
) -> list[dict]:
    """Convert LLM-produced issue dicts into Issue-compatible dicts.

    ``replay_timestamp_ms`` is expected to be pre-stamped deterministically
    by the analyzer layer (from cluster.min_ts or frame timestamps), not
    produced by the LLM.
    """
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
            logger.warning("Rejecting issue without replay_timestamp_ms (not stamped by analyzer): %s", title)
            continue

        grouping_key = (issue_data.get("grouping_key") or "").lower().strip()
        page_pattern = issue_data.get("page_pattern") or ""
        if not grouping_key and affected:
            grouping_key = _derive_grouping_key(affected)
        if not grouping_key:
            grouping_key = "unknown_element"
        if not page_pattern:
            page_pattern = "/"

        tech = {
            "raw_analysis": issue_data.get("technical_details", ""),
            "blob_events_count": blob_events_count,
            "source": detection_source,
            "console_logs": [],
            "network_requests": [],
            "context_filter_mode": "window",
        }
        if braintrust_trace_url:
            tech["braintrust_trace_url"] = braintrust_trace_url
        if replay_ts_ms is not None:
            tech["replay_timestamp_ms"] = replay_ts_ms
            total_secs = int(replay_ts_ms) // 1000
            mins, secs = divmod(total_secs, 60)
            tech["replay_timestamp"] = f"{mins}m {secs}s"

            effective_start_ms = session_start_ms
            if effective_start_ms is None:
                all_timestamps = (
                    [e["timestamp"] for e in (all_console_entries or []) if e.get("timestamp")]
                    + [e["timestamp"] for e in (all_network_requests or []) if e.get("timestamp")]
                )
                if all_timestamps:
                    effective_start_ms = min(all_timestamps)
                    logger.info(
                        "session_start_ms is None; inferred %d from earliest entry timestamp",
                        effective_start_ms,
                    )

            if effective_start_ms is not None:
                bug_epoch_ms = effective_start_ms + int(replay_ts_ms)
                window_start = bug_epoch_ms - _CONTEXT_WINDOW_BEFORE_MS
                window_end = bug_epoch_ms + _CONTEXT_WINDOW_AFTER_MS

                console_logs, console_mode = _select_issue_context_entries(
                    all_console_entries,
                    bug_epoch_ms=bug_epoch_ms,
                    window_start=window_start,
                    window_end=window_end,
                )
                network_requests, network_mode = _select_issue_context_entries(
                    all_network_requests,
                    bug_epoch_ms=bug_epoch_ms,
                    window_start=window_start,
                    window_end=window_end,
                )
                tech["console_logs"] = console_logs
                tech["network_requests"] = network_requests
                tech["context_filter_mode"] = _combine_context_modes(
                    console_mode,
                    network_mode,
                    has_console_source=bool(all_console_entries),
                    has_network_source=bool(all_network_requests),
                )

                logger.info(
                    "Issue '%s': context mode=%s window=[%d,%d] console=%d/%d network=%d/%d",
                    title[:60],
                    tech["context_filter_mode"],
                    window_start,
                    window_end,
                    len(tech["console_logs"]), len(all_console_entries or []),
                    len(tech["network_requests"]), len(all_network_requests or []),
                )
            else:
                logger.warning(
                    "Cannot compute context window (no session_start_ms, no entry timestamps); "
                    "including all entries for issue: %s", title,
                )
                if all_console_entries:
                    tech["console_logs"] = all_console_entries[:_MAX_CONTEXT_ENTRIES]
                if all_network_requests:
                    tech["network_requests"] = all_network_requests[:_MAX_CONTEXT_ENTRIES]
                tech["context_filter_mode"] = "all_fallback"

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
                issue_type, grouping_key, page_pattern,
            ),
            "source": f"unified:{detection_source}",
            "braintrust_trace_id": braintrust_trace_id,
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
    custom_event: Optional[str] = None,
    investigation_context: Optional[str] = None,
) -> SessionResult:
    """Process a single recording through the unified detection pipeline."""
    from app.services.llm_client import create_llm_client
    from src.posthog_pipeline.detection.clustering import cluster_findings, select_top_clusters
    from src.posthog_pipeline.rendering.frame_capture import (
        capture_cluster_frames,
        capture_event_frames,
        capture_navigation_frames,
    )
    from src.posthog_pipeline.verification.unified_analyzer import (
        analyze_clusters,
        analyze_event_impact,
        analyze_general,
    )

    session_id = recording.id
    logger.info(f"Processing session: {session_id}")
    t_start = time.monotonic()

    span = current_span()
    braintrust_trace_id = span.export()
    braintrust_trace_url = span.permalink()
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

        # Common session metadata needed by all paths
        person_label = _person_display(recording)
        device_geo, device_geo_source = _extract_device_geo(events)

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
            "distinct_id": recording.distinct_id,
            "device_geo_source": device_geo_source,
            **device_geo,
        }
        logger.debug(
            "Session %s: session metadata device_geo — country=%s city=%s browser=%s os=%s source=%s",
            session_id,
            session_meta.get("$geoip_country_name"),
            session_meta.get("$geoip_city_name"),
            session_meta.get("$browser"),
            session_meta.get("$os"),
            device_geo_source,
        )
        session_start_ms = _session_start_epoch_ms(session_meta)

        llm_client = create_llm_client()
        llm_issues: list[dict] = []
        detection_source = "none"
        all_console_entries: list = []
        all_network_requests: list = []
        detector_stats = []

        if detection_mode == "event_centric" and custom_event:
            # --- Event-centric analysis path ---
            # Skips Phase 2 (extraction) and Phase 3 (detectors) entirely;
            # goes straight from ingestion to querying the custom event
            # and capturing before/after screenshots.
            target_event_ts: int | None = None
            target_event_props: dict = {}

            try:
                custom_events = await retrieval_client.query_session_events(
                    session_id=session_id,
                    event_names=[custom_event],
                    session_start=recording.start_time,
                    session_end=recording.end_time,
                )
                if custom_events:
                    first = custom_events[0]
                    ts_str = first.timestamp
                    try:
                        dt = datetime.fromisoformat(str(ts_str).replace("Z", "+00:00"))
                        target_event_ts = int(dt.timestamp() * 1000)
                        target_event_props = first.properties or {}
                    except (ValueError, TypeError):
                        pass
                    logger.info(
                        "Session %s: found %d occurrences of '%s', using first at ts=%s",
                        session_id, len(custom_events), custom_event, ts_str,
                    )
            except Exception as e:
                logger.warning(
                    "Session %s: failed to query custom event '%s': %s",
                    session_id, custom_event, e,
                )

            if target_event_ts is None:
                logger.warning(
                    "Session %s: custom event '%s' not found in session events, skipping",
                    session_id, custom_event,
                )
                elapsed = int((time.monotonic() - t_start) * 1000)
                return SessionResult(
                    session_id=session_id,
                    status="skipped",
                    duration_ms=elapsed,
                    detection_source="event_not_found",
                )

            logger.info(
                "Session %s: event-centric analysis for '%s' at ts=%d",
                session_id, custom_event, target_event_ts,
            )

            streams = await asyncio.to_thread(
                extract_all_streams,
                ingestion_result.blob_events,
                query_events=events,
            )
            all_console_entries = [e.model_dump() for e in streams.console]
            all_network_requests = [e.model_dump() for e in streams.network]

            update_run_progress(
                run_id=run_id,
                phase="phase2_event_capture",
                message=f"Phase 2: capturing frames around '{custom_event}' event {session_index}/{session_total}",
                current_session_id=session_id,
                current_session_index=session_index,
                current_session_total=session_total,
            )
            try:
                if parity_capture_enabled:
                    event_frames = await capture_event_frames(
                        ingestion_result.blob_events, target_event_ts,
                    )
                else:
                    event_frames = []
            except Exception as e:
                sentry_sdk.capture_exception(e)
                logger.exception("Session %s: event frame capture failed", session_id)
                event_frames = []

            update_run_progress(
                run_id=run_id,
                phase="phase3_event_analysis",
                message=f"Phase 3: event impact analysis {session_index}/{session_total}",
                current_session_id=session_id,
                current_session_index=session_index,
                current_session_total=session_total,
            )
            llm_issues = await analyze_event_impact(
                frames=event_frames,
                event_name=custom_event,
                event_ts=target_event_ts,
                event_properties=target_event_props,
                raw_events=events,
                session_duration=session_duration,
                session_start_ms=session_start_ms,
                llm_client=llm_client,
                investigation_context=investigation_context,
                product_context=memory.product_context_text if memory else None,
                session_id=session_id,
            )
            if llm_issues:
                detection_source = "event_centric"

        elif detection_mode == "llm_only":
            # --- LLM-only analysis path ---
            # Skips detectors and frame capture, but extracts streams so
            # console/network data is attached to raised issues.
            from src.posthog_pipeline.verification.unified_analyzer import analyze_llm_only

            update_run_progress(
                run_id=run_id,
                phase="phase2_llm_analysis",
                message=f"Phase 2: extracting streams + LLM-only analysis {session_index}/{session_total}",
                current_session_id=session_id,
                current_session_index=session_index,
                current_session_total=session_total,
            )

            streams = await asyncio.to_thread(
                extract_all_streams,
                ingestion_result.blob_events,
                query_events=events,
            )
            all_console_entries = [e.model_dump() for e in streams.console]
            all_network_requests = [e.model_dump() for e in streams.network]

            pages = ", ".join([
                e.get("properties", {}).get("$current_url", "")
                for e in (events or []) if e.get("event") == "$pageview"
            ][:10]) or "Unknown"
            llm_issues = await analyze_llm_only(
                raw_events=events,
                session_duration=session_duration,
                session_start_ms=session_start_ms,
                pages=pages,
                llm_client=llm_client,
                product_context=memory.product_context_text if memory else None,
            )
            if llm_issues:
                detection_source = "llm_only"

        elif detection_mode == "agentic":
            # --- Agentic analysis path ---
            # Skips heuristic detectors; the LLM reads the event timeline
            # and uses function-calling tools to take screenshots.
            from src.posthog_pipeline.verification.agent_analyzer import (
                build_session_briefing,
                run_agent_analysis,
            )

            update_run_progress(
                run_id=run_id,
                phase="phase2_agent_extraction",
                message=f"Phase 2: extracting streams + building briefing {session_index}/{session_total}",
                current_session_id=session_id,
                current_session_index=session_index,
                current_session_total=session_total,
            )

            streams = await asyncio.to_thread(
                extract_all_streams,
                ingestion_result.blob_events,
                query_events=events,
            )
            all_console_entries = [e.model_dump() for e in streams.console]
            all_network_requests = [e.model_dump() for e in streams.network]

            briefing = build_session_briefing(
                events=events,
                session_duration=session_duration,
                session_start_ms=session_start_ms,
            )

            update_run_progress(
                run_id=run_id,
                phase="phase3_agent_loop",
                message=f"Phase 3: agentic analysis {session_index}/{session_total}",
                current_session_id=session_id,
                current_session_index=session_index,
                current_session_total=session_total,
            )

            from app.config import settings as _settings
            from google.genai import Client as _GenAIClient
            _agent_client = _GenAIClient(api_key=_settings.GEMINI_API_KEY)

            llm_issues = await run_agent_analysis(
                gemini_client=_agent_client,
                briefing=briefing,
                blob_events=ingestion_result.blob_events,
                session_start_ms=session_start_ms,
                product_context=memory.product_context_text if memory else None,
                session_id=session_id,
            )
            if llm_issues:
                detection_source = "agentic"

        else:
            # --- Signal-guided analysis path ---
            # Phase 2: Extract typed streams
            update_run_progress(
                run_id=run_id,
                phase="phase2_extraction",
                message=f"Phase 2: extracting event streams {session_index}/{session_total}",
                current_session_id=session_id,
                current_session_index=session_index,
                current_session_total=session_total,
            )
            streams = await asyncio.to_thread(
                extract_all_streams,
                ingestion_result.blob_events,
                query_events=events,
            )

            all_console_entries = [e.model_dump() for e in streams.console]
            all_network_requests = [e.model_dump() for e in streams.network]

            # Phase 3: Run all heuristic detectors (signal generators)
            update_run_progress(
                run_id=run_id,
                phase="phase3_detection",
                message=f"Phase 3: running detectors {session_index}/{session_total}",
                current_session_id=session_id,
                current_session_index=session_index,
                current_session_total=session_total,
            )
            detection_result = await asyncio.to_thread(run_all_detectors, streams, events)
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

            pages = ", ".join([
                e.get("properties", {}).get("$current_url", "")
                for e in (events or []) if e.get("event") == "$pageview"
            ][:10]) or "Unknown"

            if all_findings:
                # --- Main path: signal-guided analysis ---
                clusters = await asyncio.to_thread(
                    lambda: cluster_findings(all_findings, session_start_ms=session_start_ms),
                )
                logger.info(
                    "Session %s: %d findings clustered into %d groups",
                    session_id, len(all_findings), len(clusters),
                )

                clusters = select_top_clusters(clusters, app_settings.MAX_CLUSTERS_PER_SESSION, session_start_ms=session_start_ms)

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
                except Exception as e:
                    sentry_sdk.capture_exception(e)
                    logger.exception("Session %s: cluster frame capture failed, proceeding without frames", session_id)
                    cluster_frames = {}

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
                except Exception as e:
                    sentry_sdk.capture_exception(e)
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
                    session_start_ms=session_start_ms,
                )
                if llm_issues:
                    detection_source = "unified_fallback"

        logger.info(
            "Session %s: context data — %d console entries, %d network requests, session_start_ms=%s",
            session_id, len(all_console_entries), len(all_network_requests),
            session_start_ms,
        )
        logger.debug(
            "Session %s: context samples — console=%s network=%s",
            session_id,
            [
                {
                    "ts": e.get("timestamp"),
                    "level": e.get("level"),
                    "msg": (e.get("message") or "")[:120],
                }
                for e in all_console_entries[:3]
            ],
            [
                {
                    "ts": r.get("timestamp"),
                    "method": r.get("method"),
                    "status": r.get("status"),
                    "url": (r.get("url") or "")[:120],
                }
                for r in all_network_requests[:3]
            ],
        )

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
            braintrust_trace_id=braintrust_trace_id,
            braintrust_trace_url=braintrust_trace_url,
            all_console_entries=all_console_entries,
            all_network_requests=all_network_requests,
            session_start_ms=session_start_ms,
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

        context_modes = sorted(
            {
                ((issue.get("technical_details") or {}).get("context_filter_mode") or "window")
                for issue in issue_dicts
            }
        ) or ["window"]
        logger.info(
            "Session %s: telemetry summary — has_console=%s has_network=%s device_geo_present=%s context_filter_mode=%s",
            session_id,
            bool(all_console_entries),
            bool(all_network_requests),
            any(session_meta.get(k) for k in ("$geoip_country_name", "$browser", "$os")),
            ",".join(context_modes),
        )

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
        sentry_sdk.capture_exception(e)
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


_DEVICE_GEO_FIELD_CANDIDATES = {
    "$browser": ("$browser", "$browser_type", "$browser_name"),
    "$os": ("$os", "$os_name"),
    "$geoip_country_name": ("$geoip_country_name", "$geoip_country_code"),
    "$geoip_city_name": ("$geoip_city_name",),
}


def _extract_device_geo(
    events: list[dict] | None,
) -> tuple[dict[str, Optional[str]], dict[str, Optional[str]]]:
    """Resolve device/geo fields, preferring pageview events and alias keys."""
    resolved: dict[str, Optional[str]] = {
        key: None for key in _DEVICE_GEO_FIELD_CANDIDATES.keys()
    }
    source: dict[str, Optional[str]] = {
        key: None for key in _DEVICE_GEO_FIELD_CANDIDATES.keys()
    }
    remaining = set(_DEVICE_GEO_FIELD_CANDIDATES.keys())

    pageview_events = [e for e in (events or []) if e.get("event") == "$pageview"]
    non_pageview_events = [e for e in (events or []) if e.get("event") != "$pageview"]

    for ev in [*pageview_events, *non_pageview_events]:
        props = ev.get("properties") or {}
        for target_key in list(remaining):
            for candidate_key in _DEVICE_GEO_FIELD_CANDIDATES[target_key]:
                val = props.get(candidate_key)
                if not val:
                    continue
                resolved[target_key] = str(val)
                source[target_key] = candidate_key
                remaining.discard(target_key)
                break
        if not remaining:
            break

    return resolved, source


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
    grouping_key: str,
    page_pattern: str,
) -> str:
    """Stable hash so the same logical bug across sessions shares a fingerprint."""
    normalized_type = issue_type.lower().strip()
    normalized_key = grouping_key.lower().strip().replace(" ", "_")
    normalized_page = _normalize_url(page_pattern) if page_pattern else ""
    parts = f"{normalized_type}|{normalized_page}|{normalized_key}"
    return hashlib.sha256(parts.encode()).hexdigest()[:16]


def _derive_grouping_key(affected_element: str) -> str:
    """Best-effort grouping key from free-text affected_element."""
    text = affected_element.lower().strip()
    tokens = re.findall(r"[a-z]+", text)
    if len(tokens) >= 2:
        return f"{tokens[0]}_{tokens[1]}"
    if tokens:
        return f"{tokens[0]}_element"
    return "unknown_element"


def _parse_ts(value: Optional[str]) -> Optional[datetime]:
    """Best-effort parse of an ISO timestamp string from PostHog."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None
