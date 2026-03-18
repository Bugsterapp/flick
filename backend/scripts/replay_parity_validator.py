"""Validate end-to-end replay parity against PostHog snapshot data.

This script reconstructs the full replay timeline from ingested blob snapshots,
prints parity diagnostics, and captures evenly spaced checkpoint frames.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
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
from src.posthog_pipeline.models.rrweb import ParsedBlobEvent
from src.posthog_pipeline.rendering.frame_capture import (
    _choose_active_window,  # noqa: SLF001 - intentional parity debug usage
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


def _event_type_name(event_type: int | None) -> str:
    if event_type == 0:
        return "dom_content_loaded"
    if event_type == 1:
        return "load"
    if event_type == 2:
        return "full_snapshot"
    if event_type == 3:
        return "incremental_snapshot"
    if event_type == 4:
        return "meta"
    if event_type == 5:
        return "custom"
    if event_type == 6:
        return "plugin"
    return "unknown"


def _incremental_source_name(source_type: int | None) -> str:
    mapping = {
        0: "mutation",
        1: "mouse_move",
        2: "mouse_interaction",
        3: "scroll",
        4: "viewport_resize",
        5: "input",
        6: "touch_move",
        7: "media_interaction",
        8: "style_sheet_rule",
        9: "canvas_mutation",
        10: "font",
        11: "log",
        12: "drag",
        13: "style_declaration",
        14: "selection",
        15: "adopted_style_sheet",
        16: "custom_element",
    }
    return mapping.get(source_type, "")


def _first_replayable_timestamp(prepared_by_window: dict[str, list[dict]]) -> int | None:
    candidates: list[int] = []
    for events in prepared_by_window.values():
        seen_meta = False
        for ev in events:
            ev_type = ev.get("type")
            if ev_type == 4:
                seen_meta = True
            elif ev_type == 2 and seen_meta:
                ts = ev.get("timestamp")
                if isinstance(ts, int):
                    candidates.append(ts)
                    break
    if not candidates:
        return None
    return min(candidates)


def _write_manifest(output_dir: Path, rows: list[dict]) -> None:
    json_path = output_dir / "manifest.json"
    csv_path = output_dir / "manifest.csv"

    json_path.write_text(json.dumps(rows, indent=2), encoding="utf-8")

    fieldnames = [
        "index",
        "target_ts",
        "offset_ms",
        "window_id",
        "candidate_windows",
        "status",
        "file",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})


def _build_event_window_rows(
    events: list[ParsedBlobEvent],
    *,
    first_ts: int,
    around_ts: int,
    window_ms: int,
) -> list[dict]:
    start_ts = around_ts - window_ms
    end_ts = around_ts + window_ms
    rows: list[dict] = []
    for idx, parsed in enumerate(sorted(events, key=lambda ev: ev.rrweb_event.get("timestamp", 0))):
        event = parsed.rrweb_event
        ts = event.get("timestamp")
        if not isinstance(ts, int):
            continue
        if ts < start_ts or ts > end_ts:
            continue
        event_type = event.get("type")
        data = event.get("data") if isinstance(event.get("data"), dict) else {}
        inc_source = data.get("source") if event_type == 3 else None
        href = _extract_meta_href(event)
        rows.append(
            {
                "index": idx,
                "target_ts": ts,
                "offset_ms": ts - first_ts,
                "delta_to_focus_ms": ts - around_ts,
                "window_id": parsed.window_id,
                "event_type": event_type if isinstance(event_type, int) else "",
                "event_name": _event_type_name(event_type if isinstance(event_type, int) else None),
                "incremental_source": inc_source if isinstance(inc_source, int) else "",
                "incremental_source_name": _incremental_source_name(
                    inc_source if isinstance(inc_source, int) else None,
                ),
                "href": href or "",
                "source_type": parsed.source_type or "",
                "blob_key": parsed.blob_key or "",
            }
        )
    rows.sort(key=lambda row: (row["target_ts"], row["index"]))
    return rows


def _write_event_window(output_dir: Path, rows: list[dict]) -> None:
    json_path = output_dir / "event_window.json"
    csv_path = output_dir / "event_window.csv"
    json_path.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    fieldnames = [
        "index",
        "target_ts",
        "offset_ms",
        "delta_to_focus_ms",
        "window_id",
        "event_type",
        "event_name",
        "incremental_source",
        "incremental_source_name",
        "href",
        "source_type",
        "blob_key",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})


def _extract_meta_href(event: dict) -> str | None:
    if event.get("type") != 4:
        return None
    data = event.get("data")
    if not isinstance(data, dict):
        return None
    href = data.get("href")
    return href if isinstance(href, str) and href else None


def _candidate_windows_for_timestamp(prepared_by_window: dict[str, list[dict]], target_ts: int) -> list[str]:
    candidates: list[str] = []
    for window_id, events in prepared_by_window.items():
        seen_meta = False
        seen_replayable_full = False
        for event in events:
            ts = event.get("timestamp")
            if not isinstance(ts, int) or ts > target_ts:
                break
            ev_type = event.get("type")
            if ev_type == 4:
                seen_meta = True
            elif ev_type == 2 and seen_meta:
                seen_replayable_full = True
        if seen_replayable_full:
            candidates.append(window_id)
    return sorted(candidates)


def _build_meta_href_timeline(prepared_by_window: dict[str, list[dict]], first_ts: int) -> list[dict]:
    rows: list[dict] = []
    for window_id, events in prepared_by_window.items():
        last_href: str | None = None
        for event in events:
            href = _extract_meta_href(event)
            if href is None or href == last_href:
                continue
            ts = event.get("timestamp")
            if not isinstance(ts, int):
                continue
            rows.append(
                {
                    "window_id": window_id,
                    "target_ts": ts,
                    "offset_ms": ts - first_ts,
                    "href": href,
                }
            )
            last_href = href
    rows.sort(key=lambda row: (row["target_ts"], row["window_id"]))
    return rows


def _build_window_summary_rows(prepared_by_window: dict[str, list[dict]], first_ts: int) -> list[dict]:
    rows: list[dict] = []
    for window_id, events in prepared_by_window.items():
        first_event_ts = next(
            (ts for event in events if isinstance((ts := event.get("timestamp")), int)),
            None,
        )
        last_event_ts = next(
            (ts for event in reversed(events) if isinstance((ts := event.get("timestamp")), int)),
            None,
        )
        hrefs = [href for event in events if (href := _extract_meta_href(event)) is not None]
        stats = _window_stats(events)
        rows.append(
            {
                "window_id": window_id,
                "events": stats["events"],
                "meta": stats["meta"],
                "full_snapshot": stats["full_snapshot"],
                "incremental": stats["incremental"],
                "first_ts": first_event_ts if first_event_ts is not None else "",
                "last_ts": last_event_ts if last_event_ts is not None else "",
                "first_offset_ms": (first_event_ts - first_ts) if first_event_ts is not None else "",
                "last_offset_ms": (last_event_ts - first_ts) if last_event_ts is not None else "",
                "first_href": hrefs[0] if hrefs else "",
                "last_href": hrefs[-1] if hrefs else "",
            }
        )
    rows.sort(key=lambda row: row["window_id"])
    return rows


def _write_window_summary(output_dir: Path, rows: list[dict]) -> None:
    json_path = output_dir / "windows_summary.json"
    csv_path = output_dir / "windows_summary.csv"
    json_path.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    fieldnames = [
        "window_id",
        "events",
        "meta",
        "full_snapshot",
        "incremental",
        "first_ts",
        "last_ts",
        "first_offset_ms",
        "last_offset_ms",
        "first_href",
        "last_href",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})


def _write_href_timeline(output_dir: Path, rows: list[dict]) -> None:
    json_path = output_dir / "meta_href_timeline.json"
    csv_path = output_dir / "meta_href_timeline.csv"
    json_path.write_text(json.dumps(rows, indent=2), encoding="utf-8")

    fieldnames = ["window_id", "target_ts", "offset_ms", "href"]
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})


async def main() -> int:
    parser = argparse.ArgumentParser(description="Validate replay parity for one PostHog session")
    parser.add_argument("session_id")
    parser.add_argument("--api-key")
    parser.add_argument("--host")
    parser.add_argument("--project-id")
    parser.add_argument("--frames", type=int, default=12)
    parser.add_argument("--output-dir", default="frames/parity_validation")
    target_group = parser.add_mutually_exclusive_group()
    target_group.add_argument("--target-ts", type=int)
    target_group.add_argument("--target-offset-ms", type=int)
    parser.add_argument("--dump-href-timeline", action="store_true")
    parser.add_argument("--dump-event-window", action="store_true")
    focus_group = parser.add_mutually_exclusive_group()
    focus_group.add_argument("--around-ts", type=int)
    focus_group.add_argument("--around-offset-ms", type=int)
    parser.add_argument("--window-ms", type=int, default=5000)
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

    first_replayable_ts = _first_replayable_timestamp(prepared.by_window)
    if first_replayable_ts is None:
        print("No replayable timestamp found (missing Meta+FullSnapshot chain).")
        return 1
    print(f"First replayable ts: {first_replayable_ts}")

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    if args.target_ts is not None:
        timestamps = [args.target_ts]
    elif args.target_offset_ms is not None:
        timestamps = [prepared.first_ts + args.target_offset_ms]
    else:
        timestamps = _build_timestamps(first_replayable_ts, prepared.last_ts, max(args.frames, 2))
    print(f"Target timestamps: {timestamps}")
    print(f"Detected windows: {', '.join(sorted(prepared.by_window.keys()))}")

    window_summary_rows = _build_window_summary_rows(prepared.by_window, prepared.first_ts)
    _write_window_summary(output_dir, window_summary_rows)
    print(f"Wrote windows summary: {output_dir / 'windows_summary.csv'}")

    if args.dump_href_timeline:
        href_rows = _build_meta_href_timeline(prepared.by_window, prepared.first_ts)
        _write_href_timeline(output_dir, href_rows)
        print(f"Wrote href timeline: {output_dir / 'meta_href_timeline.csv'}")

    if args.dump_event_window:
        if args.around_ts is not None:
            around_ts = args.around_ts
        elif args.around_offset_ms is not None:
            around_ts = prepared.first_ts + args.around_offset_ms
        else:
            around_ts = timestamps[0]
        event_window_rows = _build_event_window_rows(
            ingestion.blob_events,
            first_ts=prepared.first_ts,
            around_ts=around_ts,
            window_ms=max(args.window_ms, 0),
        )
        _write_event_window(output_dir, event_window_rows)
        print(
            f"Wrote event window: {output_dir / 'event_window.csv'} "
            f"(around_ts={around_ts}, events={len(event_window_rows)})"
        )

    try:
        from playwright.async_api import async_playwright
    except ImportError:
        print("Playwright is not installed.")
        return 2

    captured = 0
    manifest_rows: list[dict] = []
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        try:
            page = await browser.new_page(viewport={"width": 1280, "height": 720})
            for idx, ts in enumerate(timestamps):
                active_window = _choose_active_window(prepared.by_window, ts)
                candidate_windows = _candidate_windows_for_timestamp(prepared.by_window, ts)
                shot = await _render_at_timestamp(
                    page=page,
                    events_by_window=prepared.by_window,
                    target_ts=ts,
                    first_ts=prepared.first_ts,
                )
                row = {
                    "index": idx,
                    "target_ts": ts,
                    "offset_ms": ts - prepared.first_ts,
                    "window_id": active_window or "",
                    "candidate_windows": "|".join(candidate_windows),
                    "status": "skipped",
                    "file": "",
                }
                if shot is None:
                    manifest_rows.append(row)
                    continue
                rel = ts - prepared.first_ts
                file_name = f"checkpoint_{idx:02d}_{rel}ms.png"
                (output_dir / file_name).write_bytes(shot)
                row["status"] = "captured"
                row["file"] = file_name
                manifest_rows.append(row)
                captured += 1
        finally:
            await browser.close()

    _write_manifest(output_dir, manifest_rows)
    print(f"Captured {captured}/{len(timestamps)} checkpoint frames in {output_dir}")
    print(f"Wrote manifests: {output_dir / 'manifest.json'} and {output_dir / 'manifest.csv'}")
    if captured == 0:
        return 1
    if parity and not parity.is_replayable:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
