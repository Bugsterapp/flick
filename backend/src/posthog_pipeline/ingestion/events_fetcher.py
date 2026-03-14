from __future__ import annotations

from typing import Any

from src.posthog_pipeline.client.posthog_client import PipelinePostHogClient


async def fetch_session_events(
    client: PipelinePostHogClient,
    session_id: str,
) -> list[dict[str, Any]]:
    query_events = await client.query_session_events(session_id=session_id)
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
