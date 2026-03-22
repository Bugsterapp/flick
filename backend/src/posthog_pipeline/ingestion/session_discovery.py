from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import StrEnum
from typing import Optional

from src.posthog_pipeline.client.posthog_client import PipelinePostHogClient
from src.posthog_pipeline.client.types import SessionDiscoveryFilters, SessionRecordingMetadata

logger = logging.getLogger(__name__)

MIN_SESSION_DURATION_S = 60


class DiscoveryTriggerMode(StrEnum):
    MANUAL_UI = "manual_ui"
    CRON_BATCH = "cron_batch"
    EVENT_TRIGGERED = "event_triggered"
    ON_DEMAND_SELECTION = "on_demand_selection"


@dataclass(slots=True)
class SessionDiscoveryContext:
    trigger_mode: DiscoveryTriggerMode
    session_limit: int
    date_from: Optional[str] = None
    date_to: Optional[str] = None
    selected_session_ids: Optional[list[str]] = None
    min_completed_age_hours: int = 2
    filters: Optional[SessionDiscoveryFilters] = None
    exclude_session_ids: Optional[set[str]] = None


async def discover_sessions(
    client: PipelinePostHogClient,
    context: SessionDiscoveryContext,
) -> list[SessionRecordingMetadata]:
    """
    Phase 0: discover candidate sessions for ingestion.

    Uses a HogQL query to push age, completion, content, and exclusion
    filters into ClickHouse, then fetches only the final candidates
    individually via get_recording().  Falls back to REST pagination
    if the HogQL path fails.
    """
    session_limit = max(1, context.session_limit)
    exclude_ids = context.exclude_session_ids or set()

    logger.info(
        "discover_sessions: mode=%s, target=%d, date_from=%s, date_to=%s, "
        "min_age_hours=%d, exclude_ids_count=%d, filters=%s",
        context.trigger_mode, session_limit, context.date_from, context.date_to,
        context.min_completed_age_hours, len(exclude_ids),
        context.filters.model_dump(exclude_none=True) if context.filters else None,
    )

    try:
        recordings = await _hogql_first_discovery(client, context, session_limit, exclude_ids)
    except Exception:
        logger.warning(
            "discover_sessions: HogQL-first discovery failed, "
            "falling back to REST pagination",
            exc_info=True,
        )
        recordings = await _rest_pagination_discovery(client, context, session_limit, exclude_ids)

    sorted_sessions = sorted(recordings, key=_session_sort_key, reverse=True)
    return sorted_sessions[:session_limit]


# ---------------------------------------------------------------------------
# Primary path: HogQL-first discovery
# ---------------------------------------------------------------------------

async def _hogql_first_discovery(
    client: PipelinePostHogClient,
    context: SessionDiscoveryContext,
    session_limit: int,
    exclude_ids: set[str],
) -> list[SessionRecordingMetadata]:
    """Query ClickHouse for eligible session IDs, then fetch metadata individually."""

    hogql_limit = min(session_limit * 3, 2000)
    filters = context.filters if (context.filters and not context.filters.is_empty()) else None

    if filters is None:
        filters = SessionDiscoveryFilters(min_duration_seconds=MIN_SESSION_DURATION_S)
    elif not filters.min_duration_seconds or filters.min_duration_seconds < MIN_SESSION_DURATION_S:
        filters = filters.model_copy(update={"min_duration_seconds": MIN_SESSION_DURATION_S})

    candidate_ids = await client.query_filtered_session_ids(
        filters=filters,
        date_from=context.date_from or "-45d",
        date_to=context.date_to,
        limit=hogql_limit,
        min_completed_age_hours=context.min_completed_age_hours,
        exclude_session_ids=exclude_ids or None,
    )

    if not candidate_ids:
        logger.info("discover_sessions [hogql]: query returned 0 candidates")
        return []

    logger.info(
        "discover_sessions [hogql]: query returned %d candidates, "
        "need %d validated sessions",
        len(candidate_ids), session_limit,
    )

    collected: list[SessionRecordingMetadata] = []
    total_fetched = 0
    skipped_ongoing = 0
    skipped_too_new = 0
    batch_size = session_limit

    for batch_start in range(0, len(candidate_ids), batch_size):
        batch_ids = candidate_ids[batch_start : batch_start + batch_size]
        recordings = await _fetch_recordings_parallel(client, batch_ids)
        total_fetched += len(recordings)

        for rec in recordings:
            if not _is_completed_recording(rec):
                skipped_ongoing += 1
                logger.debug(
                    "discover_sessions [hogql]: post-fetch skip %s — "
                    "ongoing=%s, end_time=%s",
                    rec.id, rec.ongoing, rec.end_time,
                )
                continue
            if not _is_old_enough(rec, context.min_completed_age_hours):
                skipped_too_new += 1
                logger.debug(
                    "discover_sessions [hogql]: post-fetch skip %s — "
                    "end_time=%s, min_age=%dh (too new)",
                    rec.id, rec.end_time, context.min_completed_age_hours,
                )
                continue
            collected.append(rec)
            if len(collected) >= session_limit:
                break

        if len(collected) >= session_limit:
            break

    logger.info(
        "discover_sessions [hogql]: fetched=%d, collected=%d, "
        "skipped_ongoing=%d, skipped_too_new=%d",
        total_fetched, len(collected), skipped_ongoing, skipped_too_new,
    )

    if not collected and candidate_ids:
        logger.warning(
            "discover_sessions [hogql]: all %d candidates were "
            "filtered out during post-fetch validation",
            len(candidate_ids),
        )

    return collected


