from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any

from src.posthog_pipeline.client.posthog_client import PipelinePostHogClient
from src.posthog_pipeline.client.types import SessionRecordingMetadata
from src.posthog_pipeline.ingestion.blob_ingester import (
    blob_events_to_analyzer_events,
    ingest_session_blobs,
)
from src.posthog_pipeline.ingestion.events_fetcher import fetch_session_events
from src.posthog_pipeline.models.rrweb import ParsedBlobEvent

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class SessionIngestionResult:
    recording: SessionRecordingMetadata
    blob_events_count: int
    blob_events: list[ParsedBlobEvent]
    analyzer_events: list[dict[str, Any]]
    ingestion_failed: bool = False


async def ingest_session_for_analysis(
    client: PipelinePostHogClient,
    recording: SessionRecordingMetadata,
) -> SessionIngestionResult:
    blob_task = ingest_session_blobs(client=client, session_id=recording.id)
    query_task = fetch_session_events(client=client, session_id=recording.id)
    blob_result, query_result = await asyncio.gather(blob_task, query_task, return_exceptions=True)

    blob_failed = isinstance(blob_result, BaseException)
    query_failed = isinstance(query_result, BaseException)

    if blob_failed:
        logger.warning(
            "Blob ingestion failed for session %s: %s: %s",
            recording.id, type(blob_result).__name__, blob_result,
            exc_info=blob_result,
        )
        blob_events = []
    else:
        blob_events = blob_result

    if query_failed:
        logger.warning(
            "Query event fetch failed for session %s: %s: %s",
            recording.id, type(query_result).__name__, query_result,
            exc_info=query_result,
        )
        query_events = []
    else:
        query_events = query_result

    rrweb_events = blob_events_to_analyzer_events(blob_events)
    analyzer_events = query_events if query_events else rrweb_events

    if query_events and rrweb_events:
        # Keep analyzer payload small while still enriching with rrweb URL context.
        analyzer_events.extend(rrweb_events[:20])

    return SessionIngestionResult(
        recording=recording,
        blob_events_count=len(blob_events),
        blob_events=blob_events,
        analyzer_events=analyzer_events,
        ingestion_failed=blob_failed or query_failed,
    )
