from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

from src.posthog_pipeline.client.posthog_client import PipelinePostHogClient
from src.posthog_pipeline.client.types import SessionRecordingMetadata
from src.posthog_pipeline.ingestion.blob_ingester import (
    blob_events_to_analyzer_events,
    ingest_session_blobs,
)
from src.posthog_pipeline.ingestion.events_fetcher import fetch_session_events


@dataclass(slots=True)
class SessionIngestionResult:
    recording: SessionRecordingMetadata
    blob_events_count: int
    analyzer_events: list[dict[str, Any]]


async def ingest_session_for_analysis(
    client: PipelinePostHogClient,
    recording: SessionRecordingMetadata,
) -> SessionIngestionResult:
    blob_task = ingest_session_blobs(client=client, session_id=recording.id)
    query_task = fetch_session_events(client=client, session_id=recording.id)
    blob_events, query_events = await asyncio.gather(blob_task, query_task, return_exceptions=False)

    rrweb_events = blob_events_to_analyzer_events(blob_events)
    analyzer_events = query_events if query_events else rrweb_events

    if query_events and rrweb_events:
        # Keep analyzer payload small while still enriching with rrweb URL context.
        analyzer_events.extend(rrweb_events[:20])

    return SessionIngestionResult(
        recording=recording,
        blob_events_count=len(blob_events),
        analyzer_events=analyzer_events,
    )