async def _fetch_recordings_parallel(
    client: PipelinePostHogClient,
    session_ids: list[str],
) -> list[SessionRecordingMetadata]:
    """Fetch individual recording metadata in parallel, skipping failures."""

    async def _safe_get(sid: str) -> SessionRecordingMetadata | None:
        try:
            return await client.get_recording(sid)
        except Exception:
            logger.warning("discover_sessions: failed to fetch recording %s", sid, exc_info=True)
            return None

    results = await asyncio.gather(*[_safe_get(sid) for sid in session_ids])
    return [r for r in results if r is not None]


# ---------------------------------------------------------------------------
# Fallback path: REST pagination (legacy behaviour)
# ---------------------------------------------------------------------------

async def _rest_pagination_discovery(
    client: PipelinePostHogClient,
    context: SessionDiscoveryContext,
    session_limit: int,
    exclude_ids: set[str],
) -> list[SessionRecordingMetadata]:
    """Original REST pagination loop kept as a fallback."""

    selected_ids = set(context.selected_session_ids or [])
    collected: list[SessionRecordingMetadata] = []
    offset = 0
    page_limit = min(100, max(25, session_limit))
    max_pages = 50

    total_seen = 0
    skipped_ongoing = 0
    skipped_too_new = 0
    skipped_not_selected = 0
    skipped_already_processed = 0
    page_num = 0

    while page_num < max_pages and len(collected) < session_limit:
        page = await client.list_recordings(
            limit=page_limit,
            offset=offset,
            date_from=context.date_from,
            date_to=context.date_to,
        )
        if not page.results:
            break

        for recording in page.results:
            total_seen += 1
            if not _is_completed_recording(recording):
                skipped_ongoing += 1
                continue
            if not _is_old_enough(recording, context.min_completed_age_hours):
                skipped_too_new += 1
                continue
            if selected_ids and recording.id not in selected_ids:
                skipped_not_selected += 1
                continue
            if recording.id in exclude_ids:
                skipped_already_processed += 1
                continue
            collected.append(recording)
            if len(collected) >= session_limit:
                break

        offset += page_limit
        page_num += 1
        if len(page.results) < page_limit:
            break

    logger.info(
        "discover_sessions [rest-fallback]: scanned %d recordings across %d pages — "
        "target=%d, collected=%d, skipped_ongoing=%d, skipped_too_new=%d, "
        "skipped_not_selected=%d, skipped_already_processed=%d",
        total_seen, page_num, session_limit,
        len(collected), skipped_ongoing, skipped_too_new, skipped_not_selected,
        skipped_already_processed,
    )

    return collected


def build_manual_ui_context(
    session_limit: int,
    date_from: str = "-45d",
    filters: Optional[SessionDiscoveryFilters] = None,
    exclude_session_ids: Optional[set[str]] = None,
) -> SessionDiscoveryContext:
    return SessionDiscoveryContext(
        trigger_mode=DiscoveryTriggerMode.MANUAL_UI,
        session_limit=session_limit,
        date_from=date_from,
        filters=filters,
        exclude_session_ids=exclude_session_ids,
    )


def _is_completed_recording(recording: SessionRecordingMetadata) -> bool:
    if recording.ongoing:
        return False
    return bool(recording.end_time)


def _is_old_enough(recording: SessionRecordingMetadata, min_age_hours: int) -> bool:
    if min_age_hours <= 0:
        return True
    if not recording.end_time:
        return False

    parsed_end_time = _parse_iso_datetime(recording.end_time)
    if parsed_end_time is None:
        return True
    return parsed_end_time <= datetime.now(timezone.utc) - timedelta(hours=min_age_hours)


def _parse_iso_datetime(value: str) -> Optional[datetime]:
    normalized = value.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _session_sort_key(recording: SessionRecordingMetadata) -> datetime:
    """
    Sort by latest finished session first.
    Fallback order: end_time -> start_time -> unix epoch.
    """
    end_dt = _parse_iso_datetime(recording.end_time) if recording.end_time else None
    if end_dt:
        return end_dt
    start_dt = _parse_iso_datetime(recording.start_time) if recording.start_time else None
    if start_dt:
        return start_dt
    return datetime.fromtimestamp(0, tz=timezone.utc)
