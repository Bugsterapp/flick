from __future__ import annotations

from typing import Any, Optional

from src.posthog_pipeline.client.posthog_client import PipelinePostHogClient


async def fetch_session_events(
    client: PipelinePostHogClient,
    session_id: str,
    session_start: Optional[str] = None,
    session_end: Optional[str] = None,
    extra_event_names: Optional[list[str]] = None,
) -> list[dict[str, Any]]:
    event_names = None
    if extra_event_names:
        # Merge extra event names with the defaults (handled by query_session_events)
        default_names = [
            "$exception", "$pageview", "$pageleave", "$rageclick", "$dead_click",
            "$autocapture", "$web_vitals", "$network_request", "$performance_event",
            "$console_log",
        ]
        event_names = default_names + [n for n in extra_event_names if n not in default_names]
    query_events = await client.query_session_events(
        session_id=session_id,
        event_names=event_names,
        session_start=session_start,
        session_end=session_end,
    )
    normalized: list[dict[str, Any]] = []
    for item in query_events:
        normalized.append(
            {
                "timestamp": item.timestamp,
                "event": item.event,
                "distinct_id": item.distinct_id,
                "properties": item.properties or {},
            }
        )
    return normalized
