"""Debug script for the session video reconstruction pipeline.

Usage:
    python scripts/debug_video.py <session_id> [options]

Requires environment variables (or CLI args):
    POSTHOG_API_KEY
    POSTHOG_HOST
    POSTHOG_PROJECT_ID

Examples:
    # Basic run at default 4x speed
    python scripts/debug_video.py 0192abc-def0-...

    # Slower for maximum fidelity
    python scripts/debug_video.py 0192abc-def0-... --speed 1

    # Fast for long sessions
    python scripts/debug_video.py 0192abc-def0-... --speed 8

    # Auto-discover a recent session
    python scripts/debug_video.py --discover --speed 2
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

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("debug_video")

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


async def discover_session(client: PipelinePostHogClient) -> str:
    print("\n--- Discovering a recent session ---")
    resp = await client.list_recordings(limit=10, date_from="-7d")
    for rec in resp.results:
        dur = rec.recording_duration or 0
        if 30 < dur < 300 and not rec.ongoing:
            print(f"Selected: {rec.id} (duration={dur:.0f}s, url={rec.start_url})")
            return rec.id

    if resp.results:
        rec = resp.results[0]
        print(f"Fallback selection: {rec.id} (duration={rec.recording_duration:.0f}s)")
        return rec.id

    print("No sessions found in the last 7 days.", file=sys.stderr)
    sys.exit(1)


async def run_pipeline(args) -> None:
    client = _build_client(args)

    if args.discover:
        session_id = await discover_session(client)
    else:
        session_id = args.session_id

    if not session_id:
        print("Error: provide a session_id or use --discover", file=sys.stderr)
        sys.exit(1)

    speed = args.speed
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    # Step 1: Fetch recording metadata
    print(f"\n=== Step 1: Fetch metadata for {session_id} ===")
    t0 = time.monotonic()
    recording = await client.get_recording(session_id)
    print(f"  Duration: {recording.recording_duration:.0f}s")
    print(f"  Start URL: {recording.start_url}")
    print(f"  Start time: {recording.start_time}")
    print(f"  Fetched in {time.monotonic() - t0:.2f}s")

    # Step 2: Ingest blobs
    print(f"\n=== Step 2: Ingest session blobs ===")
    t0 = time.monotonic()
    ingestion = await ingest_session_for_analysis(client=client, recording=recording)
    elapsed = time.monotonic() - t0
    print(f"  Blob events: {ingestion.blob_events_count}")
    print(f"  Analyzer events: {len(ingestion.analyzer_events)}")
    if ingestion.parity_diagnostics:
        pd = ingestion.parity_diagnostics
        print(f"  Parity: replayable={pd.is_replayable}, full_snapshots={pd.total_full_snapshots}")
    print(f"  Ingested in {elapsed:.2f}s")

    if not ingestion.blob_events:
        print("\nNo blob events found. Cannot record video.", file=sys.stderr)
        sys.exit(1)

    if ingestion.parity_diagnostics and not ingestion.parity_diagnostics.is_replayable:
        print("\nSession is not replayable (parity check failed).", file=sys.stderr)
        sys.exit(1)

    # Step 3: Record WebM
    print(f"\n=== Step 3: Record session replay as WebM ({speed}x speed) ===")
    from src.posthog_pipeline.rendering.video_capture import record_session_video
    webm_path = output_dir / f"{session_id}.webm"
    t0 = time.monotonic()
    await record_session_video(
        blob_events=ingestion.blob_events,
        output_path=webm_path,
        max_duration_s=args.max_duration,
        speed=speed,
    )
    elapsed = time.monotonic() - t0
    size_mb = webm_path.stat().st_size / (1024 * 1024)
    print(f"  WebM saved: {webm_path} ({size_mb:.1f} MB)")
    print(f"  Recorded in {elapsed:.2f}s")

    # Step 4: Convert to MP4
    print(f"\n=== Step 4: Convert WebM -> MP4 ===")
    from src.posthog_pipeline.rendering.video_capture import convert_webm_to_mp4
    mp4_path = output_dir / f"{session_id}.mp4"
    try:
        t0 = time.monotonic()
        await convert_webm_to_mp4(webm_path, mp4_path, remove_webm=not args.keep_webm)
        elapsed = time.monotonic() - t0
        size_mb = mp4_path.stat().st_size / (1024 * 1024)
        print(f"  MP4 saved: {mp4_path} ({size_mb:.1f} MB)")
        print(f"  Converted in {elapsed:.2f}s")
        final_video = mp4_path
    except RuntimeError as e:
        print(f"  ffmpeg not available: {e}")
        print(f"  Keeping WebM as final output")
        final_video = webm_path

    # Step 5: Extract thumbnail
    print(f"\n=== Step 5: Extract thumbnail ===")
    from src.posthog_pipeline.rendering.video_capture import extract_thumbnail
    thumb_path = output_dir / f"{session_id}.jpg"
    try:
        t0 = time.monotonic()
        await extract_thumbnail(final_video, thumb_path)
        elapsed = time.monotonic() - t0
        size_kb = thumb_path.stat().st_size / 1024
        print(f"  Thumbnail saved: {thumb_path} ({size_kb:.1f} KB)")
        print(f"  Extracted in {elapsed:.2f}s")
    except RuntimeError as e:
        print(f"  Thumbnail extraction failed: {e}")

    # Summary
    print(f"\n=== Done ===")
    print(f"  Session: {session_id}")
    print(f"  Speed:   {speed}x")
    print(f"  Video:   {final_video}")
    if thumb_path.exists():
        print(f"  Thumb:   {thumb_path}")
    print(f"\nOpen with: open {final_video}")


def main():
    parser = argparse.ArgumentParser(
        description="Debug the session video reconstruction pipeline end-to-end.",
    )
    parser.add_argument("session_id", nargs="?", default=None, help="PostHog session ID")
    parser.add_argument("--discover", action="store_true", help="Auto-discover a recent session")
    parser.add_argument("--speed", type=int, default=4, choices=[1, 2, 4, 8],
                        help="Replay speed multiplier (default: 4)")
    parser.add_argument("--api-key", help="PostHog API Key (or POSTHOG_API_KEY env)")
    parser.add_argument("--host", help="PostHog Host (or POSTHOG_HOST env)")
    parser.add_argument("--project-id", help="PostHog Project ID (or POSTHOG_PROJECT_ID env)")
    parser.add_argument("--output-dir", default="session_videos", help="Output directory")
    parser.add_argument("--max-duration", type=int, default=600, help="Max session duration in seconds")
    parser.add_argument("--keep-webm", action="store_true", help="Keep WebM after MP4 conversion")
    args = parser.parse_args()

    if not args.session_id and not args.discover:
        parser.error("Provide a session_id or use --discover")

    asyncio.run(run_pipeline(args))


if __name__ == "__main__":
    main()
