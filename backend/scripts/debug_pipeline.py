import argparse
import asyncio
import logging
import os
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Callable

# Ensure src package is importable if run directly from scripts folder
script_dir = os.path.dirname(os.path.abspath(__file__))
backend_dir = os.path.dirname(script_dir)
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s [%(name)s] %(message)s",
)

# Only import from src, not app, so we don't depend on DB/config
from src.posthog_pipeline.client.posthog_client import PipelinePostHogClient
from src.posthog_pipeline.client.types import SessionRecordingMetadata
from src.posthog_pipeline.ingestion.orchestrator import (
    ingest_session_for_analysis,
    SessionIngestionResult,
)
from src.posthog_pipeline.extraction.pipeline import extract_all_streams
from src.posthog_pipeline.extraction.models import SessionStreams
from src.posthog_pipeline.detection.models import Finding

# Import all detectors
from src.posthog_pipeline.detection.content_overflow import detect_content_overflow
from src.posthog_pipeline.detection.data_transformation import detect_data_transformation
from src.posthog_pipeline.detection.scroll_position import detect_scroll_issues
from src.posthog_pipeline.detection.redirect_routing import detect_redirect_issues
from src.posthog_pipeline.detection.payload_bloat import detect_payload_bloat
from src.posthog_pipeline.detection.waterfall_delay import detect_waterfall_delays
from src.posthog_pipeline.detection.asset_loading import detect_asset_issues


async def _diagnose_blob(
    client: PipelinePostHogClient, session_id: str, blob_key: str
) -> None:
    """Fetch a single raw blob and show exactly what the parser sees."""
    import orjson
    try:
        import snappy
    except ImportError:
        snappy = None  # type: ignore[assignment]

    raw = await client.fetch_blob(session_id=session_id, blob_key=blob_key, decompress=False)
    print(f"    Raw blob size: {len(raw)} bytes")
    print(f"    First 4 bytes (hex): {raw[:4].hex()}")
    print(f"    Starts with JSON char: {raw[0:1] in (b'[', b'{')}")

    if raw[0:1] in (b"[", b"{"):
        data = raw
        print(f"    Format: raw JSON (not compressed)")
    elif snappy:
        try:
            data = snappy.decompress(raw)
            print(f"    Format: snappy-compressed -> {len(data)} bytes decompressed")
        except Exception as e:
            print(f"    [!] Snappy decompression FAILED: {e}")
            data = raw
            print(f"    Falling back to raw bytes")
    else:
        data = raw
        print(f"    snappy not installed, using raw bytes")

    lines = data.split(b"\n")
    non_empty = [l for l in lines if l.strip()]
    print(f"    Total lines: {len(lines)}, non-empty: {len(non_empty)}")

    for i, line in enumerate(non_empty[:3]):
        print(f"    --- Line {i} ({len(line)} bytes) ---")
        print(f"    Preview: {line[:200]}")
        try:
            parsed = orjson.loads(line)
            print(f"    JSON type: {type(parsed).__name__}")
            if isinstance(parsed, list):
                print(f"    List length: {len(parsed)}")
                if len(parsed) >= 1:
                    print(f"    [0] type: {type(parsed[0]).__name__}, value: {str(parsed[0])[:80]}")
                if len(parsed) >= 2:
                    print(f"    [1] type: {type(parsed[1]).__name__}")
                    if isinstance(parsed[1], dict):
                        print(f"    [1] keys: {list(parsed[1].keys())[:10]}")
            elif isinstance(parsed, dict):
                print(f"    Dict keys: {list(parsed.keys())[:10]}")
        except Exception as e:
            print(f"    JSON parse FAILED: {e}")


def _format_ts(epoch_ms: int) -> str:
    """Convert rrweb epoch-ms timestamp to a human-readable UTC string."""
    try:
        dt = datetime.fromtimestamp(epoch_ms / 1000, tz=timezone.utc)
        return dt.strftime("%Y-%m-%d %H:%M:%S UTC")
    except (OSError, ValueError, OverflowError):
        return str(epoch_ms)


