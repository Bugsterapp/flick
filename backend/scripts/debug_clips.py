"""Debug script for the session clip extraction pipeline.

Usage:
    python scripts/debug_clips.py <session_id> --timestamps 1234567890 1234568000 1234569000

    # Timestamps are absolute epoch-ms (same as rrweb event timestamps).
    # If you have replay_timestamp_ms (relative to session start), add session_start_ms first.

    # Auto-discover timestamps from session events (rage clicks, errors)
    python scripts/debug_clips.py <session_id> --auto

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
from pathlib import Path

script_dir = os.path.dirname(os.path.abspath(__file__))
backend_dir = os.path.dirname(script_dir)
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

logging.basicConfig(level=logging.INFO, format="%(levelname)s [%(name)s] %(message)s")
logger = logging.getLogger("debug_clips")

from src.posthog_pipeline.client.posthog_client import PipelinePostHogClient
from src.posthog_pipeline.ingestion.orchestrator import ingest_session_for_analysis


def _build_client(args) -> PipelinePostHogClient:
    api_key = args.api_key or os.environ.get("POSTHOG_API_KEY")
    host = args.host or os.environ.get("POSTHOG_HOST")
    project_id = args.project_id or os.environ.get("POSTHOG_PROJECT_ID")
    if not api_key or not host or not project_id:
        print("Error: Missing PostHog credentials.", file=sys.stderr)
        print("Set POSTHOG_API_KEY, POSTHOG_HOST, POSTHOG_PROJECT_ID", file=sys.stderr)
        sys.exit(1)
    return PipelinePostHogClient(
        api_key=api_key, host=host, project_id=project_id, timeout_seconds=60.0,
    )


async def _auto_discover_timestamps(
    client: PipelinePostHogClient, session_id: str, recording,
) -> list[int]:
    """Find interesting timestamps from session events (rage clicks, errors, dead clicks)."""
    from datetime import datetime

    events = await client.query_session_events(
        session_id=session_id,
        event_names=["$rageclick", "$exception", "$dead_click"],
        session_start=recording.start_time,
        session_end=recording.end_time,
    )

    timestamps: list[int] = []
    for ev in events:
        try:
            dt = datetime.fromisoformat(str(ev.timestamp).replace("Z", "+00:00"))
            timestamps.append(int(dt.timestamp() * 1000))
        except (ValueError, TypeError):
            continue

    # Deduplicate: keep timestamps at least 60s apart, max 3
    if not timestamps:
        return []
    timestamps.sort()
    selected = [timestamps[0]]
    for ts in timestamps[1:]:
        if ts - selected[-1] >= 60_000:
            selected.append(ts)
        if len(selected) >= 3:
            break

    return selected


async def run_pipeline(args) -> None:
    client = _build_client(args)
    session_id = args.session_id
    speed = args.speed
    window_s = args.window

    # Step 1: Fetch metadata
    print(f"\n=== Step 1: Fetch metadata for {session_id} ===")
    t0 = time.monotonic()
    recording = await client.get_recording(session_id)
    print(f"  Duration: {recording.recording_duration:.0f}s")
    print(f"  Start URL: {recording.start_url}")
    print(f"  Fetched in {time.monotonic() - t0:.2f}s")

    # Step 2: Resolve timestamps
    if args.auto:
        print(f"\n=== Step 2: Auto-discovering timestamps ===")
        timestamps = await _auto_discover_timestamps(client, session_id, recording)
        if not timestamps:
            print("  No rage clicks, errors, or dead clicks found.")
            print("  Falling back to evenly-spaced timestamps.")
            # Fall back: pick 3 evenly-spaced points
            from datetime import datetime
            start_dt = datetime.fromisoformat(str(recording.start_time).replace("Z", "+00:00"))
            start_ms = int(start_dt.timestamp() * 1000)
            dur_ms = int((recording.recording_duration or 60) * 1000)
            timestamps = [
                start_ms + dur_ms // 4,
                start_ms + dur_ms // 2,
                start_ms + (dur_ms * 3) // 4,
            ]
        for i, ts in enumerate(timestamps):
            print(f"  Timestamp {i+1}: {ts} ms")
    else:
        timestamps = args.timestamps
        if not timestamps:
            print("Error: provide --timestamps or use --auto", file=sys.stderr)
            sys.exit(1)
        print(f"\n=== Step 2: Using {len(timestamps)} provided timestamps ===")

    # Step 3: Ingest
    print(f"\n=== Step 3: Ingest session blobs ===")
    t0 = time.monotonic()
    ingestion = await ingest_session_for_analysis(client=client, recording=recording)
    print(f"  Blob events: {ingestion.blob_events_count}")
    print(f"  Ingested in {time.monotonic() - t0:.2f}s")

    if not ingestion.blob_events:
        print("\nNo blob events. Cannot record clips.", file=sys.stderr)
        sys.exit(1)

    # Step 4: Plan clips
    print(f"\n=== Step 4: Plan clips (window={window_s}s each side) ===")
    from src.posthog_pipeline.rendering.video_capture import _plan_clips, _prepare_events
    prepared = _prepare_events(ingestion.blob_events)
    if not prepared:
        print("No replayable events.", file=sys.stderr)
        sys.exit(1)
    _, first_ts, last_ts = prepared

    clips = _plan_clips(timestamps, first_ts, last_ts, window_ms=window_s * 1000)
    print(f"  Planned {len(clips)} clips:")
    for c in clips:
        print(f"    {c.label}: [{c.start_ms}, {c.end_ms}] duration={c.duration_ms/1000:.1f}s")

    # Step 5: Record clips
    print(f"\n=== Step 5: Record clips ({speed}x speed) ===")
    from src.posthog_pipeline.rendering.video_capture import record_session_clips
    output_dir = Path(args.output_dir)
    t0 = time.monotonic()
    webm_paths = await record_session_clips(
        blob_events=ingestion.blob_events,
        timestamps_ms=timestamps,
        output_dir=output_dir,
        session_id=session_id,
        window_ms=window_s * 1000,
        speed=speed,
    )
    elapsed = time.monotonic() - t0
    print(f"  Recorded {len(webm_paths)} clips in {elapsed:.2f}s")

    # Step 6: Convert to MP4
    print(f"\n=== Step 6: Convert clips to MP4 ===")
    from src.posthog_pipeline.rendering.video_capture import convert_webm_to_mp4
    final_paths = []
    for webm_path in webm_paths:
        try:
            mp4 = await convert_webm_to_mp4(webm_path, remove_webm=True)
            size_mb = mp4.stat().st_size / (1024 * 1024)
            print(f"  {mp4.name}: {size_mb:.1f} MB")
            final_paths.append(mp4)
        except RuntimeError:
            print(f"  {webm_path.name}: kept as WebM (no ffmpeg)")
            final_paths.append(webm_path)

    # Summary
    print(f"\n=== Done ===")
    print(f"  Session:    {session_id}")
    print(f"  Speed:      {speed}x")
    print(f"  Clips:      {len(final_paths)}")
    for p in final_paths:
        print(f"  -> {p}")
    if final_paths:
        print(f"\nOpen first clip: open {final_paths[0]}")


def main():
    parser = argparse.ArgumentParser(
        description="Debug the session clip extraction pipeline.",
    )
    parser.add_argument("session_id", help="PostHog session ID")
    parser.add_argument("--timestamps", type=int, nargs="+",
                        help="Absolute epoch-ms timestamps (up to 3)")
    parser.add_argument("--auto", action="store_true",
                        help="Auto-discover timestamps from rage clicks/errors")
    parser.add_argument("--window", type=int, default=180,
                        help="Half-window size in seconds (default: 180 = 3 min)")
    parser.add_argument("--speed", type=int, default=4, choices=[1, 2, 4, 8],
                        help="Replay speed (default: 4)")
    parser.add_argument("--api-key", help="PostHog API Key (or POSTHOG_API_KEY env)")
    parser.add_argument("--host", help="PostHog Host (or POSTHOG_HOST env)")
    parser.add_argument("--project-id", help="PostHog Project ID (or POSTHOG_PROJECT_ID env)")
    parser.add_argument("--output-dir", default="session_videos",
                        help="Output directory (default: session_videos)")
    args = parser.parse_args()

    if not args.timestamps and not args.auto:
        parser.error("Provide --timestamps or use --auto")

    asyncio.run(run_pipeline(args))


if __name__ == "__main__":
    main()
