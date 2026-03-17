"""Debug the vision bug detection pipeline for a single PostHog session.

Runs all phases: ingestion -> extraction -> detection (old + new) -> frame capture -> vision verify.
Use --skip-vision to stop after detection (no Playwright / LLM calls).

Usage:
    python scripts/debug_vision_pipeline.py SESSION_ID
    python scripts/debug_vision_pipeline.py SESSION_ID --skip-vision
    python scripts/debug_vision_pipeline.py SESSION_ID --save-frames ./frames/
"""
import argparse
import asyncio
import logging
import os
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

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
from src.posthog_pipeline.detection.models import Finding

# Original detectors
from src.posthog_pipeline.detection.content_overflow import detect_content_overflow
from src.posthog_pipeline.detection.data_transformation import detect_data_transformation
from src.posthog_pipeline.detection.scroll_position import detect_scroll_issues
from src.posthog_pipeline.detection.redirect_routing import detect_redirect_issues
from src.posthog_pipeline.detection.payload_bloat import detect_payload_bloat
from src.posthog_pipeline.detection.waterfall_delay import detect_waterfall_delays
from src.posthog_pipeline.detection.asset_loading import detect_asset_issues

# New vision pipeline detectors
from src.posthog_pipeline.detection.error_dom_mutation import detect_error_dom_mutations
from src.posthog_pipeline.detection.skeleton_persistence import detect_skeleton_persistence
from src.posthog_pipeline.detection.dom_flicker import detect_dom_flicker
from src.posthog_pipeline.detection.silent_failure import detect_silent_failures
from src.posthog_pipeline.detection.inactivity_gap import detect_inactivity_gaps
from src.posthog_pipeline.detection.form_state_corruption import detect_form_state_corruption
from src.posthog_pipeline.detection.posthog_event_signals import extract_posthog_event_signals
from src.posthog_pipeline.detection.error_page_text import detect_error_page_text
from src.posthog_pipeline.detection.uncaught_exception import detect_uncaught_exceptions

_TIER_LABELS = {1: "Tier 1 (DOM-only)", 2: "Tier 2 (needs vision)", 3: "Tier 3 (low confidence)"}


_session_start_ts: int = 0


def _format_ts(epoch_ms: int) -> str:
    try:
        dt = datetime.fromtimestamp(epoch_ms / 1000, tz=timezone.utc)
        return dt.strftime("%Y-%m-%d %H:%M:%S UTC")
    except (OSError, ValueError, OverflowError):
        return str(epoch_ms)


