from __future__ import annotations

import asyncio
import json
import logging
import shutil
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path

from src.posthog_pipeline.models.rrweb import ParsedBlobEvent

logger = logging.getLogger(__name__)

_RRWEB_JS = Path(__file__).parent / "static" / "rrweb.umd.cjs.js"

_DEFAULT_VIEWPORT = (1280, 720)

_MINIMAL_HTML = """\
<!DOCTYPE html>
<html><head>
<style>
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body { background: #fff; }
  #player { position: relative; display: inline-block; }
  .replayer-wrapper { transform-origin: top left; }
  iframe { border: none; display: block; }
</style>
</head><body><div id="player"></div></body></html>
"""

_BROWSER_ARGS = [
    "--disable-web-security",
    "--disable-features=IsolateOrigins,site-per-process",
    "--disable-dev-shm-usage",
    "--no-sandbox",
    "--disable-gpu",
]

_MAX_REPLAY_TIMEOUT_MS = 900_000  # 15 minutes hard cap


def _event_ts(event: dict, default: int = 0) -> int:
    ts = event.get("timestamp")
    return ts if isinstance(ts, int) else default


def _prepare_events(
    blob_events: list[ParsedBlobEvent],
) -> tuple[dict[str, list[dict]], int, int] | None:
    """Group rrweb events by window and compute timeline bounds."""
    if not blob_events:
        return None

    by_window: dict[str, list[dict]] = defaultdict(list)
    for ev in blob_events:
        by_window[ev.window_id].append(ev.rrweb_event)

    first_ts: int | None = None
    last_ts: int | None = None
    for events in by_window.values():
        events.sort(key=lambda e: _event_ts(e))
        if not events:
            continue
        ft = _event_ts(events[0])
        lt = _event_ts(events[-1])
        first_ts = ft if first_ts is None else min(first_ts, ft)
        last_ts = lt if last_ts is None else max(last_ts, lt)

    if not by_window or first_ts is None or last_ts is None:
        return None

    return by_window, first_ts, last_ts


def _pick_primary_window(by_window: dict[str, list[dict]]) -> str:
    """Return the window_id with the most events."""
    return max(by_window, key=lambda wid: len(by_window[wid]))


