"""Validate end-to-end replay parity against PostHog snapshot data.

This script reconstructs the full replay timeline from ingested blob snapshots,
prints parity diagnostics, and captures evenly spaced checkpoint frames.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from collections import Counter
from pathlib import Path

script_dir = os.path.dirname(os.path.abspath(__file__))
backend_dir = os.path.dirname(script_dir)
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from src.posthog_pipeline.client.posthog_client import PipelinePostHogClient
from src.posthog_pipeline.ingestion.orchestrator import ingest_session_for_analysis
from src.posthog_pipeline.rendering.frame_capture import (
    _prepare_events_by_window,  # noqa: SLF001 - intentional parity debug usage
    _render_at_timestamp,  # noqa: SLF001 - intentional parity debug usage
)


def _build_timestamps(first_ts: int, last_ts: int, count: int) -> list[int]:
    if count <= 1 or first_ts >= last_ts:
        return [first_ts]
    span = last_ts - first_ts
    return [first_ts + int(span * i / (count - 1)) for i in range(count)]


def _window_stats(events: list[dict]) -> dict[str, int]:
    counts = Counter(ev.get("type") for ev in events)
    return {
        "events": len(events),
        "meta": counts.get(4, 0),
        "full_snapshot": counts.get(2, 0),
        "incremental": counts.get(3, 0),
    }


async def main() -> int:
    parser = argparse.ArgumentParser(description="Validate replay parity for one PostHog session")
    parser.add_argument("session_id")
    parser.add_argument("--api-key")
    parser.add_argument("--host")
    parser.add_argument("--project-id")
    parser.add_argument("--frames", type=int, default=12)
    parser.add_argument("--output-dir", default="frames/parity_validation")
    args = parser.parse_args()

    api_key = args.api_key or os.environ.get("POSTHOG_API_KEY")
    host = args.host or os.environ.get("POSTHOG_HOST")
    project_id = args.project_id or os.environ.get("POSTHOG_PROJECT_ID")
    if not api_key or not host or not project_id:
        print("Missing PostHog credentials (api key, host, project id).")
        return 2

    client = PipelinePostHogClient(api_key=api_key, host=host, project_id=project_id)
    recording = await client.get_recording(args.session_id)
    sources = await client.get_snapshot_sources(args.session_id)
    source_counts = Counter(src.source for src in sources.sources)
    print(f"Session: {recording.id}")
    print(f"Snapshot sources: {dict(source_counts)}")

    ingestion = await ingest_session_for_analysis(client=client, recording=recording)
    if not ingestion.blob_events:
        print("No blob events ingested; cannot validate replay parity.")
        return 1

    parity = ingestion.parity_diagnostics
    if parity:
        print(
            "Parity diagnostics: "
            f"windows={parity.total_windows}, events={parity.total_events}, "
            f"full={parity.total_full_snapshots}, meta={parity.total_meta}, "
            f"synthetic_meta={parity.synthetic_meta_added}, "
            f"dropped_duplicates={parity.duplicate_events_dropped}, "
            f"replayable={parity.is_replayable}"
        )
        if parity.windows_missing_full_snapshot:
            print(f"Windows missing full snapshot: {parity.windows_missing_full_snapshot}")
        if parity.windows_missing_meta:
            print(f"Windows missing meta: {parity.windows_missing_meta}")

    prepared = _prepare_events_by_window(ingestion.blob_events)
    if prepared is None:
        print("Prepared replay stream is empty.")
        return 1

    print(f"Global timeline: first_ts={prepared.first_ts}, last_ts={prepared.last_ts}")
    for window_id, events in prepared.by_window.items():
        stats = _window_stats(events)
        print(f"Window {window_id}: {stats}")

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamps = _build_timestamps(prepared.first_ts, prepared.last_ts, max(args.frames, 2))

    try:
        from playwright.async_api import async_playwright
    except ImportError:
        print("Playwright is not installed.")
        return 2

    captured = 0
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        try:
            page = await browser.new_page(viewport={"width": 1280, "height": 720})
            for idx, ts in enumerate(timestamps):
                shot = await _render_at_timestamp(
                    page=page,
                    events_by_window=prepared.by_window,
                    target_ts=ts,
                    first_ts=prepared.first_ts,
                )
                if shot is None:
                    continue
                rel = ts - prepared.first_ts
                (output_dir / f"checkpoint_{idx:02d}_{rel}ms.png").write_bytes(shot)
                captured += 1
        finally:
            await browser.close()

    print(f"Captured {captured}/{len(timestamps)} checkpoint frames in {output_dir}")
    if captured == 0:
        return 1
    if parity and not parity.is_replayable:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
