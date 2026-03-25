import asyncio
import hashlib
import logging
import re
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import urlparse, urlunparse

import httpx
import sentry_sdk
from sqlalchemy import select

from app.database import async_session, db_retry
from app.models.project import Project
from app.models.project_credential import ProjectCredential
from app.models.analysis_run import AnalysisRun
from app.models.integration import Integration
from app.models.integration_credential import IntegrationCredential
from app.models.session_processing_log import SessionProcessingLog
from app.services.posthog_client import PostHogClient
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
from src.posthog_pipeline.extraction.pipeline import extract_all_streams
from src.posthog_pipeline.ingestion.orchestrator import ingest_session_for_analysis
from src.posthog_pipeline.ingestion.session_discovery import (
    build_manual_ui_context,
    discover_sessions,
    DiscoveryTriggerMode,
    MIN_SESSION_DURATION_S,
    SessionDiscoveryContext,
)
from app.models.event_session_summary import EventSessionSummary
from app.models.project_context import ProjectContext
from app.models.session_pattern_report import SessionPatternReport
from app.models.session_rule import SessionRule
from src.posthog_pipeline.verification.product_context import render_product_context

logger = logging.getLogger(__name__)


@dataclass
class SessionResult:
    session_id: str
    status: str  # "success" | "failed" | "skipped"
    issues: list[dict] = field(default_factory=list)
    error: Optional[str] = None
    duration_ms: Optional[int] = None
    detection_source: Optional[str] = None
    replay_url: Optional[str] = None
    clip_summaries: list[str] = field(default_factory=list)
    session_metadata: Optional[dict] = None


@dataclass
class ProjectMemory:
    """Loaded product context for a project."""
    product_context_text: Optional[str] = None
    session_rules: list = field(default_factory=list)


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


_background_tasks: set = set()


async def _send_posthog_capture(capture_url: str, payload: dict, session_id: str) -> None:
    """Send a single capture event to PostHog. Runs as a background task."""
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(capture_url, json=payload)
            if resp.status_code == 200:
                logger.info("Tagged session %s as bugster_processed in PostHog", session_id)
            else:
                logger.warning(
                    "Failed to tag session %s in PostHog: %d %s",
                    session_id, resp.status_code, resp.text[:200],
                )
    except Exception:
        logger.warning("Failed to tag session %s in PostHog", session_id, exc_info=True)


async def _tag_session_in_posthog(
    db,
    project_id: uuid.UUID,
    session_id: str,
    recording: SessionRecordingMetadata,
    status: str,
    issues_found: int = 0,
) -> None:
    """Fire a bugster_processed event to PostHog so the session shows as analyzed.

    The event is backdated to the session's end_time so it appears at the end
    of the replay timeline. The HTTP call is dispatched as a background task
    so it doesn't hold the DB connection open.
    """
    if not recording.distinct_id or not recording.end_time:
        return

    try:
        with db.no_autoflush:
            creds_result = await db.execute(
                select(IntegrationCredential).where(
                    IntegrationCredential.project_id == project_id,
                    IntegrationCredential.type == "posthog",
                )
            )
            credentials = creds_result.scalar_one_or_none()
            if not credentials:
                return

            project_api_key = (credentials.config or {}).get("posthog_project_api_key")
            if not project_api_key:
                return

            project = await db.get(Project, project_id)
            if not project or not project.posthog_host:
                return

        capture_url = f"{project.posthog_host.rstrip('/')}/capture/"
        payload = {
            "api_key": project_api_key,
            "event": "bugster_processed",
            "distinct_id": recording.distinct_id,
            "timestamp": recording.end_time,
            "properties": {
                "$session_id": session_id,
                "$insert_id": f"bugster_processed_{session_id}",
                "bugster_status": status,
                "bugster_issues_found": issues_found,
            },
        }

        task = asyncio.create_task(_send_posthog_capture(capture_url, payload, session_id))
        _background_tasks.add(task)
        task.add_done_callback(_background_tasks.discard)
    except Exception:
        logger.warning("Failed to tag session %s in PostHog", session_id, exc_info=True)


