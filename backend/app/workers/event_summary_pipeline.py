"""Event-Based Session Summary Pipeline.

Completely separate from the video-centric pipeline. Fetches PostHog query
events, preprocesses them, summarises each session with a single LLM call,
optionally validates blocking exceptions with short video clips, and extracts
cross-session patterns when analysing 5+ sessions.

Entry points:
  - ``run_event_summary_pipeline`` — called from the API/BackgroundTasks
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from pathlib import Path
from typing import Any, Optional

import sentry_sdk
from sqlalchemy import desc, select

from app.config import settings as app_settings
from app.database import async_session, db_retry
from app.models.analysis_run import AnalysisRun
from app.models.event_session_summary import EventSessionSummary
from app.models.project import Project
from app.models.project_credential import ProjectCredential
from app.models.project_context import ProjectContext
from app.models.session_pattern_report import SessionPatternReport
from app.routers.integrations import get_valid_posthog_token
from app.services.analysis_progress import (
    complete_run_progress,
    fail_run_progress,
    mark_run_failed,
    update_run_progress,
)
from app.services.llm_client import create_gemini_genai_client
from app.services.posthog_client import PostHogClient
from src.posthog_pipeline.client.posthog_client import PipelinePostHogClient, PostHogPermissionError
from src.posthog_pipeline.client.types import SessionDiscoveryFilters, SessionRecordingMetadata
from src.posthog_pipeline.ingestion.session_discovery import (
    build_manual_ui_context,
    discover_sessions,
    DiscoveryTriggerMode,
    MIN_SESSION_DURATION_S,
    SessionDiscoveryContext,
)
from src.posthog_pipeline.ingestion.blob_ingester import ingest_session_blobs
from src.posthog_pipeline.summarization.constants import (
    EVENT_PIPELINE_VIDEO_VALIDATION_ENABLED,
    FAILED_SESSION_SUMMARIES_MIN_RATIO,
    GROUP_SUMMARIES_MIN_SESSIONS,
    MAX_SESSIONS_TO_SUMMARIZE,
    MIN_SESSION_DURATION_FOR_SUMMARY_MS,
    PATTERN_MODEL,
    SUMMARY_MODEL,
)
from src.posthog_pipeline.extraction.pipeline import _console_from_query_events, _network_from_query_events
from src.posthog_pipeline.summarization.event_preprocessor import preprocess_session_events
from src.posthog_pipeline.summarization.pattern_extractor import extract_patterns
from src.posthog_pipeline.summarization.session_summarizer import summarize_single_session
from src.posthog_pipeline.summarization.summary_models import (
    EventPipelineResult,
    SessionSummaryResult,
    SingleSessionSummary,
)
from src.posthog_pipeline.summarization.video_validator import validate_blocking_exceptions
from app.services.llm_client import current_span, start_span

logger = logging.getLogger(__name__)

BATCH_SIZE = 5  # sessions processed concurrently


def _person_display(recording: SessionRecordingMetadata) -> Optional[str]:
    """Resolve a human-readable display name from PostHog person data."""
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


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

async def run_event_summary_pipeline(
    project_id: str,
    run_id: str,
    session_count: int = 25,
    force_reprocess: bool = False,
    session_ids: Optional[list[str]] = None,
    filters: Optional[dict] = None,
    execution_mode: str = "event_summary",
    reextract_only: bool = False,
) -> None:
    """Run the full event-based summary pipeline for a project."""
    project_uuid = uuid.UUID(project_id)
    run_uuid = uuid.UUID(run_id)
    t_start = time.monotonic()

    try:
        gemini_client = create_gemini_genai_client(app_settings.GEMINI_API_KEY)

        if reextract_only:
            # ---------------------------------------------------------------
            # Fast path: load existing summaries from DB, skip discovery +
            # summarisation, jump straight to pattern extraction.
            # ---------------------------------------------------------------
            update_run_progress(
                run_id=run_id,
                phase="loading_summaries",
                message=f"Loading latest {session_count} summaries from database",
                current_session_index=0,
                current_session_total=session_count,
            )

            summaries_from_db = await _load_existing_summaries(project_uuid, session_count)
            if not summaries_from_db:
                logger.info("Reextract [%s]: no existing summaries found", run_id)
                async with async_session() as db:
                    run_obj = await db.get(AnalysisRun, run_uuid)
                    if run_obj:
                        run_obj.status = "completed"
                        run_obj.sessions_total = 0
                        await db.commit()
                complete_run_progress(run_id, issues_found=0)
                return

            successful_summaries: dict[str, SingleSessionSummary] = {}
            session_metadata_map: dict[str, dict[str, Any]] = {}
            event_urls: dict[str, dict[str, str]] = {}

            for row in summaries_from_db:
                sid = row.session_id
                try:
                    successful_summaries[sid] = SingleSessionSummary.model_validate(row.summary)
                except Exception:
                    logger.warning("Reextract: could not parse summary for session %s, skipping", sid)
                    continue
                session_metadata_map[sid] = {
                    "replay_url": row.replay_url,
                    **(row.session_metadata or {}),
                }
                event_urls[sid] = row.url_mapping or {}

            total_loaded = len(successful_summaries)
            logger.info("Reextract [%s]: loaded %d summaries from DB", run_id, total_loaded)

            async with async_session() as db:
                run_obj = await db.get(AnalysisRun, run_uuid)
                if run_obj:
                    run_obj.sessions_total = total_loaded
                    await db.commit()

            event_timestamps: dict[str, dict[str, int]] = {}
            event_contexts: dict[str, dict[str, dict]] = {}

        else:
            # ---------------------------------------------------------------
            # Full path: discover, summarise, then extract patterns.
            # ---------------------------------------------------------------
            async with async_session() as db:
                project, posthog, retrieval_client = await _load_clients(project_id, db)

                result = await db.execute(
                    select(AnalysisRun).where(AnalysisRun.id == run_uuid)
                )
                run = result.scalar_one_or_none()
                if not run:
                    logger.error("Analysis run %s not found", run_id)
                    return

                ctx_result = await db.execute(
                    select(ProjectContext).where(ProjectContext.project_id == project_uuid)
                )
                ctx = ctx_result.scalar_one_or_none()
                product_context: Optional[str] = ctx.product_description.strip() if ctx and ctx.product_description else None

            # Phase 0: Discovery
            update_run_progress(
                run_id=run_id,
                phase="event_discovery",
                message="Discovering sessions for event-based analysis",
                current_session_index=0,
                current_session_total=session_count,
            )

            recordings = await _discover(
                retrieval_client=retrieval_client,
                project_id=project_uuid,
                session_count=min(session_count, MAX_SESSIONS_TO_SUMMARIZE),
                force_reprocess=force_reprocess,
                session_ids=session_ids,
                filters=filters,
            )

            if not recordings:
                logger.info("Event pipeline [%s]: no eligible sessions found", run_id)
                async with async_session() as db:
                    run_obj = await db.get(AnalysisRun, run_uuid)
                    if run_obj:
                        run_obj.status = "completed"
                        run_obj.sessions_total = 0
                        await db.commit()
                complete_run_progress(run_id, issues_found=0)
                return

            async with async_session() as db:
                run_obj = await db.get(AnalysisRun, run_uuid)
                if run_obj:
                    run_obj.sessions_total = len(recordings)
                    await db.commit()

            # Phase 1+2: Fetch events, preprocess, and summarise each session
            session_results: dict[str, SessionSummaryResult] = {}
            session_metadata_map = {}

            validation_phase = (
                "event_summarisation_and_validation"
                if EVENT_PIPELINE_VIDEO_VALIDATION_ENABLED
                else "event_summarisation"
            )

            for batch_start in range(0, len(recordings), BATCH_SIZE):
                batch = recordings[batch_start:batch_start + BATCH_SIZE]
                phase_msg = (
                    f"Summarising & validating sessions"
                    if EVENT_PIPELINE_VIDEO_VALIDATION_ENABLED
                    else f"Summarising sessions"
                )
                update_run_progress(
                    run_id=run_id,
                    phase=validation_phase,
                    message=f"{phase_msg} {batch_start + 1}-{min(batch_start + BATCH_SIZE, len(recordings))}/{len(recordings)}",
                    current_session_index=batch_start + 1,
                    current_session_total=len(recordings),
                )

                tasks = [
                    _process_single_session(
                        retrieval_client=retrieval_client,
                        posthog=posthog,
                        gemini_client=gemini_client,
                        recording=rec,
                        project_id=project_uuid,
                        product_context=product_context,
                    )
                    for rec in batch
                ]
                results = await asyncio.gather(*tasks, return_exceptions=True)

                for rec, res in zip(batch, results):
                    if isinstance(res, Exception):
                        sentry_sdk.capture_exception(res)
                        logger.error("Event pipeline: session %s failed — %s", rec.id, res)
                        session_results[rec.id] = SessionSummaryResult(
                            session_id=rec.id, status="failed", error=str(res),
                        )
                    else:
                        session_results[rec.id] = res
                        if res.summary:
                            session_metadata_map[rec.id] = {
                                "replay_url": _get_replay_url(posthog, rec),
                                "distinct_id": rec.distinct_id,
                                "person_display": _person_display(rec),
                                "start_url": rec.start_url,
                                "start_time": rec.start_time,
                            }

                # Persist batch to DB
                await _persist_summaries(
                    project_id=project_uuid,
                    run_id=run_uuid,
                    results=[session_results[rec.id] for rec in batch],
                    recordings={rec.id: rec for rec in batch},
                    posthog=posthog,
                )

            # Check failure ratio
            succeeded = [r for r in session_results.values() if r.status == "success"]
            if len(recordings) > 0 and len(succeeded) / len(recordings) < FAILED_SESSION_SUMMARIES_MIN_RATIO:
                logger.error(
                    "Event pipeline [%s]: too many sessions failed (%d/%d)",
                    run_id, len(recordings) - len(succeeded), len(recordings),
                )

            successful_summaries = {
                r.session_id: r.summary
                for r in succeeded
                if r.summary is not None
            }

            event_timestamps = {}
            event_urls = {}
            event_contexts = {}
            for r in succeeded:
                if r.summary is not None:
                    event_timestamps[r.session_id] = r.event_id_to_timestamp_ms
                    event_urls[r.session_id] = r.url_mapping
                    event_contexts[r.session_id] = r.event_id_to_context

            total_loaded = len(successful_summaries)

        # ---------------------------------------------------------------
        # Phase 4: Cross-session pattern extraction (shared by both paths)
        # ---------------------------------------------------------------
        pattern_report_id: Optional[str] = None

        if len(successful_summaries) >= GROUP_SUMMARIES_MIN_SESSIONS:
            update_run_progress(
                run_id=run_id,
                phase="pattern_extraction",
                message=f"Extracting patterns from {len(successful_summaries)} sessions",
                current_session_index=total_loaded,
                current_session_total=total_loaded,
            )
            try:
                with start_span(name=f"pattern_extraction [{len(successful_summaries)} sessions]"):
                    report = await extract_patterns(
                        gemini_client=gemini_client,
                        session_summaries=successful_summaries,
                        session_metadata=session_metadata_map,
                        model=PATTERN_MODEL,
                        event_timestamps=event_timestamps,
                        event_urls=event_urls,
                        event_contexts=event_contexts,
                        execution_mode=execution_mode,
                    )
                pattern_report_id = await _persist_pattern_report(
                    project_id=project_uuid,
                    run_id=run_uuid,
                    report=report,
                    session_ids=list(successful_summaries.keys()),
                    execution_mode=execution_mode,
                )
                logger.info(
                    "Event pipeline [%s]: extracted %d patterns from %d sessions",
                    run_id, len(report.patterns), len(successful_summaries),
                )
            except Exception as exc:
                sentry_sdk.capture_exception(exc)
                logger.error("Event pipeline [%s]: pattern extraction failed — %s", run_id, exc)

        # Complete
        elapsed_s = time.monotonic() - t_start
        logger.info(
            "Event pipeline [%s]: completed in %.1fs — %d sessions, %s patterns",
            run_id, elapsed_s, total_loaded,
            len(report.patterns) if pattern_report_id else "no",
        )

        batch_with_issues = sum(
            1 for s in successful_summaries.values() if _count_issues(s) > 0
        )
        batch_without_issues = sum(
            1 for s in successful_summaries.values() if _count_issues(s) == 0
        )
        batch_groups_created = len(report.patterns) if pattern_report_id else 0

        async with async_session() as db:
            run_obj = await db.get(AnalysisRun, run_uuid)
            if run_obj:
                from datetime import datetime, timezone
                run_obj.status = "completed"
                run_obj.completed_at = datetime.now(timezone.utc)
                run_obj.sessions_processed = total_loaded
                run_obj.issues_found = 0 if reextract_only else sum(
                    _count_issues(r.summary) for r in succeeded if r.summary
                )
                run_obj.sessions_with_issues = batch_with_issues
                run_obj.sessions_without_issues = batch_without_issues
                run_obj.groups_created = batch_groups_created
                await db.commit()
        complete_run_progress(run_id, issues_found=0)

    except PostHogPermissionError as exc:
        sentry_sdk.capture_exception(exc)
        logger.error("Event pipeline [%s]: PostHog permission error — %s", run_id, exc)
        if not await mark_run_failed(run_id, error_message=str(exc)):
            fail_run_progress(run_id, error_message=str(exc))

    except Exception as exc:
        sentry_sdk.capture_exception(exc)
        logger.exception("Event pipeline [%s]: unexpected error", run_id)
        if not await mark_run_failed(run_id, error_message=repr(exc)):
            fail_run_progress(run_id, error_message=repr(exc))


# ---------------------------------------------------------------------------
# Per-session processing
# ---------------------------------------------------------------------------

async def _process_single_session(
    retrieval_client: PipelinePostHogClient,
    posthog: PostHogClient,
    gemini_client: Any,
    recording: SessionRecordingMetadata,
    project_id: uuid.UUID,
    product_context: Optional[str] = None,
) -> SessionSummaryResult:
    """Fetch events, preprocess, and summarise a single session."""
    session_id = recording.id

    with start_span(name=f"process_session [{session_id[:12]}]"):
        current_span().log(metadata={"session_id": session_id})
        return await _process_single_session_inner(
            retrieval_client, posthog, gemini_client, recording, project_id,
            product_context=product_context,
        )


async def _process_single_session_inner(
    retrieval_client: PipelinePostHogClient,
    posthog: PostHogClient,
    gemini_client: Any,
    recording: SessionRecordingMetadata,
    project_id: uuid.UUID,
    product_context: Optional[str] = None,
) -> SessionSummaryResult:
    session_id = recording.id

    duration_ms = (recording.recording_duration or 0) * 1000
    if duration_ms < MIN_SESSION_DURATION_FOR_SUMMARY_MS:
        return SessionSummaryResult(
            session_id=session_id, status="skipped", error="Session too short",
        )

    # Fetch events via HogQL
    query_events = await retrieval_client.query_session_events(
        session_id=session_id,
        session_start=recording.start_time,
        session_end=recording.end_time,
    )
    events = [
        {
            "event": ev.event,
            "timestamp": ev.timestamp,
            "properties": ev.properties or {},
        }
        for ev in query_events
    ]

    if not events:
        return SessionSummaryResult(
            session_id=session_id, status="skipped", error="No events found",
        )

    # Log event type breakdown to diagnose console/network extraction
    event_type_counts: dict[str, int] = {}
    for ev in events:
        t = ev.get("event", "?")
        event_type_counts[t] = event_type_counts.get(t, 0) + 1
    logger.info(
        "Session %s: %d events, types: %s",
        session_id, len(events), event_type_counts,
    )

    # Extract console/network from query events
    console_logs = _console_from_query_events(events)
    network_requests = _network_from_query_events(events)
    logger.info(
        "Session %s: extracted %d console logs, %d network requests from query events",
        session_id, len(console_logs), len(network_requests),
    )

    # Build metadata
    session_meta = {
        "duration": recording.recording_duration,
        "start_time": recording.start_time,
        "end_time": recording.end_time,
        "click_count": recording.click_count,
        "keypress_count": recording.keypress_count,
        "console_error_count": recording.console_error_count,
        "start_url": recording.start_url,
        "distinct_id": recording.distinct_id,
    }

    # Phase 1: Preprocess
    preprocessed = preprocess_session_events(
        session_id=session_id,
        events=events,
        session_metadata=session_meta,
    )

    if preprocessed.event_count == 0:
        return SessionSummaryResult(
            session_id=session_id, status="skipped", error="No events after filtering",
        )

    # Phase 2: Summarise
    summary = await summarize_single_session(
        gemini_client=gemini_client,
        preprocessed=preprocessed,
        model=SUMMARY_MODEL,
        product_context=product_context,
    )

    # Phase 3: Filter console/network to errors + API requests around issue time
    issue_ts = _resolve_issue_timestamp_ms(summary, preprocessed.event_id_to_timestamp_ms)
    console_logs, network_requests = _filter_console_and_network(
        console_logs, network_requests, issue_ts,
    )
    logger.info(
        "Session %s: after filtering — %d console errors, %d API requests (issue_ts=%s)",
        session_id, len(console_logs), len(network_requests), issue_ts,
    )

    # Phase 4: Video validation for blocking exceptions (opt-in)
    video_validated = False
    if EVENT_PIPELINE_VIDEO_VALIDATION_ENABLED and _has_blocking_exceptions(summary):
        try:
            with start_span(name="ingest_session_blobs"):
                blob_result = await ingest_session_blobs(
                    client=retrieval_client, session_id=session_id,
                )
            if blob_result.events:
                output_dir = Path(f"/tmp/flick_validation/{session_id}")
                summary = await validate_blocking_exceptions(
                    gemini_client=gemini_client,
                    summary=summary,
                    blob_events=blob_result.events,
                    session_id=session_id,
                    event_id_to_timestamp_ms=preprocessed.event_id_to_timestamp_ms,
                    output_dir=output_dir,
                )
                video_validated = True
                _cleanup_dir(output_dir)
        except Exception as exc:
            sentry_sdk.capture_exception(exc)
            logger.warning(
                "Event pipeline: video validation failed for %s — %s",
                session_id, exc,
            )

    return SessionSummaryResult(
        session_id=session_id,
        status="success",
        summary=summary,
        video_validated=video_validated,
        model_used=SUMMARY_MODEL,
        event_count=preprocessed.event_count,
        event_ids_mapping=preprocessed.event_ids_mapping,
        event_id_to_timestamp_ms=preprocessed.event_id_to_timestamp_ms,
        url_mapping=preprocessed.url_mapping,
        event_id_to_context=preprocessed.event_id_to_context,
        console_logs=console_logs,
        network_requests=network_requests,
    )


def _has_blocking_exceptions(summary: SingleSessionSummary) -> bool:
    """Return True if the summary contains any blocking exceptions."""
    from src.posthog_pipeline.summarization.summary_models import ExceptionSeverity
    for segment in summary.segments:
        for action in segment.key_actions:
            if action.exception == ExceptionSeverity.BLOCKING:
                return True
    return False


# ---------------------------------------------------------------------------
# Console / Network filtering
# ---------------------------------------------------------------------------

_WINDOW_BEFORE_MS = 10_000    # 10 seconds before issue
_WINDOW_AFTER_MS = 180_000    # 3 minutes after issue

_STATIC_ASSET_SUFFIXES = (
    ".js", ".css", ".png", ".jpg", ".jpeg", ".gif", ".svg",
    ".woff", ".woff2", ".ttf", ".ico", ".map",
)


def _resolve_issue_timestamp_ms(
    summary: SingleSessionSummary,
    event_id_to_timestamp_ms: dict[str, int],
) -> int | None:
    """Find the timestamp of the first key_action with an exception, or fall back to segment start."""
    for segment in summary.segments:
        for action in segment.key_actions:
            if action.exception is not None:
                ts = event_id_to_timestamp_ms.get(action.event_id)
                if ts is not None:
                    return ts
    # Fallback: start of first segment
    if summary.segments:
        return event_id_to_timestamp_ms.get(summary.segments[0].start_event_id)
    return None


def _filter_console_and_network(
    console_logs: list,
    network_requests: list,
    issue_ts: int | None,
) -> tuple[list, list]:
    """Filter console to errors-only and network to API requests, within a time window around the issue."""
    if issue_ts is not None:
        window_start = issue_ts - _WINDOW_BEFORE_MS
        window_end = issue_ts + _WINDOW_AFTER_MS
        filtered_console = [
            e for e in console_logs
            if e.level == "error" and window_start <= e.timestamp <= window_end
        ]
        filtered_network = [
            r for r in network_requests
            if not any(r.url.rstrip("/").lower().endswith(s) for s in _STATIC_ASSET_SUFFIXES)
            and window_start <= r.timestamp <= window_end
        ]
    else:
        # No issue timestamp — still filter by type, no time window
        filtered_console = [e for e in console_logs if e.level == "error"]
        filtered_network = [
            r for r in network_requests
            if not any(r.url.rstrip("/").lower().endswith(s) for s in _STATIC_ASSET_SUFFIXES)
        ]
    return filtered_console, filtered_network


def _cleanup_dir(path: Path) -> None:
    """Silently remove a directory tree."""
    import shutil
    try:
        shutil.rmtree(path, ignore_errors=True)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Load existing summaries (for reextract_only mode)
# ---------------------------------------------------------------------------

async def _load_existing_summaries(
    project_id: uuid.UUID,
    limit: int,
) -> list[EventSessionSummary]:
    """Load the latest N session summaries from the DB."""
    async with async_session() as db:
        result = await db.execute(
            select(EventSessionSummary)
            .where(EventSessionSummary.project_id == project_id)
            .order_by(desc(EventSessionSummary.created_at))
            .limit(limit)
        )
        return list(result.scalars().all())


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------

async def _discover(
    retrieval_client: PipelinePostHogClient,
    project_id: uuid.UUID,
    session_count: int,
    force_reprocess: bool,
    session_ids: Optional[list[str]],
    filters: Optional[dict],
) -> list[SessionRecordingMetadata]:
    """Discover sessions, excluding already-summarised ones."""
    already_processed: set[str] = set()
    if not force_reprocess:
        async with async_session() as db:
            existing = await db.execute(
                select(EventSessionSummary.session_id).where(
                    EventSessionSummary.project_id == project_id,
                )
            )
            already_processed = set(existing.scalars().all())

    parsed_filters = (
        SessionDiscoveryFilters.model_validate(filters)
        if filters
        else None
    )

    if session_ids:
        ctx = SessionDiscoveryContext(
            trigger_mode=DiscoveryTriggerMode.ON_DEMAND_SELECTION,
            session_limit=len(session_ids),
            selected_session_ids=session_ids,
            date_from="-30d",
            min_completed_age_hours=0,
            exclude_session_ids=already_processed or None,
        )
    else:
        ctx = build_manual_ui_context(
            session_limit=session_count,
            date_from="-45d",
            filters=parsed_filters,
            exclude_session_ids=already_processed or None,
        )

    return await discover_sessions(retrieval_client, ctx)


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------

async def _persist_summaries(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    results: list[SessionSummaryResult],
    recordings: dict[str, SessionRecordingMetadata],
    posthog: PostHogClient,
) -> None:
    async def _do(db):
        for res in results:
            if res.status != "success" or res.summary is None:
                continue
            rec = recordings.get(res.session_id)
            replay_url = _get_replay_url(posthog, rec) if rec else None

            existing = await db.execute(
                select(EventSessionSummary).where(
                    EventSessionSummary.project_id == project_id,
                    EventSessionSummary.session_id == res.session_id,
                )
            )
            row = existing.scalar_one_or_none()

            summary_data = res.summary.model_dump(mode="json", exclude_none=True)

            if row:
                row.summary = summary_data
                row.model_used = res.model_used
                row.video_validated = res.video_validated
                row.event_count = res.event_count
                row.url_mapping = res.url_mapping
                row.event_ids_mapping = res.event_ids_mapping
                if row.session_metadata:
                    row.session_metadata = {
                        **row.session_metadata,
                        "person_display": _person_display(rec) if rec else None,
                        "start_time": rec.start_time if rec else None,
                        "console_logs": [e.model_dump() for e in res.console_logs] if res.console_logs else [],
                        "network_requests": [r.model_dump() for r in res.network_requests] if res.network_requests else [],
                    }
            else:
                db.add(EventSessionSummary(
                    project_id=project_id,
                    run_id=run_id,
                    session_id=res.session_id,
                    summary=summary_data,
                    model_used=res.model_used,
                    video_validated=res.video_validated,
                    event_count=res.event_count,
                    url_mapping=res.url_mapping,
                    event_ids_mapping=res.event_ids_mapping,
                    replay_url=replay_url,
                    session_metadata={
                        "duration": rec.recording_duration if rec else None,
                        "start_url": rec.start_url if rec else None,
                        "distinct_id": rec.distinct_id if rec else None,
                        "person_display": _person_display(rec) if rec else None,
                        "start_time": rec.start_time if rec else None,
                        "console_logs": [e.model_dump() for e in res.console_logs] if res.console_logs else [],
                        "network_requests": [r.model_dump() for r in res.network_requests] if res.network_requests else [],
                    },
                ))

    await db_retry(_do)


async def _persist_pattern_report(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    report: Any,
    session_ids: list[str],
    execution_mode: str,
) -> str:
    report_id = str(uuid.uuid4())

    async def _do(db):
        db.add(SessionPatternReport(
            id=uuid.UUID(report_id),
            project_id=project_id,
            run_id=run_id,
            title="Event-based Pattern Report",
            session_ids=session_ids,
            patterns=report.model_dump(mode="json", exclude_none=True),
            sessions_analyzed=report.sessions_analyzed,
            sessions_succeeded=report.sessions_succeeded,
            model_used=PATTERN_MODEL,
            execution_mode=execution_mode,
        ))

    await db_retry(_do)

    # Temporary: dump report JSON for local debugging
    import json as _json
    from pathlib import Path as _Path
    _debug_path = _Path(__file__).resolve().parents[2] / "pattern_report_embedding.json"
    _debug_path.write_text(_json.dumps(
        report.model_dump(mode="json", exclude_none=True),
        indent=2,
        ensure_ascii=False,
    ))
    logger.info("Debug: wrote pattern report to %s", _debug_path)

    return report_id


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _load_clients(project_id: str, db):
    result = await db.execute(
        select(Project).where(Project.id == uuid.UUID(project_id))
    )
    project = result.scalar_one_or_none()
    if not project:
        raise ValueError(f"Project {project_id} not found")

    credentials_result = await db.execute(
        select(ProjectCredential).where(
            ProjectCredential.project_id == project.id,
        )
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


def _get_replay_url(posthog: PostHogClient, recording: Optional[SessionRecordingMetadata]) -> Optional[str]:
    if recording is None:
        return None
    return posthog.get_direct_replay_url(recording.id)


def _count_issues(summary: SingleSessionSummary) -> int:
    """Count flagged issues (exceptions, confusion, abandonment) in a summary."""
    count = 0
    for seg in summary.segments:
        for action in seg.key_actions:
            if action.exception is not None:
                count += 1
            if action.confusion:
                count += 1
            if action.abandonment:
                count += 1
    return count
