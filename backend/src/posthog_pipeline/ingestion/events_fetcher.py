from __future__ import annotations

from typing import Any, Optional

from src.posthog_pipeline.client.posthog_client import PipelinePostHogClient


async def fetch_session_events(
    client: PipelinePostHogClient,
    session_id: str,
    session_start: Optional[str] = None,
    session_end: Optional[str] = None,
) -> list[dict[str, Any]]:
    query_events = await client.query_session_events(
        session_id=session_id,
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
