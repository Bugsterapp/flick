"""Debug script for the session ingestion + extraction pipeline.

Usage:
    python scripts/debug_pipeline.py <session_id>

Requires environment variables (or CLI args):
    POSTHOG_API_KEY
    POSTHOG_HOST
    POSTHOG_PROJECT_ID
"""
import argparse
import asyncio
import logging
import os
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone

script_dir = os.path.dirname(os.path.abspath(__file__))
backend_dir = os.path.dirname(script_dir)
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s [%(name)s] %(message)s",
)

from src.posthog_pipeline.client.posthog_client import PipelinePostHogClient
from src.posthog_pipeline.client.types import SessionRecordingMetadata
from src.posthog_pipeline.ingestion.orchestrator import (
    ingest_session_for_analysis,
    SessionIngestionResult,
)
from src.posthog_pipeline.extraction.pipeline import extract_all_streams
from src.posthog_pipeline.extraction.models import SessionStreams


def _format_ts(epoch_ms: int) -> str:
    try:
        dt = datetime.fromtimestamp(epoch_ms / 1000, tz=timezone.utc)
        return dt.strftime("%Y-%m-%d %H:%M:%S UTC")
    except (OSError, ValueError, OverflowError):
        return str(epoch_ms)


async def checkpoint_connect(
    api_key: str, host: str, project_id: str, session_id: str
) -> tuple[PipelinePostHogClient, SessionRecordingMetadata]:
    print(f"\n--- CHECKPOINT 1: Connect ---")
    client = PipelinePostHogClient(api_key=api_key, host=host, project_id=project_id)

    t0 = time.monotonic()
    recording = await client.get_recording(session_id)
    t1 = time.monotonic()

    print(f"Fetched recording in {t1 - t0:.2f}s")
    print(f"Recording ID: {recording.id}")
    print(f"Duration: {recording.recording_duration}s")
    print(f"Start URL: {recording.start_url}")
    print(f"Click count: {recording.click_count}")
    return client, recording


async def checkpoint_ingestion(
    client: PipelinePostHogClient, recording: SessionRecordingMetadata
) -> SessionIngestionResult:
    print(f"\n--- CHECKPOINT 2: Ingestion ---")

    t0 = time.monotonic()
    ingestion_result = await ingest_session_for_analysis(client=client, recording=recording)
    t1 = time.monotonic()

    print(f"Ingestion completed in {t1 - t0:.2f}s")
    print(f"Blob events count: {ingestion_result.blob_events_count}")
    print(f"Analyzer events count: {len(ingestion_result.analyzer_events)}")

    if ingestion_result.blob_events:
        rrweb_types = defaultdict(int)
        for be in ingestion_result.blob_events:
            rrweb_types[be.rrweb_event.get("type")] += 1
        print(f"rrweb event type distribution: {dict(rrweb_types)}")
    if ingestion_result.analyzer_events:
        event_types = defaultdict(int)
        for ev in ingestion_result.analyzer_events:
            event_types[ev.get("event", "?")] += 1
        print(f"Analyzer event distribution: {dict(event_types)}")

    return ingestion_result


def checkpoint_extraction(ingestion_result: SessionIngestionResult) -> SessionStreams:
    print(f"\n--- CHECKPOINT 3: Extraction ---")

    t0 = time.monotonic()
    streams = extract_all_streams(
        blob_events=ingestion_result.blob_events,
        query_events=ingestion_result.analyzer_events,
    )
    t1 = time.monotonic()

    print(f"Extraction completed in {t1 - t0:.2f}s")
    print(f"DOM snapshots: {len(streams.dom_snapshots)}")
    print(f"Navigation events: {len(streams.navigation)}")
    print(f"Interaction events: {len(streams.interactions)}")
    print(f"Network requests: {len(streams.network)}")
    print(f"Console entries: {len(streams.console)}")
    print(f"Errors: {len(streams.errors)}")
    return streams


async def main() -> None:
    parser = argparse.ArgumentParser(description="Debug the ingestion + extraction pipeline for a single PostHog session.")
    parser.add_argument("session_id", help="The PostHog session ID to analyze")
    parser.add_argument("--api-key", help="PostHog API Key (defaults to POSTHOG_API_KEY env var)")
    parser.add_argument("--host", help="PostHog Host (defaults to POSTHOG_HOST env var)")
    parser.add_argument("--project-id", help="PostHog Project ID (defaults to POSTHOG_PROJECT_ID env var)")

    args = parser.parse_args()

    api_key = args.api_key or os.environ.get("POSTHOG_API_KEY")
    host = args.host or os.environ.get("POSTHOG_HOST")
    project_id = args.project_id or os.environ.get("POSTHOG_PROJECT_ID")

    if not api_key or not host or not project_id:
        print("Error: Missing required PostHog credentials.", file=sys.stderr)
        print("Set POSTHOG_API_KEY, POSTHOG_HOST, POSTHOG_PROJECT_ID", file=sys.stderr)
        sys.exit(1)

    print(f"Starting debug pipeline for session: {args.session_id}")

    client, recording = await checkpoint_connect(api_key, host, project_id, args.session_id)
    ingestion_result = await checkpoint_ingestion(client, recording)

    if not ingestion_result.blob_events and not ingestion_result.analyzer_events:
        print("\nNo events found for this session. Exiting.")
        sys.exit(0)

    streams = checkpoint_extraction(ingestion_result)

    print("\nPipeline debug complete.")


if __name__ == "__main__":
    asyncio.run(main())