async def checkpoint_connect(
    api_key: str, host: str, project_id: str, session_id: str
) -> tuple[PipelinePostHogClient, SessionRecordingMetadata]:
    """Checkpoint 1: Client initialization and metadata fetch."""
    print(f"\n--- CHECKPOINT 1: Connect ---")
    client = PipelinePostHogClient(api_key=api_key, host=host, project_id=project_id)
    print(f"Client initialized for host {host}, project {project_id}")
    
    print(f"Fetching metadata for session {session_id}...")
    t0 = time.monotonic()
    recording = await client.get_recording(session_id)
    t1 = time.monotonic()
    
    print(f"Fetched recording in {t1 - t0:.2f}s")
    print(f"Recording ID: {recording.id}")
    print(f"Duration: {recording.recording_duration}s")
    print(f"Start URL: {recording.start_url}")
    print(f"Click count: {recording.click_count}")
    
    # Put a breakpoint here to inspect `client` and `recording`
    return client, recording


async def checkpoint_ingestion(
    client: PipelinePostHogClient, recording: SessionRecordingMetadata
) -> SessionIngestionResult:
    """Checkpoint 2: Download and parse rrweb blobs + query PostHog events."""
    print(f"\n--- CHECKPOINT 2: Ingestion ---")

    # Pre-flight: check what snapshot sources exist for this session
    print(f"Fetching snapshot sources...")
    try:
        sources_resp = await client.get_snapshot_sources(recording.id)
        sources = sources_resp.sources
        print(f"Snapshot sources found: {len(sources)}")
        for src in sources:
            print(f"  - blob_key={src.blob_key}  source={src.source}  "
                  f"start={src.start_timestamp}  end={src.end_timestamp}")
    except Exception as e:
        print(f"[!] Failed to fetch snapshot sources: {type(e).__name__}: {e}")
        sources = []

    print(f"Ingesting blobs and querying events...")
    t0 = time.monotonic()
    ingestion_result = await ingest_session_for_analysis(client=client, recording=recording)
    t1 = time.monotonic()

    print(f"Ingestion completed in {t1 - t0:.2f}s")
    print(f"Blob events count: {ingestion_result.blob_events_count}")
    print(f"Analyzer events count: {len(ingestion_result.analyzer_events)}")

    if ingestion_result.blob_events_count == 0 and sources:
        print(f"[!] WARNING: {len(sources)} snapshot sources existed but 0 blob events parsed.")
        print(f"    Fetching first blob raw to diagnose...")
        await _diagnose_blob(client, recording.id, sources[0].blob_key)
    elif ingestion_result.blob_events_count == 0 and not sources:
        print(f"[!] WARNING: This session has NO snapshot sources (no rrweb data).")
        print(f"    The heuristic detectors need rrweb blobs to work.")
        print(f"    Only HogQL query events are available ({len(ingestion_result.analyzer_events)} events).")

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

    # Put a breakpoint here to inspect `ingestion_result`
    return ingestion_result


def checkpoint_extraction(ingestion_result: SessionIngestionResult) -> SessionStreams:
    """Checkpoint 3: Transform raw events into typed streams."""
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
    
    # Put a breakpoint here to inspect `streams`
    return streams


def checkpoint_detector(
    detector_name: str, 
    detector_fn: Callable[..., list[Finding]], 
    *args: Any
) -> list[Finding]:
    """Checkpoint 4: Run an individual detector."""
    print(f"\n  -> Running detector: {detector_name}")
    
    t0 = time.monotonic()
    try:
        findings = detector_fn(*args)
    except Exception as e:
        print(f"  [!] Detector failed: {e}")
        findings = []
    t1 = time.monotonic()
    
    print(f"  -> Found {len(findings)} issues in {t1 - t0:.3f}s")
    for f in findings:
        ts_str = _format_ts(f.timestamp)
        print(f"     - [{f.severity.upper()}] {f.signal} @ {ts_str}: {f.description[:100]}")
        
    # Put a breakpoint here to inspect the `findings` of this specific detector
    return findings