async def record_session_video(
    blob_events: list[ParsedBlobEvent],
    output_path: Path,
    viewport: tuple[int, int] = _DEFAULT_VIEWPORT,
    max_duration_s: int = 600,
) -> Path:
    """Record a full session replay as a WebM video.

    Uses Playwright's native ``record_video_dir`` to capture the browser
    while rrweb Replayer plays the session at 1x speed with
    ``skipInactive: true``.
    """
    prepared = _prepare_events(blob_events)
    if prepared is None:
        raise ValueError("No replayable events in blob_events")

    by_window, first_ts, last_ts = prepared
    session_span_ms = last_ts - first_ts

    if session_span_ms <= 0:
        raise ValueError(f"Session has zero duration (span={session_span_ms}ms)")

    if session_span_ms > max_duration_s * 1000:
        logger.warning(
            "Session span %dms exceeds max %ds, will be capped by timeout",
            session_span_ms, max_duration_s,
        )

    primary_wid = _pick_primary_window(by_window)
    events = by_window[primary_wid]

    if len(events) < 2:
        raise ValueError(
            f"Primary window {primary_wid} has only {len(events)} events"
        )

    events_json = json.dumps(events, separators=(",", ":"))
    events_size_mb = len(events_json) / (1024 * 1024)

    if len(events_json) > 80 * 1024 * 1024:
        raise ValueError(
            f"Events JSON too large ({events_size_mb:.1f} MB), cannot load in browser"
        )

    logger.info(
        "record_session_video: window=%s, events=%d, span=%dms (%.1fs), "
        "json=%.1f MB",
        primary_wid, len(events), session_span_ms, session_span_ms / 1000,
        events_size_mb,
    )

    timeout_ms = min(
        session_span_ms + 30_000,  # session duration + 30s buffer
        _MAX_REPLAY_TIMEOUT_MS,
    )

    try:
        from playwright.async_api import async_playwright
    except ImportError:
        raise RuntimeError("playwright is not installed")

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    tmp_video_dir = tempfile.mkdtemp(prefix="flick_video_")

    try:
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True, args=_BROWSER_ARGS,
            )
            try:
                context = await browser.new_context(
                    viewport={"width": viewport[0], "height": viewport[1]},
                    record_video_dir=tmp_video_dir,
                    record_video_size={
                        "width": viewport[0],
                        "height": viewport[1],
                    },
                )
                page = await context.new_page()
                page.on(
                    "pageerror",
                    lambda err: logger.warning("Video JS error: %s", err),
                )

                await page.set_content(_MINIMAL_HTML)
                await page.add_script_tag(path=str(_RRWEB_JS))

                try:
                    ok = await page.evaluate(
                        """(eventsJson) => {
                        window.__allEvents = JSON.parse(eventsJson);
                        if (window.__allEvents.length < 2) return 'too_few';
                        return 'ok';
                    }""",
                        events_json,
                    )
                except Exception:
                    logger.exception("Failed to parse events in browser")
                    raise ValueError("Failed to parse events in browser")

                if ok != "ok":
                    raise ValueError(f"Event injection returned: {ok}")

                await page.wait_for_timeout(200)

                try:
                    await page.evaluate("""() => {
                        const events = window.__allEvents;
                        const replayer = new rrweb.Replayer(events, {
                            root: document.getElementById('player'),
                            speed: 1,
                            skipInactive: true,
                            triggerFocus: false,
                            mouseTail: false,
                            UNSAFE_replayCanvas: true,
                            insertStyleRules: [
                                ".ph-no-capture { mask-image: paint(mask-empty); }"
                            ],
                        });
                        window.__replayer = replayer;
                        replayer.pause(0);
                    }""")
                except Exception:
                    logger.exception("Failed to create replayer")
                    raise ValueError("Failed to create rrweb Replayer")

                # Let the first full snapshot render before measuring
                await page.wait_for_timeout(1000)

                try:
                    dimensions = await page.evaluate("""() => {
                        const iframe = document.querySelector('iframe');
                        if (iframe) {
                            return {
                                width: iframe.offsetWidth || iframe.clientWidth,
                                height: iframe.offsetHeight || iframe.clientHeight
                            };
                        }
                        const el = document.querySelector('.replayer-wrapper');
                        if (el) {
                            const rect = el.getBoundingClientRect();
                            return {
                                width: Math.ceil(rect.width) || el.offsetWidth,
                                height: Math.ceil(rect.height) || el.offsetHeight
                            };
                        }
                        return null;
                    }""")
                except Exception as exc:
                    logger.warning("Failed to measure replayer dimensions: %s", exc)
                    dimensions = None

                if dimensions and dimensions["width"] > 200 and dimensions["height"] > 200:
                    vw = min(dimensions["width"], 1920)
                    vh = min(dimensions["height"], 1080)
                    logger.info(
                        "Replayer dimensions: %dx%d, resizing viewport",
                        vw, vh,
                    )
                    await page.set_viewport_size(
                        {"width": vw, "height": vh}
                    )
                    await page.wait_for_timeout(200)
                else:
                    logger.info(
                        "Replayer dimensions too small or unavailable (%s), "
                        "keeping default viewport %dx%d",
                        dimensions, viewport[0], viewport[1],
                    )

                logger.info(
                    "Starting replay playback (timeout=%dms)...", timeout_ms,
                )

                page.set_default_timeout(timeout_ms + 30_000)

                try:
                    result = await page.evaluate("""(timeoutMs) => {
                        return new Promise((resolve) => {
                            const replayer = window.__replayer;
                            const timer = setTimeout(() => {
                                resolve('timeout');
                            }, timeoutMs);
                            replayer.on('finish', () => {
                                clearTimeout(timer);
                                resolve('finished');
                            });
                            replayer.play();
                        });
                    }""", timeout_ms)
                    logger.info("Replay playback result: %s", result)
                except Exception:
                    logger.exception("Replay playback failed or timed out")

                await page.wait_for_timeout(500)

                video_path_str = await page.video.path()
                await context.close()

                src = Path(video_path_str)
                if src.exists():
                    shutil.move(str(src), str(output_path))
                    logger.info(
                        "Video saved: %s (%.1f MB)",
                        output_path, output_path.stat().st_size / (1024 * 1024),
                    )
                else:
                    raise FileNotFoundError(
                        f"Playwright video file not found at {src}"
                    )

            finally:
                await browser.close()
    finally:
        shutil.rmtree(tmp_video_dir, ignore_errors=True)

    return output_path