def _format_session_offset(finding_ts: int) -> str:
    if not _session_start_ts:
        return ""
    delta_s = max(0, (finding_ts - _session_start_ts)) / 1000
    minutes = int(delta_s // 60)
    seconds = int(delta_s % 60)
    return f"{minutes}:{seconds:02d}"


def _format_ts_with_offset(epoch_ms: int) -> str:
    utc = _format_ts(epoch_ms)
    offset = _format_session_offset(epoch_ms)
    if offset:
        return f"{utc} (session {offset})"
    return utc


async def _diagnose_blob(
    client: PipelinePostHogClient, session_id: str, blob_key: str
) -> None:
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
    else:
        data = raw
        print(f"    snappy not installed, using raw bytes")

    lines = data.split(b"\n")
    non_empty = [ln for ln in lines if ln.strip()]
    print(f"    Total lines: {len(lines)}, non-empty: {len(non_empty)}")

    for i, line in enumerate(non_empty[:3]):
        print(f"    --- Line {i} ({len(line)} bytes) ---")
        print(f"    Preview: {line[:200]}")
        try:
            parsed = orjson.loads(line)
            print(f"    JSON type: {type(parsed).__name__}")
            if isinstance(parsed, list):
                print(f"    List length: {len(parsed)}")
            elif isinstance(parsed, dict):
                print(f"    Dict keys: {list(parsed.keys())[:10]}")
        except Exception as e:
            print(f"    JSON parse FAILED: {e}")


# ---------------------------------------------------------------------------
# Checkpoints
# ---------------------------------------------------------------------------

async def checkpoint_connect(
    api_key: str, host: str, project_id: str, session_id: str
) -> tuple[PipelinePostHogClient, SessionRecordingMetadata]:
    print(f"\n{'='*60}")
    print(f"CHECKPOINT 1: Connect")
    print(f"{'='*60}")
    client = PipelinePostHogClient(api_key=api_key, host=host, project_id=project_id)
    print(f"Client initialized for host {host}, project {project_id}")

    print(f"Fetching metadata for session {session_id}...")
    t0 = time.monotonic()
    recording = await client.get_recording(session_id)
    elapsed = time.monotonic() - t0

    print(f"Fetched recording in {elapsed:.2f}s")
    print(f"  Recording ID:  {recording.id}")
    print(f"  Duration:      {recording.recording_duration}s")
    print(f"  Start URL:     {recording.start_url}")
    print(f"  Click count:   {recording.click_count}")
    return client, recording


async def checkpoint_ingestion(
    client: PipelinePostHogClient, recording: SessionRecordingMetadata
) -> SessionIngestionResult:
    print(f"\n{'='*60}")
    print(f"CHECKPOINT 2: Ingestion")
    print(f"{'='*60}")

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
    elapsed = time.monotonic() - t0

    print(f"Ingestion completed in {elapsed:.2f}s")
    print(f"  Blob events count:     {ingestion_result.blob_events_count}")
    print(f"  Analyzer events count: {len(ingestion_result.analyzer_events)}")

    if ingestion_result.blob_events_count == 0 and sources:
        print(f"[!] WARNING: {len(sources)} snapshot sources existed but 0 blob events parsed.")
        await _diagnose_blob(client, recording.id, sources[0].blob_key)
    elif ingestion_result.blob_events_count == 0 and not sources:
        print(f"[!] WARNING: This session has NO snapshot sources (no rrweb data).")

    if ingestion_result.blob_events:
        rrweb_types: dict[Any, int] = defaultdict(int)
        for be in ingestion_result.blob_events:
            rrweb_types[be.rrweb_event.get("type")] += 1
        print(f"  rrweb event types: {dict(rrweb_types)}")
    if ingestion_result.analyzer_events:
        event_types: dict[str, int] = defaultdict(int)
        for ev in ingestion_result.analyzer_events:
            event_types[ev.get("event", "?")] += 1
        print(f"  Analyzer event types: {dict(event_types)}")

    return ingestion_result


def checkpoint_extraction(ingestion_result: SessionIngestionResult) -> SessionStreams:
    print(f"\n{'='*60}")
    print(f"CHECKPOINT 3: Extraction")
    print(f"{'='*60}")

    t0 = time.monotonic()
    streams = extract_all_streams(
        blob_events=ingestion_result.blob_events,
        query_events=ingestion_result.analyzer_events,
    )
    elapsed = time.monotonic() - t0

    print(f"Extraction completed in {elapsed:.2f}s")
    print(f"  DOM snapshots:      {len(streams.dom_snapshots)}")
    print(f"  Navigation events:  {len(streams.navigation)}")
    print(f"  Interaction events: {len(streams.interactions)}")
    print(f"  Network requests:   {len(streams.network)}")
    print(f"  Console entries:    {len(streams.console)}")
    print(f"  Errors:             {len(streams.errors)}")

    nr = streams.node_registry
    print(f"  Node registry:      {len(nr.nodes) if nr else 0} nodes tracked")
    if nr:
        interactive = sum(1 for n in nr.nodes.values() if n.is_interactive)
        print(f"    Interactive elements: {interactive}")
        tags: dict[str, int] = defaultdict(int)
        for n in nr.nodes.values():
            tags[n.tag] += 1
        top_tags = sorted(tags.items(), key=lambda x: -x[1])[:8]
        print(f"    Top tags: {dict(top_tags)}")

    print(f"  Mutation log:       {len(streams.mutation_log)} records")
    if streams.mutation_log:
        total_adds = sum(len(r.added_nodes) for r in streams.mutation_log)
        total_removes = sum(len(r.removed_node_ids) for r in streams.mutation_log)
        total_texts = sum(len(r.text_changes) for r in streams.mutation_log)
        total_attrs = sum(len(r.attribute_changes) for r in streams.mutation_log)
        print(f"    Total adds: {total_adds}, removes: {total_removes}, "
              f"text changes: {total_texts}, attr changes: {total_attrs}")

    return streams


def checkpoint_detector(
    detector_name: str,
    detector_fn: Callable[..., list[Finding]],
    *args: Any,
) -> list[Finding]:
    print(f"\n  -> Running detector: {detector_name}")

    t0 = time.monotonic()
    try:
        findings = detector_fn(*args)
    except Exception as e:
        print(f"  [!] Detector failed: {e}")
        findings = []
    elapsed = time.monotonic() - t0

    print(f"  -> Found {len(findings)} issues in {elapsed:.3f}s")
    for f in findings:
        ts_str = _format_ts_with_offset(f.timestamp)
        tier = f"T{f.confidence_tier}" if f.confidence_tier else "T-"
        print(f"     - [{f.severity.upper()}] [{tier}] {f.signal} @ {ts_str}")
        print(f"       {f.description[:120]}")

    return findings


def checkpoint_detection(
    streams: SessionStreams,
    query_events: list[dict[str, Any]],
) -> list[Finding]:
    print(f"\n{'='*60}")
    print(f"CHECKPOINT 4: Detection (all detectors)")
    print(f"{'='*60}")

    all_findings: list[Finding] = []

    print(f"\n  --- Original detectors ---")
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

    print(f"\n  --- New vision pipeline detectors ---")
    all_findings.extend(checkpoint_detector(
        "error_dom_mutation", detect_error_dom_mutations,
        streams.mutation_log, streams.node_registry,
    ))
    all_findings.extend(checkpoint_detector(
        "skeleton_persistence", detect_skeleton_persistence,
        streams.mutation_log, streams.node_registry,
    ))
    all_findings.extend(checkpoint_detector(
        "dom_flicker", detect_dom_flicker, streams.mutation_log,
    ))
    all_findings.extend(checkpoint_detector(
        "silent_failure", detect_silent_failures,
        streams.network, streams.mutation_log, streams.node_registry,
    ))
    all_findings.extend(checkpoint_detector(
        "inactivity_gap", detect_inactivity_gaps, streams.interactions,
    ))
    all_findings.extend(checkpoint_detector(
        "form_state_corruption", detect_form_state_corruption,
        streams.interactions, streams.navigation,
    ))
    all_findings.extend(checkpoint_detector(
        "error_page_text", detect_error_page_text,
        streams.dom_snapshots, streams.navigation,
    ))
    all_findings.extend(checkpoint_detector(
        "uncaught_exception", detect_uncaught_exceptions,
        streams.errors,
    ))

    print(f"\n  --- PostHog event signals ---")
    all_findings.extend(checkpoint_detector(
        "posthog_event_signals", extract_posthog_event_signals, query_events,
    ))

    return all_findings


def checkpoint_summary(raw_findings: list[Finding]) -> tuple[list[Finding], list[Finding], list[Finding]]:
    print(f"\n{'='*60}")
    print(f"CHECKPOINT 5: Summary & Tier Split")
    print(f"{'='*60}")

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

    print(f"Total raw findings: {len(raw_findings)}")
    print(f"After dedup:        {len(deduped)}")

    tier1 = [f for f in deduped if (f.confidence_tier or 1) <= 1]
    tier23 = [f for f in deduped if f.confidence_tier is not None and f.confidence_tier >= 2]

    print(f"\nTier 1 (report directly): {len(tier1)}")
    for f in tier1:
        count = getattr(f, "_occurrence_count", 1)
        count_str = f" ({count}x)" if count > 1 else ""
        print(f"  - {f.detector} | {f.signal} | {f.severity.upper()}{count_str}")
        print(f"    {f.description[:120]}")
        print(f"    Time: {_format_ts_with_offset(f.timestamp)}")

    print(f"\nTier 2/3 (needs vision verification): {len(tier23)}")
    for f in tier23:
        count = getattr(f, "_occurrence_count", 1)
        count_str = f" ({count}x)" if count > 1 else ""
        tier_label = _TIER_LABELS.get(f.confidence_tier or 0, "?")
        print(f"  - {f.detector} | {f.signal} | {f.severity.upper()}{count_str} | {tier_label}")
        print(f"    {f.description[:120]}")
        print(f"    Time: {_format_ts_with_offset(f.timestamp)}")

    return deduped, tier1, tier23


def checkpoint_event_diagnostics(blob_events: list) -> None:
    print(f"\n{'='*60}")
    print(f"CHECKPOINT 5b: rrweb Event Diagnostics")
    print(f"{'='*60}")

    from src.posthog_pipeline.rendering.frame_capture import _prepare_events

    events = _prepare_events(blob_events)
    print(f"Total prepared events: {len(events)}")

    type_names = {0: "DomContentLoaded", 1: "Load", 2: "FullSnapshot", 3: "IncrementalSnapshot",
                  4: "Meta", 5: "Custom", 6: "Plugin"}
    type_counts: dict[str, int] = defaultdict(int)
    for ev in events:
        t = ev.get("type")
        label = type_names.get(t, f"unknown({t})")
        type_counts[label] += 1
    print(f"Event type distribution: {dict(type_counts)}")

    full_snapshot_count = 0
    for ev in events:
        if ev.get("type") != 2:
            continue
        full_snapshot_count += 1
        data = ev.get("data", {})
        print(f"\n  FullSnapshot #{full_snapshot_count} at ts={ev.get('timestamp')}:")

        if isinstance(data, str):
            print(f"    data is a compressed string ({len(data)} chars) — needs decompression!")
            print(f"    First 80 chars: {data[:80]}")
            continue

        print(f"    data keys: {list(data.keys())}")
        node = data.get("node")

        if node is None:
            print(f"    data.node is None!")
            continue

        if not isinstance(node, dict):
            print(f"    data.node is {type(node).__name__}, not dict!")
            continue

        print(f"    node keys: {list(node.keys())}")
        print(f"    node.type: {node.get('type')}")
        print(f"    node.tagName: {node.get('tagName')}")
        print(f"    node.id: {node.get('id')}")
        children = node.get("childNodes", [])
        print(f"    node.childNodes count: {len(children) if isinstance(children, list) else 'NOT A LIST'}")

        if isinstance(children, list):
            for i, child in enumerate(children[:5]):
                if child is None:
                    print(f"      child[{i}]: None")
                elif isinstance(child, dict):
                    print(f"      child[{i}]: type={child.get('type')}, "
                          f"tagName={child.get('tagName')}, "
                          f"id={child.get('id')}, "
                          f"childNodes={len(child.get('childNodes', [])) if isinstance(child.get('childNodes'), list) else 'N/A'}")
                else:
                    print(f"      child[{i}]: {type(child).__name__}")

        if full_snapshot_count >= 3:
            print(f"  ... (showing first 3 FullSnapshots only)")
            break

    if full_snapshot_count == 0:
        print(f"\n  NO FullSnapshot (type 2) events found!")
        print(f"  The rrweb Replayer REQUIRES at least one FullSnapshot to work.")
        print(f"  First 5 event types: {[ev.get('type') for ev in events[:5]]}")
        if events:
            print(f"  First event keys: {list(events[0].keys())}")
            print(f"  First event data keys: {list(events[0].get('data', {}).keys()) if isinstance(events[0].get('data'), dict) else 'N/A'}")


async def checkpoint_frame_capture(
    blob_events: list,
    tier23_findings: list[Finding],
    all_findings: list[Finding],
    save_dir: str | None,
    *,
    capture_radius_ms: int = 3000,
    capture_step_ms: int = 1000,
    finding_index: int | None = None,
) -> list:
    print(f"\n{'='*60}")
    print(f"CHECKPOINT 6: Targeted Frame Capture")
    print(f"{'='*60}")

    if not tier23_findings:
        print("No Tier 2/3 findings to capture frames for. Skipping.")
        return []

    from src.posthog_pipeline.rendering.frame_capture import (
        capture_frames,
        _build_capture_plan,
        _prepare_events,
    )

    if finding_index is not None:
        if finding_index >= len(all_findings):
            print(f"[!] --finding-index {finding_index} out of range (max {len(all_findings) - 1})")
            return []
        target_findings = [all_findings[finding_index]]
        target_findings[0].confidence_tier = max(target_findings[0].confidence_tier or 0, 2)
        print(f"Filtering to finding index {finding_index} only")
    else:
        target_findings = all_findings

    raw_events = _prepare_events(blob_events)
    if raw_events:
        first_ts = raw_events[0].get("timestamp", 0)
        last_ts = raw_events[-1].get("timestamp", first_ts)
        print(f"\nCapture plan per finding (radius={capture_radius_ms}ms, step={capture_step_ms}ms):")
        for i, f in enumerate(target_findings):
            if f.confidence_tier is None or f.confidence_tier < 2:
                continue
            plan = _build_capture_plan(
                f, first_ts, last_ts,
                radius_ms=capture_radius_ms, step_ms=capture_step_ms,
            )
            ts_str = _format_session_offset(f.timestamp)
            labels = [label for label, _ in plan]
            print(f"  Finding {i} ({f.signal} @ {ts_str}): {len(plan)} frames")
            print(f"    Labels: {', '.join(labels)}")

    print(f"\nCapturing frames for {len(tier23_findings)} signals...")

    t0 = time.monotonic()
    frames = await capture_frames(
        blob_events, target_findings,
        capture_radius_ms=capture_radius_ms,
        capture_step_ms=capture_step_ms,
    )
    elapsed = time.monotonic() - t0

    print(f"Frame capture completed in {elapsed:.2f}s")
    print(f"Total frames captured: {len(frames)}")

    by_signal: dict[int, list[str]] = defaultdict(list)
    for frame in frames:
        by_signal[frame.signal_index].append(frame.offset_label)
    for idx, labels in sorted(by_signal.items()):
        if idx < len(target_findings):
            f = target_findings[idx]
            print(f"  Signal {idx} ({f.signal}): {len(labels)} frames [{', '.join(labels)}]")

    if save_dir and frames:
        out = Path(save_dir)
        out.mkdir(parents=True, exist_ok=True)
        for frame in frames:
            fname = f"signal{frame.signal_index}_{frame.offset_label}_{frame.timestamp}.png"
            (out / fname).write_bytes(frame.screenshot_bytes)
        print(f"Frames saved to {out.resolve()}/")

    return frames


async def checkpoint_vision_verify(
    all_findings: list[Finding],
    frames: list,
) -> None:
    print(f"\n{'='*60}")
    print(f"CHECKPOINT 7: Vision LLM Verification")
    print(f"{'='*60}")

    if not frames:
        print("No frames to verify. Skipping.")
        return

    from src.posthog_pipeline.verification.vision_verifier import verify_findings

    # Attempt to create a real LLM client; fall back gracefully
    llm_client = None
    try:
        from app.services.llm_client import create_llm_client
        llm_client = create_llm_client()
        print(f"LLM client created successfully")
    except Exception as e:
        print(f"[!] Could not create LLM client: {e}")
        print(f"    Set ANTHROPIC_API_KEY or GEMINI_API_KEY + LLM_PROVIDER to enable vision verification.")
        print(f"    Skipping verification step.")
        return

    print(f"Verifying {len(frames)} frames against {len(all_findings)} findings...")
    t0 = time.monotonic()
    results = await verify_findings(all_findings, frames, llm_client)
    elapsed = time.monotonic() - t0

    print(f"Verification completed in {elapsed:.2f}s")
    print(f"Results: {len(results)}")

    confirmed = sum(1 for r in results if r.verdict == "confirmed")
    false_pos = sum(1 for r in results if r.verdict == "false_positive")
    unclear = sum(1 for r in results if r.verdict == "unclear")
    print(f"  Confirmed:      {confirmed}")
    print(f"  False positive:  {false_pos}")
    print(f"  Unclear:         {unclear}")

    for r in results:
        if r.signal_index < len(all_findings):
            f = all_findings[r.signal_index]
            icon = {"confirmed": "[+]", "false_positive": "[-]", "unclear": "[?]"}.get(r.verdict, "[?]")
            print(f"\n  {icon} Signal {r.signal_index}: {f.signal} -> {r.verdict.upper()}")
            print(f"      {r.explanation}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

async def main() -> None:
    parser = argparse.ArgumentParser(
        description="Debug the vision bug detection pipeline for a single PostHog session."
    )
    parser.add_argument("session_id", help="The PostHog session ID to analyze")
    parser.add_argument("--api-key", help="PostHog API Key (defaults to POSTHOG_API_KEY env var)")
    parser.add_argument("--host", help="PostHog Host (defaults to POSTHOG_HOST env var)")
    parser.add_argument("--project-id", help="PostHog Project ID (defaults to POSTHOG_PROJECT_ID env var)")
    parser.add_argument(
        "--skip-vision", action="store_true",
        help="Stop after detection (skip frame capture and vision LLM verification)",
    )
    parser.add_argument(
        "--save-frames", metavar="DIR",
        help="Save captured screenshots to this directory",
    )
    parser.add_argument(
        "--capture-radius", type=int, default=3000,
        help="Capture radius in ms around each finding (default: 3000)",
    )
    parser.add_argument(
        "--capture-step", type=int, default=1000,
        help="Step between frames in ms (default: 1000)",
    )
    parser.add_argument(
        "--finding-index", type=int, default=None,
        help="Only capture frames for this specific finding index",
    )

    args = parser.parse_args()

    api_key = args.api_key or os.environ.get("POSTHOG_API_KEY")
    host = args.host or os.environ.get("POSTHOG_HOST")
    project_id = args.project_id or os.environ.get("POSTHOG_PROJECT_ID")

    if not api_key or not host or not project_id:
        print("Error: Missing required PostHog credentials.", file=sys.stderr)
        print("Provide via CLI arguments or environment variables:", file=sys.stderr)
        print("  POSTHOG_API_KEY, POSTHOG_HOST, POSTHOG_PROJECT_ID", file=sys.stderr)
        sys.exit(1)

    print(f"Starting VISION pipeline debug for session: {args.session_id}")
    print(f"  skip-vision:    {args.skip_vision}")
    print(f"  capture-radius: {args.capture_radius}ms")
    print(f"  capture-step:   {args.capture_step}ms")
    if args.finding_index is not None:
        print(f"  finding-index:  {args.finding_index}")
    if args.save_frames:
        print(f"  save-frames:    {args.save_frames}")

    # Stage 1: Connect
    client, recording = await checkpoint_connect(api_key, host, project_id, args.session_id)

    # Stage 2: Ingest
    ingestion_result = await checkpoint_ingestion(client, recording)

    if not ingestion_result.blob_events and not ingestion_result.analyzer_events:
        print("\nNo events found for this session. Exiting.")
        sys.exit(0)

    # Derive session start timestamp from first blob event
    global _session_start_ts
    if ingestion_result.blob_events:
        first_ts = ingestion_result.blob_events[0].rrweb_event.get("timestamp", 0)
        if isinstance(first_ts, int) and first_ts > 0:
            _session_start_ts = first_ts
            print(f"\nSession start timestamp: {_format_ts(first_ts)}")

    # Stage 3: Extract
    streams = checkpoint_extraction(ingestion_result)

    # Stage 4: Detect (all detectors: original + new + PostHog signals)
    all_findings = checkpoint_detection(streams, ingestion_result.analyzer_events)

    # Stage 5: Summary & tier split
    deduped, tier1, tier23 = checkpoint_summary(all_findings)

    # Stage 5b: Diagnose raw rrweb event structure
    checkpoint_event_diagnostics(ingestion_result.blob_events)

    if args.skip_vision:
        print(f"\n--skip-vision flag set. Stopping after detection.")
        print(f"\nVision pipeline debug complete.")
        return

    # Stage 6: Frame capture (Tier 2/3 only)
    frames = await checkpoint_frame_capture(
        ingestion_result.blob_events, tier23, deduped, args.save_frames,
        capture_radius_ms=args.capture_radius,
        capture_step_ms=args.capture_step,
        finding_index=args.finding_index,
    )

    # Stage 7: Vision LLM verification
    await checkpoint_vision_verify(deduped, frames)

    print(f"\nVision pipeline debug complete.")


if __name__ == "__main__":
    asyncio.run(main())