def checkpoint_summary(raw_findings: list[Finding]) -> list[Finding]:
    """Checkpoint 5: Deduplicate and summarize all findings."""
    print(f"\n--- CHECKPOINT 5: Summary ---")
    
    print(f"Total raw findings: {len(raw_findings)}")
    
    # Dedup logic from replay_processor.py
    groups: dict[tuple[str, str, str | None], list[Finding]] = defaultdict(list)
    for f in raw_findings:
        key = (f.detector, f.signal, f.evidence.url)
        groups[key].append(f)

    deduped: list[Finding] = []
    for group in groups.values():
        first = group[0]
        first._occurrence_count = len(group)  # type: ignore[attr-defined]
        deduped.append(first)

    deduped.sort(key=lambda f: f.timestamp)
    
    print(f"Total deduplicated findings: {len(deduped)}")
    print("\nFinal Issues:")
    for f in deduped:
        count = getattr(f, '_occurrence_count', 1)
        count_str = f" ({count}x)" if count > 1 else ""
        ts_str = _format_ts(f.timestamp)
        print(f"- {f.detector} | {f.signal} | {f.severity.upper()}{count_str}")
        print(f"  {f.description}")
        print(f"  Time: {ts_str}")
        if f.evidence.url:
            print(f"  URL: {f.evidence.url}")
        print()
        
    # Put a breakpoint here to inspect the `deduped` findings
    return deduped


async def main() -> None:
    parser = argparse.ArgumentParser(description="Debug the heuristic detection pipeline for a single PostHog session.")
    parser.add_argument("session_id", help="The PostHog session ID to analyze")
    parser.add_argument("--api-key", help="PostHog API Key (defaults to POSTHOG_API_KEY env var)")
    parser.add_argument("--host", help="PostHog Host (defaults to POSTHOG_HOST env var, e.g., https://us.posthog.com)")
    parser.add_argument("--project-id", help="PostHog Project ID (defaults to POSTHOG_PROJECT_ID env var)")
    
    args = parser.parse_args()
    
    api_key = args.api_key or os.environ.get("POSTHOG_API_KEY")
    host = args.host or os.environ.get("POSTHOG_HOST")
    project_id = args.project_id or os.environ.get("POSTHOG_PROJECT_ID")
    
    if not api_key or not host or not project_id:
        print("Error: Missing required PostHog credentials.", file=sys.stderr)
        print("Please provide them via CLI arguments or environment variables:", file=sys.stderr)
        print("  POSTHOG_API_KEY", file=sys.stderr)
        print("  POSTHOG_HOST", file=sys.stderr)
        print("  POSTHOG_PROJECT_ID", file=sys.stderr)
        sys.exit(1)
        
    print(f"Starting debug pipeline for session: {args.session_id}")
    
    # Stage 1: Connect and fetch metadata
    client, recording = await checkpoint_connect(api_key, host, project_id, args.session_id)
    
    # Stage 2: Ingest blobs and events
    ingestion_result = await checkpoint_ingestion(client, recording)
    
    if not ingestion_result.blob_events and not ingestion_result.analyzer_events:
        print("\nNo events found for this session. Exiting.")
        sys.exit(0)
        
    # Stage 3: Extract streams
    streams = checkpoint_extraction(ingestion_result)
    
    # Stage 4: Run detectors individually
    print(f"\n--- CHECKPOINT 4: Detection ---")
    all_findings: list[Finding] = []
    
    all_findings.extend(checkpoint_detector(
        "content_overflow", detect_content_overflow, streams.dom_snapshots
    ))
    all_findings.extend(checkpoint_detector(
        "data_transformation", detect_data_transformation, streams.dom_snapshots
    ))
    all_findings.extend(checkpoint_detector(
        "scroll_position", detect_scroll_issues, streams.interactions, streams.navigation
    ))
    all_findings.extend(checkpoint_detector(
        "redirect_routing", detect_redirect_issues, streams.navigation
    ))
    all_findings.extend(checkpoint_detector(
        "payload_bloat", detect_payload_bloat, streams.network, streams.navigation
    ))
    all_findings.extend(checkpoint_detector(
        "waterfall_delay", detect_waterfall_delays, streams.network
    ))
    all_findings.extend(checkpoint_detector(
        "asset_loading", detect_asset_issues, streams.network, streams.console
    ))
    
    # Stage 5: Summary and deduplication
    final_findings = checkpoint_summary(all_findings)
    
    print("\nPipeline debug complete.")


if __name__ == "__main__":
    asyncio.run(main())