def _check_ffmpeg() -> str:
    """Return the ffmpeg binary path, or raise if not available."""
    path = shutil.which("ffmpeg")
    if not path:
        raise RuntimeError(
            "ffmpeg is not installed or not on PATH. "
            "Install it with: apt-get install ffmpeg (Linux) or brew install ffmpeg (macOS)"
        )
    return path


async def convert_webm_to_mp4(
    webm_path: Path,
    mp4_path: Path | None = None,
    *,
    crf: int = 23,
    preset: str = "fast",
    remove_webm: bool = True,
) -> Path:
    """Convert a WebM file to MP4 (H.264 + AAC) using ffmpeg.

    Args:
        webm_path: Source WebM file.
        mp4_path: Destination MP4 path. Defaults to same name with .mp4 extension.
        crf: Constant Rate Factor (18=high quality, 23=balanced, 28=smaller).
        preset: Encoding speed preset (ultrafast, fast, medium, slow).
        remove_webm: Delete the source WebM after successful conversion.

    Returns:
        Path to the output MP4 file.
    """
    ffmpeg = _check_ffmpeg()
    webm_path = Path(webm_path)
    if not webm_path.exists():
        raise FileNotFoundError(f"WebM file not found: {webm_path}")

    if mp4_path is None:
        mp4_path = webm_path.with_suffix(".mp4")
    mp4_path = Path(mp4_path)
    mp4_path.parent.mkdir(parents=True, exist_ok=True)

    cmd = [
        ffmpeg, "-y",
        "-i", str(webm_path),
        "-c:v", "libx264",
        "-preset", preset,
        "-crf", str(crf),
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        "-an",
        str(mp4_path),
    ]

    logger.info("Converting WebM→MP4: %s → %s", webm_path.name, mp4_path.name)

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    _, stderr = await proc.communicate()

    if proc.returncode != 0:
        err_msg = stderr.decode(errors="replace")[-2000:]
        raise RuntimeError(f"ffmpeg conversion failed (rc={proc.returncode}): {err_msg}")

    if not mp4_path.exists() or mp4_path.stat().st_size < 1000:
        raise RuntimeError("ffmpeg produced an empty or missing output file")

    webm_mb = webm_path.stat().st_size / (1024 * 1024)
    mp4_mb = mp4_path.stat().st_size / (1024 * 1024)
    logger.info(
        "MP4 conversion done: %.1f MB → %.1f MB (%.0f%% of original)",
        webm_mb, mp4_mb, (mp4_mb / webm_mb * 100) if webm_mb > 0 else 0,
    )

    if remove_webm:
        webm_path.unlink(missing_ok=True)

    return mp4_path


async def extract_thumbnail(
    video_path: Path,
    thumbnail_path: Path | None = None,
    *,
    timestamp_s: float = 2.0,
    width: int = 640,
) -> Path:
    """Extract a single frame from a video as a JPEG thumbnail.

    Args:
        video_path: Source video file (WebM or MP4).
        thumbnail_path: Output JPEG path. Defaults to same name with .jpg extension.
        timestamp_s: Time offset in seconds for the frame to extract.
        width: Output width in pixels (height scales proportionally).

    Returns:
        Path to the output JPEG file.
    """
    ffmpeg = _check_ffmpeg()
    video_path = Path(video_path)
    if not video_path.exists():
        raise FileNotFoundError(f"Video file not found: {video_path}")

    if thumbnail_path is None:
        thumbnail_path = video_path.with_suffix(".jpg")
    thumbnail_path = Path(thumbnail_path)
    thumbnail_path.parent.mkdir(parents=True, exist_ok=True)

    cmd = [
        ffmpeg, "-y",
        "-ss", str(timestamp_s),
        "-i", str(video_path),
        "-vframes", "1",
        "-vf", f"scale={width}:-2",
        "-q:v", "3",
        str(thumbnail_path),
    ]

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    _, stderr = await proc.communicate()

    if proc.returncode != 0:
        err_msg = stderr.decode(errors="replace")[-1000:]
        raise RuntimeError(f"Thumbnail extraction failed (rc={proc.returncode}): {err_msg}")

    if not thumbnail_path.exists():
        raise RuntimeError("ffmpeg thumbnail extraction produced no output")

    logger.info(
        "Thumbnail extracted: %s (%.1f KB)",
        thumbnail_path.name, thumbnail_path.stat().st_size / 1024,
    )
    return thumbnail_path