async def _load_project_memory(project_id: uuid.UUID, db) -> ProjectMemory:
    """Load product context and active session rules from the DB."""
    from app.workers.custom_rule_pipeline import MatchedRule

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
        select(SessionRule).where(
            SessionRule.project_id == project_id,
            SessionRule.active == True,  # noqa: E712
        )
    )
    for rule in rules_result.scalars().all():
        memory.session_rules.append(MatchedRule(
            rule_id=str(rule.id),
            rule_name=rule.name,
            posthog_event_name=rule.posthog_event_name,
            property_filters=rule.property_filters or {},
            verification_prompt=rule.verification_prompt,
            window_before_ms=rule.window_before_ms,
            window_after_ms=rule.window_after_ms,
            output_categories=rule.output_categories,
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
    custom_event: Optional[str] = None,
    investigation_context: Optional[str] = None,
    forced_rule_id: Optional[str] = None,
) -> None:
    """Process one session end-to-end. Called by the /internal/process-session endpoint."""
    from app.services.analysis_progress import try_complete_run

    project_uuid = uuid.UUID(project_id)
    run_uuid = uuid.UUID(run_id)

    try:
        async with async_session() as db:
            project, posthog, retrieval_client = await _load_project_clients(project_id, db)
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
            recording=recording_meta,
            session_index=0,
            session_total=sessions_total,
            project_id=project.id,
            memory=memory,
            forced_rule_id=forced_rule_id,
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
    filters: Optional[dict] = None,
    custom_event: Optional[str] = None,
    investigation_context: Optional[str] = None,
    forced_rule_id: Optional[str] = None,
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
                    custom_event=custom_event,
                    investigation_context=investigation_context,
                    forced_rule_id=forced_rule_id,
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
# Local dev entry point (BackgroundTasks fallback)
# ---------------------------------------------------------------------------

async def process_replays(
    project_id: str,
    run_id: str,
    session_count: int = 25,
    force_reprocess: bool = False,
    session_ids: Optional[list[str]] = None,
    filters: Optional[dict] = None,
    custom_event: Optional[str] = None,
    investigation_context: Optional[str] = None,
    forced_rule_id: Optional[str] = None,
):
    """Background task: fetch recordings from PostHog, analyze them, save issues.

    Used in local dev when Cloud Tasks is not configured.
    """
    async with async_session() as db:
        try:
            project, posthog, retrieval_client = await _load_project_clients(project_id, db)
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
                        recording=rec,
                        session_index=i + idx + 1,
                        session_total=len(recordings),
                        project_id=project.id,
                        memory=memory,
                        forced_rule_id=forced_rule_id,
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
                        try:
                            await _persist_session_result(db, result, rec, project.id, run)
                            total_issues_found += len(result.issues)
                        except Exception as persist_err:
                            logger.error(
                                "Failed to persist session %s: %s",
                                rec.id, persist_err,
                            )
                            sentry_sdk.capture_exception(persist_err)
                            await db.rollback()
                            db.add(run)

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
                await _send_slack_notifications(
                    project.id, len(recordings), [], db
                )
            except Exception as e:
                sentry_sdk.capture_exception(e)
                logger.error(f"Slack notification failed: {e}")

            logger.info(
                f"Analysis complete: {len(recordings)} sessions processed, "
                f"{len(already_processed)} excluded (already processed), "
                f"{total_issues_found} issues found"
            )

            if forced_rule_id and run.triggered_rule_id:
                try:
                    await aggregate_research_agent_report(db, run, project.id)
                    await db.commit()
                except Exception as e:
                    sentry_sdk.capture_exception(e)
                    logger.error("Failed to aggregate research agent report: %s", e)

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
    """Write a SessionResult to the database (issues, logs, session summary)."""
    # Persist session summary if we have clip summaries (skip for custom rules —
    # they don't need a generic SessionSummary, only the EventSessionSummary below)
    if (
        session_result.clip_summaries
        and session_result.status == "success"
        and session_result.detection_source != "custom_rule"
    ):
        try:
            await _persist_session_summary(
                db=db,
                project_id=project_id,
                session_result=session_result,
                recording=recording,
            )
        except Exception as e:
            logger.warning(
                "Failed to persist session summary for %s: %s",
                session_result.session_id, e,
            )

    if session_result.detection_source == "custom_rule" and session_result.status == "success":
        try:
            await _persist_custom_rule_event_summary(
                db=db,
                project_id=project_id,
                run=run,
                session_result=session_result,
                recording=recording,
            )
        except Exception as e:
            logger.warning(
                "Failed to persist EventSessionSummary for custom_rule session %s: %s",
                session_result.session_id, e,
            )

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

    await _tag_session_in_posthog(
        db=db,
        project_id=project_id,
        session_id=session_result.session_id,
        recording=recording,
        status=session_result.status,
        issues_found=len(session_result.issues),
    )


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

    notify_severities = config.get("notify_severities", ["critical"])
    matching = [
        i for i in all_issues if i.severity in notify_severities
    ][:5]
    for issue in matching:
        await client.send_critical_alert(issue)


async def _persist_session_summary(
    db,
    project_id: uuid.UUID,
    session_result: SessionResult,
    recording: SessionRecordingMetadata,
) -> None:
    """Synthesize clip summaries via Gemini and persist as a SessionSummary."""
    from app.models.session_summary import SessionSummary
    from app.services.session_summary_synthesizer import synthesize_session_summary
    from app.services.llm_client import create_gemini_genai_client
    from app.config import settings as app_settings

    session_meta = session_result.session_metadata or {}

    gemini_client = create_gemini_genai_client(app_settings.GEMINI_API_KEY)
    summary_data = await synthesize_session_summary(
        gemini_client=gemini_client,
        clip_summaries=session_result.clip_summaries,
        session_metadata=session_meta,
        issues_found=len(session_result.issues),
    )

    session_start = _parse_ts(recording.start_time)
    session_date = session_start.date() if session_start else datetime.now(timezone.utc).date()

    result = await db.execute(
        select(SessionSummary).where(
            SessionSummary.project_id == project_id,
            SessionSummary.session_id == session_result.session_id,
        )
    )
    existing = result.scalar_one_or_none()

    fields = dict(
        summary_text=summary_data.get("summary_text", ""),
        pages_visited=summary_data.get("pages_visited", []),
        friction_points=summary_data.get("friction_points", []),
        drop_off_page=summary_data.get("drop_off_page"),
        drop_off_reason=summary_data.get("drop_off_reason"),
        user_sentiment=summary_data.get("user_sentiment"),
        session_outcome=summary_data.get("session_outcome"),
        session_duration=recording.recording_duration,
        distinct_id=recording.distinct_id,
        replay_url=session_result.replay_url,
        issues_found=len(session_result.issues),
        session_date=session_date,
    )

    if existing:
        for k, v in fields.items():
            setattr(existing, k, v)
    else:
        db.add(SessionSummary(
            project_id=project_id,
            session_id=session_result.session_id,
            **fields,
        ))


async def _persist_custom_rule_event_summary(
    db,
    project_id: uuid.UUID,
    run: AnalysisRun,
    session_result: SessionResult,
    recording: SessionRecordingMetadata,
) -> None:
    """Create a minimal EventSessionSummary for a custom-rule session.

    Stores the raw issues inside the summary JSONB so that the aggregation
    step can reconstruct a SessionPatternReport without keeping everything
    in memory (important for the Cloud Tasks path).
    """
    session_meta = dict(session_result.session_metadata or {})
    if not session_meta.get("start_time") and recording.start_time:
        session_meta["start_time"] = recording.start_time
    if not session_meta.get("end_time") and recording.end_time:
        session_meta["end_time"] = recording.end_time
    clip_summary = session_result.clip_summaries[0] if session_result.clip_summaries else ""
    embed_url = session_result.replay_url
    embed_token = None
    if session_result.issues:
        embed_token = session_result.issues[0].get("replay_embed_token")

    def _jsonable(obj: Any) -> Any:
        if isinstance(obj, uuid.UUID):
            return str(obj)
        if isinstance(obj, dict):
            return {k: _jsonable(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [_jsonable(v) for v in obj]
        return obj

    summary_json = {
        "segments": [],
        "segment_outcomes": [],
        "session_outcome": {
            "description": clip_summary or "Custom rule analysis",
            "success": None,
        },
        "research_agent_issues": _jsonable(session_result.issues),
    }

    result = await db.execute(
        select(EventSessionSummary).where(
            EventSessionSummary.project_id == project_id,
            EventSessionSummary.session_id == session_result.session_id,
        )
    )
    existing = result.scalar_one_or_none()

    if existing:
        existing.summary = summary_json
        existing.run_id = run.id
        existing.replay_url = embed_url
        existing.replay_embed_token = embed_token
        existing.session_metadata = _jsonable(session_meta)
        existing.event_count = 0
    else:
        db.add(EventSessionSummary(
            project_id=project_id,
            run_id=run.id,
            session_id=session_result.session_id,
            summary=summary_json,
            model_used="custom_rule",
            event_count=0,
            session_metadata=_jsonable(session_meta),
            replay_url=embed_url,
            replay_embed_token=embed_token,
        ))


_SEVERITY_RANK = {"critical": 3, "warning": 2, "info": 1}


async def aggregate_research_agent_report(
    db,
    run: AnalysisRun,
    project_id: uuid.UUID,
) -> Optional[str]:
    """Create or update the fixed SessionPatternReport for the research agent
    that triggered this run.  Returns the report id or None."""

    rule_id = run.triggered_rule_id
    if not rule_id:
        return None

    rule_result = await db.execute(
        select(SessionRule).where(SessionRule.id == rule_id)
    )
    rule = rule_result.scalar_one_or_none()
    if not rule:
        logger.warning("Research agent rule %s not found, skipping aggregation", rule_id)
        return None

    summaries_result = await db.execute(
        select(EventSessionSummary).where(
            EventSessionSummary.run_id == run.id,
            EventSessionSummary.project_id == project_id,
        )
    )
    summaries = summaries_result.scalars().all()

    new_issues: list[dict] = []
    new_session_ids: set[str] = set()
    for s in summaries:
        issues = (s.summary or {}).get("research_agent_issues", [])
        for issue in issues:
            new_issues.append(issue)
            new_session_ids.add(s.session_id)

    if not new_issues:
        logger.info("No custom-rule issues found for run %s, skipping aggregation", run.id)
        return None

    report_result = await db.execute(
        select(SessionPatternReport).where(
            SessionPatternReport.session_rule_id == rule_id,
        )
    )
    report = report_result.scalar_one_or_none()

    existing_patterns: dict[str, dict] = {}
    existing_session_ids: set[str] = set()
    if report:
        for p in (report.patterns or {}).get("patterns", []):
            existing_patterns[p["pattern_id"]] = p
        existing_session_ids = set(report.session_ids or [])

    for issue in new_issues:
        issue_type = issue.get("type", "unknown")
        pattern_id = f"ra_{issue_type}"
        tech = issue.get("technical_details", {})
        meta = issue.get("session_metadata", {})

        example = {
            "session_id": issue.get("session_id", ""),
            "event_id": tech.get("grouping_key", str(uuid.uuid4())[:8]),
            "description": issue.get("title", ""),
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "session_start_time": meta.get("start_time"),
            "replay_offset_ms": tech.get("replay_timestamp_ms"),
            "current_url": tech.get("page_pattern"),
            "element_tag": issue.get("affected_element"),
            "element_text": None,
            "element_ids": None,
            "event_type": issue_type,
            "distinct_id": meta.get("distinct_id"),
            "person_display": meta.get("person_display"),
            "replay_url": issue.get("replay_url"),
        }

        if pattern_id in existing_patterns:
            pattern = existing_patterns[pattern_id]
            existing_examples = pattern.get("examples", [])
            dupe = any(
                e.get("session_id") == example["session_id"]
                and e.get("event_id") == example["event_id"]
                for e in existing_examples
            )
            if not dupe:
                existing_examples.append(example)
                pattern["examples"] = existing_examples
                pattern["total_example_count"] = len(existing_examples)
                affected_sessions = {e.get("session_id") for e in existing_examples}
                pattern["affected_session_count"] = len(affected_sessions)
                sev = issue.get("severity", "warning")
                if _SEVERITY_RANK.get(sev, 0) > _SEVERITY_RANK.get(pattern.get("severity", "info"), 0):
                    pattern["severity"] = sev
        else:
            type_label = issue_type.replace("_", " ").title()
            existing_patterns[pattern_id] = {
                "pattern_id": pattern_id,
                "name": f"{rule.name} — {type_label}",
                "description": issue.get("description", ""),
                "severity": issue.get("severity", "warning"),
                "pattern_type": _map_issue_type_to_pattern_type(issue_type),
                "affected_session_count": 1,
                "total_example_count": 1,
                "examples": [example],
            }

    all_session_ids = existing_session_ids | new_session_ids
    patterns_blob = {
        "patterns": list(existing_patterns.values()),
        "sessions_analyzed": len(all_session_ids),
        "sessions_succeeded": len(all_session_ids),
        "unmatched_session_ids": [],
    }

    if report:
        report.patterns = patterns_blob
        report.session_ids = list(all_session_ids)
        report.sessions_analyzed = len(all_session_ids)
        report.sessions_succeeded = len(all_session_ids)
        report.run_id = run.id
    else:
        report = SessionPatternReport(
            project_id=project_id,
            run_id=run.id,
            session_rule_id=rule_id,
            title=rule.name,
            session_ids=list(all_session_ids),
            patterns=patterns_blob,
            sessions_analyzed=len(all_session_ids),
            sessions_succeeded=len(all_session_ids),
            model_used="custom_rule",
            execution_mode="research_agent",
        )
        db.add(report)

    logger.info(
        "Research agent report for rule %s: %d patterns, %d sessions",
        rule.name, len(existing_patterns), len(all_session_ids),
    )
    return str(report.id)


def _map_issue_type_to_pattern_type(issue_type: str) -> str:
    mapping = {
        "broken_flow": "exception",
        "ux_confusion": "confusion",
        "performance_block": "exception",
        "silent_failure": "exception",
        "abandoned_journey": "abandonment",
        "repeated_friction": "confusion",
    }
    return mapping.get(issue_type, "confusion")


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
    detection_source: str = "video_v2",
    braintrust_trace_id: Optional[str] = None,
    braintrust_trace_url: Optional[str] = None,
    all_console_entries: Optional[list[dict]] = None,
    all_network_requests: Optional[list[dict]] = None,
    session_start_ms: Optional[int] = None,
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
            logger.warning("Rejecting issue without replay_timestamp_ms (not stamped by analyzer): %s", title)
            continue

        grouping_key = (issue_data.get("grouping_key") or "").lower().strip()
        page_pattern = issue_data.get("page_pattern") or ""
        # Normalize element_identifier using affected_element for consistency
        # across sessions — the LLM may pick different words for the same element
        if grouping_key and "::" in grouping_key and affected:
            parts = grouping_key.split("::", 2)
            if len(parts) == 3:
                category, _llm_element, qualifier = parts
                norm_element = re.sub(r"[^a-z0-9]+", "-", affected.lower().strip()).strip("-")[:80]
                grouping_key = f"{category}::{norm_element}::{qualifier}"
        if not grouping_key and affected:
            grouping_key = _derive_grouping_key(issue_type, affected)
        if not grouping_key:
            grouping_key = f"{issue_type.lower().strip()}::unknown-element::unspecified"
        if not page_pattern:
            page_pattern = "/"

        tech = {
            "raw_analysis": issue_data.get("technical_details", ""),
            "blob_events_count": blob_events_count,
            "source": detection_source,
            "page_pattern": page_pattern,
            "grouping_key": grouping_key,
            "console_logs": [],
            "network_requests": [],
            "context_filter_mode": "window",
        }
        if braintrust_trace_url:
            tech["braintrust_trace_url"] = braintrust_trace_url
        if issue_data.get("video_clip_gcs_path"):
            tech["video_clip_gcs_path"] = issue_data["video_clip_gcs_path"]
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
            else:
                if all_console_entries:
                    tech["console_logs"] = all_console_entries[:_MAX_CONTEXT_ENTRIES]
                if all_network_requests:
                    tech["network_requests"] = all_network_requests[:_MAX_CONTEXT_ENTRIES]
                tech["context_filter_mode"] = "all_fallback"

        results.append({
            "project_id": str(project_id),
            "session_id": session_id,
            "type": issue_type,
            "severity": issue_data.get("severity", "warning"),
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
    recording: SessionRecordingMetadata,
    session_index: int,
    session_total: int,
    project_id: uuid.UUID,
    memory: Optional[ProjectMemory] = None,
    forced_rule_id: Optional[str] = None,
) -> SessionResult:
    """Process a single recording through the V2 video analysis pipeline."""
    from app.services.llm_client import create_llm_client
    from app.workers.video_analysis_pipeline import run_video_v2_pipeline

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
        extra_event_names = None
        if memory and memory.session_rules:
            extra_event_names = list({r.posthog_event_name for r in memory.session_rules})

        ingestion_result = await ingest_session_for_analysis(
            client=retrieval_client,
            recording=recording,
            extra_event_names=extra_event_names,
        )
        events = ingestion_result.analyzer_events
        parity = ingestion_result.parity_diagnostics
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
        if session_duration < MIN_SESSION_DURATION_S:
            elapsed = int((time.monotonic() - t_start) * 1000)
            logger.info("Session %s: skipping — too short (%.1fs < %ds)", session_id, session_duration, MIN_SESSION_DURATION_S)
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
        session_start_ms = _session_start_epoch_ms(session_meta)

        # --- Custom Rule Routing ---
        # Check if session events match any active custom rule.
        # If yes, route to custom rule pipeline (skip generic LLM detection).
        from app.workers.custom_rule_pipeline import (
            match_session_events_to_rules,
            run_custom_rule_pipeline,
        )

        rule_matches = []
        if forced_rule_id and memory and memory.session_rules:
            forced_rules = [r for r in memory.session_rules if r.rule_id == forced_rule_id]
            if forced_rules:
                rule_matches = match_session_events_to_rules(
                    events=events,
                    rules=forced_rules,
                    session_start_ms=session_start_ms,
                )
        elif memory and memory.session_rules:
            rule_matches = match_session_events_to_rules(
                events=events,
                rules=memory.session_rules,
                session_start_ms=session_start_ms,
            )

        if rule_matches:
            logger.info(
                "Session %s: matched %d custom rule(s), routing to custom pipeline",
                session_id, len(rule_matches),
            )
            update_run_progress(
                run_id=run_id,
                phase="phase2_custom_rule",
                message=f"Phase 2: custom rule analysis {session_index}/{session_total}",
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

            all_custom_issues: list[dict] = []
            all_clip_summaries: list[str] = []

            for rule_match in rule_matches:
                cr_result = await run_custom_rule_pipeline(
                    ingestion_result=ingestion_result,
                    events=events,
                    session_duration=session_duration,
                    session_start_ms=session_start_ms,
                    session_id=session_id,
                    project_id=str(project_id),
                    rule_match=rule_match,
                    streams=streams,
                    product_context=memory.product_context_text if memory else None,
                )
                all_custom_issues.extend(cr_result.issues)
                all_clip_summaries.extend(cr_result.clip_summaries)

            detection_source = "custom_rule" if all_custom_issues else "none"

            issue_dicts = _llm_issues_to_issue_dicts(
                all_custom_issues,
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

            elapsed = int((time.monotonic() - t_start) * 1000)
            logger.info(
                "Session %s (custom rule): found %d issues in %dms",
                session_id, len(issue_dicts), elapsed,
            )
            return SessionResult(
                session_id=session_id,
                status="success",
                issues=issue_dicts,
                duration_ms=elapsed,
                detection_source=detection_source,
                replay_url=embed_url,
                clip_summaries=all_clip_summaries,
                session_metadata=session_meta,
            )

        # If this is a forced rule trigger and no rule matched, skip the session
        if forced_rule_id and not rule_matches:
            elapsed = int((time.monotonic() - t_start) * 1000)
            logger.info(
                "Session %s: forced rule %s did not match, skipping",
                session_id, forced_rule_id,
            )
            return SessionResult(
                session_id=session_id,
                status="success",
                issues=[],
                duration_ms=elapsed,
                detection_source="none",
                replay_url=embed_url,
                session_metadata=session_meta,
            )

        # --- V2 Video Analysis Pipeline (generic — no custom rule match) ---
        llm_client = create_llm_client()

        update_run_progress(
            run_id=run_id,
            phase="phase2_v2_pipeline",
            message=f"Phase 2: V2 video pipeline {session_index}/{session_total}",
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

        pipeline_result = await run_video_v2_pipeline(
            ingestion_result=ingestion_result,
            events=events,
            session_duration=session_duration,
            session_start_ms=session_start_ms,
            session_id=session_id,
            project_id=str(project_id),
            llm_client=llm_client,
            streams=streams,
            product_context=memory.product_context_text if memory else None,
        )
        llm_issues = pipeline_result.issues
        clip_summaries = pipeline_result.clip_summaries
        detection_source = "video_v2" if llm_issues else "none"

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
                phase="phase3_issue_filtering",
                message=f"Phase 3: filtering top issues {session_index}/{session_total}",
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
            clip_summaries=clip_summaries,
            session_metadata=session_meta,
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


# ---------------------------------------------------------------------------
# Utility helpers
# ---------------------------------------------------------------------------

def _session_start_epoch_ms(session_metadata: dict) -> Optional[int]:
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
        return recording.distinct_id if recording.distinct_id else None
    if person.name:
        return person.name
    distinct_ids = person.distinct_ids
    if isinstance(distinct_ids, list) and distinct_ids:
        return str(distinct_ids[0])
    if isinstance(distinct_ids, str):
        return distinct_ids
    return recording.distinct_id if recording.distinct_id else None


_DEVICE_GEO_FIELD_CANDIDATES = {
    "$browser": ("$browser", "$browser_type", "$browser_name"),
    "$os": ("$os", "$os_name"),
    "$geoip_country_name": ("$geoip_country_name", "$geoip_country_code"),
    "$geoip_city_name": ("$geoip_city_name",),
}


def _extract_device_geo(
    events: list[dict] | None,
) -> tuple[dict[str, Optional[str]], dict[str, Optional[str]]]:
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
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
    r"|\d{6,}"
    r"|[0-9a-f]{24,}",
    re.IGNORECASE,
)


def _normalize_url(url: Optional[str]) -> str:
    if not url:
        return ""
    try:
        parsed = urlparse(url)
        path = _DYNAMIC_SEGMENT_RE.sub("*", parsed.path)
        return urlunparse((parsed.scheme, parsed.netloc, path, "", "", ""))
    except Exception:
        return url or ""


def _compute_fingerprint(
    issue_type: str,
    grouping_key: str,
    page_pattern: str = "",  # kept for call-site compat; no longer used in hash
) -> str:
    normalized_key = grouping_key.lower().strip().replace(" ", "_")
    if "::" in normalized_key:
        # Extract only category::element, drop qualifier so different
        # symptoms of the same broken element land in the same group.
        parts = normalized_key.split("::", 2)
        fingerprint_key = f"{parts[0]}::{parts[1]}" if len(parts) >= 2 else normalized_key
    else:
        # Legacy fallback: prepend type for old-format keys
        normalized_type = issue_type.lower().strip()
        fingerprint_key = f"{normalized_type}::{normalized_key}"
    return hashlib.sha256(fingerprint_key.encode()).hexdigest()[:16]


def _derive_grouping_key(issue_type: str, affected_element: str) -> str:
    """Derive a structured grouping_key when the agent didn't provide one."""
    text = affected_element.lower().strip()
    for noise in ("the ", "a ", "an ", "on ", "in ", "at "):
        text = text.replace(noise, "")
    element_id = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    if not element_id:
        element_id = "unknown-element"
    element_id = element_id[:80]
    category = issue_type.lower().strip()
    return f"{category}::{element_id}::unspecified"


def _parse_ts(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None
