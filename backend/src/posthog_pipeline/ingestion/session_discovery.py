from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import StrEnum
from typing import Optional

from src.posthog_pipeline.client.posthog_client import PipelinePostHogClient
from src.posthog_pipeline.client.types import SessionRecordingMetadata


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


async def discover_sessions(
    client: PipelinePostHogClient,
    context: SessionDiscoveryContext,
) -> list[SessionRecordingMetadata]:
    """
    Phase 0: discover candidate sessions for ingestion.

    Filtering is intentionally minimal for now:
    - keep completed recordings only (ongoing=False and end_time set)
    - keep recordings older than min_completed_age_hours
    """
    session_limit = max(1, context.session_limit)
    selected_ids = set(context.selected_session_ids or [])
    collected: list[SessionRecordingMetadata] = []
    offset = 0
    page_limit = min(100, max(25, session_limit))
    max_pages = 10
    for _ in range(max_pages):
        page = await client.list_recordings(
            limit=page_limit,
            offset=offset,
            date_from=context.date_from,
            date_to=context.date_to,
        )
        if not page.results:
            break

        for recording in page.results:
            if not _is_completed_recording(recording):
                continue
            if not _is_old_enough(recording, context.min_completed_age_hours):
                continue
            if selected_ids and recording.id not in selected_ids:
                continue
            collected.append(recording)

        offset += page_limit
        # Some PostHog deployments return next=None even when offset pagination works.
        # Continue while we still receive full pages.
        if len(page.results) < page_limit:
            break

    sorted_sessions = sorted(collected, key=_session_sort_key, reverse=True)
    return sorted_sessions[:session_limit]


def build_manual_ui_context(session_limit: int, date_from: str = "-7d") -> SessionDiscoveryContext:
    return SessionDiscoveryContext(
        trigger_mode=DiscoveryTriggerMode.MANUAL_UI,
        session_limit=session_limit,
        date_from=date_from,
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
