from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import StrEnum
from typing import Optional

from src.posthog_pipeline.client.posthog_client import PipelinePostHogClient
from src.posthog_pipeline.client.types import SessionDiscoveryFilters, SessionRecordingMetadata

logger = logging.getLogger(__name__)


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

    When filters are present, a HogQL pre-query estimates whether the filter
    has any matches server-side in ClickHouse before paginating through the
    REST API.
    """
    session_limit = max(1, context.session_limit)
    exclude_ids = context.exclude_session_ids or set()

    if context.filters and not context.filters.is_empty():
        logger.info(
            "discover_sessions: running HogQL pre-filter (filters=%s)",
            context.filters.model_dump(exclude_none=True),
        )
        hogql_limit = min(session_limit * 5, 2000)
        filtered_ids = await client.query_filtered_session_ids(
            filters=context.filters,
            date_from=context.date_from or "-7d",
            date_to=context.date_to,
            limit=hogql_limit,
        )
        if not filtered_ids:
            logger.warning("discover_sessions: HogQL pre-filter returned 0 sessions")
            return []
        if exclude_ids:
            before = len(filtered_ids)
            filtered_ids = [sid for sid in filtered_ids if sid not in exclude_ids]
            logger.info(
                "discover_sessions: HogQL pre-filter found %d candidates, "
                "%d remain after excluding already-processed",
                before, len(filtered_ids),
            )
            if not filtered_ids:
                logger.warning("discover_sessions: all HogQL candidates already processed")
                return []
        else:
            logger.info(
                "discover_sessions: HogQL pre-filter found %d candidate sessions; "
                "constraining REST pagination to prefiltered IDs",
                len(filtered_ids),
            )

    selected_ids = set(context.selected_session_ids or [])
    if context.filters and not context.filters.is_empty() and filtered_ids:
        selected_ids = selected_ids | set(filtered_ids) if selected_ids else set(filtered_ids)
    collected: list[SessionRecordingMetadata] = []
    offset = 0
    page_limit = min(100, max(25, session_limit))
    max_pages = 50

    logger.info(
        "discover_sessions: mode=%s, target=%d, date_from=%s, date_to=%s, "
        "selected_ids=%s, min_age_hours=%d, exclude_ids_count=%d",
        context.trigger_mode, session_limit, context.date_from, context.date_to,
        list(selected_ids) if selected_ids else None,
        context.min_completed_age_hours,
        len(exclude_ids),
    )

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
            logger.debug("discover_sessions: page %d returned 0 results, stopping", page_num)
            break

        logger.debug(
            "discover_sessions: page %d returned %d recordings (offset=%d, collected=%d/%d)",
            page_num, len(page.results), offset, len(collected), session_limit,
        )

        for recording in page.results:
            total_seen += 1
            if not _is_completed_recording(recording):
                skipped_ongoing += 1
                if selected_ids and recording.id in selected_ids:
                    logger.warning(
                        "discover_sessions: selected session %s SKIPPED — "
                        "ongoing=%s, end_time=%s (not completed)",
                        recording.id, recording.ongoing, recording.end_time,
                    )
                continue
            if not _is_old_enough(recording, context.min_completed_age_hours):
                skipped_too_new += 1
                if selected_ids and recording.id in selected_ids:
                    logger.warning(
                        "discover_sessions: selected session %s SKIPPED — "
                        "end_time=%s, min_age=%dh (too new)",
                        recording.id, recording.end_time,
                        context.min_completed_age_hours,
                    )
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
        "discover_sessions: scanned %d recordings across %d pages — "
        "target=%d, collected=%d, skipped_ongoing=%d, skipped_too_new=%d, "
        "skipped_not_selected=%d, skipped_already_processed=%d",
        total_seen, page_num, session_limit,
        len(collected), skipped_ongoing, skipped_too_new, skipped_not_selected,
        skipped_already_processed,
    )

    if selected_ids and not collected:
        logger.warning(
            "discover_sessions: NONE of the selected sessions (%s) were found "
            "in %d scanned recordings across %d pages. They may be outside the "
            "date range (%s) or beyond the pagination safety cap (%d pages x %d per page).",
            list(selected_ids), total_seen, page_num, context.date_from,
            max_pages, page_limit,
        )

    sorted_sessions = sorted(collected, key=_session_sort_key, reverse=True)
    return sorted_sessions[:session_limit]


def build_manual_ui_context(
    session_limit: int,
    date_from: str = "-7d",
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
        # Do not hard-fail on unknown datetime shapes.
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
