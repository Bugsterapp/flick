from __future__ import annotations

import asyncio
import json
import logging
import shutil
import subprocess
import tempfile
from collections import defaultdict
from dataclasses import dataclass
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


_RRWEB_TYPE_FULL_SNAPSHOT = 2
_RRWEB_TYPE_META = 4
_MIN_WINDOW_EVENTS = 5


def _has_full_snapshot(events: list[dict]) -> bool:
    return any(e.get("type") == _RRWEB_TYPE_FULL_SNAPSHOT for e in events)


def _build_window_chain(
    by_window: dict[str, list[dict]],
) -> list[tuple[str, list[dict]]]:
    """Order windows chronologically and filter out non-replayable ones.

    Each window must have a FullSnapshot (type 2) to be replayable by rrweb.
    Windows are sorted by their first event timestamp so they play in the
    order the user experienced them.
    """
    candidates: list[tuple[int, str, list[dict]]] = []
    for wid, events in by_window.items():
        if len(events) < _MIN_WINDOW_EVENTS:
            logger.debug(
                "Window %s skipped: only %d events (min %d)",
                wid, len(events), _MIN_WINDOW_EVENTS,
            )
            continue
        if not _has_full_snapshot(events):
            logger.debug("Window %s skipped: no FullSnapshot", wid)
            continue
        first = _event_ts(events[0])
        candidates.append((first, wid, events))

    candidates.sort(key=lambda c: c[0])

    chain = [(wid, events) for _, wid, events in candidates]
    if not chain:
        primary = _pick_primary_window(by_window)
        chain = [(primary, by_window[primary])]

    return chain


@dataclass
class ClipRange:
    start_ms: int
    end_ms: int
    label: str
    center_ms: int

    @property
    def duration_ms(self) -> int:
        return self.end_ms - self.start_ms


@dataclass
class RecordingResult:
    path: Path
    time_mapping: list[tuple[float, int]]  # (video_elapsed_s, absolute_event_ts_ms)


_CLIP_MERGE_GAP_MS = 5_000
_MAX_CLIPS = 3
_DEFAULT_CLIP_WINDOW_MS = 180_000  # 3 minutes each side


def _plan_clips(
    timestamps_ms: list[int],
    first_ts: int,
    last_ts: int,
    window_ms: int = _DEFAULT_CLIP_WINDOW_MS,
) -> list[ClipRange]:
    """Convert timestamps into clamped, merged clip ranges."""
    timestamps = sorted(set(timestamps_ms[:_MAX_CLIPS]))
    if not timestamps:
        return []

    raw: list[ClipRange] = []
    for i, ts in enumerate(timestamps):
        start = max(first_ts, ts - window_ms)
        end = min(last_ts, ts + window_ms)
        if end <= start:
            continue
        raw.append(ClipRange(
            start_ms=start, end_ms=end,
            label=f"clip_{i + 1}", center_ms=ts,
        ))

    if not raw:
        return []

    merged: list[ClipRange] = [raw[0]]
    for clip in raw[1:]:
        prev = merged[-1]
        if clip.start_ms <= prev.end_ms + _CLIP_MERGE_GAP_MS:
            merged[-1] = ClipRange(
                start_ms=prev.start_ms,
                end_ms=max(prev.end_ms, clip.end_ms),
                label=f"{prev.label}+{clip.label}",
                center_ms=prev.center_ms,
            )
        else:
            merged.append(clip)

    return merged


def _slice_events_for_clip(
    blob_events: list[ParsedBlobEvent],
    clip: ClipRange,
) -> list[ParsedBlobEvent]:
    """Extract events for a clip range, including bootstrap events.

    For each window_id present in the clip range, includes the latest
    FullSnapshot and Meta events *before* the clip start so rrweb has
    a valid DOM to begin replay from.
    """
    by_window: dict[str, list[ParsedBlobEvent]] = defaultdict(list)
    for ev in blob_events:
        by_window[ev.window_id].append(ev)

    result: list[ParsedBlobEvent] = []

    for wid, w_events in by_window.items():
        w_events.sort(key=lambda e: _event_ts(e.rrweb_event))

        in_range = [
            e for e in w_events
            if clip.start_ms <= _event_ts(e.rrweb_event) <= clip.end_ms
        ]
        if not in_range:
            continue

        # Find bootstrap events: latest Meta + FullSnapshot before clip start
        bootstrap: list[ParsedBlobEvent] = []
        latest_meta: ParsedBlobEvent | None = None
        latest_full: ParsedBlobEvent | None = None

        for e in w_events:
            ts = _event_ts(e.rrweb_event)
            if ts >= clip.start_ms:
                break
            if e.rrweb_event.get("type") == _RRWEB_TYPE_META:
                latest_meta = e
            elif e.rrweb_event.get("type") == _RRWEB_TYPE_FULL_SNAPSHOT:
                latest_full = e

        if latest_meta:
            bootstrap.append(latest_meta)
        if latest_full:
            bootstrap.append(latest_full)

        # Also include any events between the bootstrap and clip start
        # that are incremental mutations needed for DOM consistency
        if latest_full:
            full_ts = _event_ts(latest_full.rrweb_event)
            bridging = [
                e for e in w_events
                if full_ts < _event_ts(e.rrweb_event) < clip.start_ms
            ]
            bootstrap.extend(bridging)

        result.extend(bootstrap)
        result.extend(in_range)

    result.sort(key=lambda e: _event_ts(e.rrweb_event))
    return result


async def record_session_clips(
    blob_events: list[ParsedBlobEvent],
    timestamps_ms: list[int],
    output_dir: Path,
    session_id: str,
    window_ms: int = _DEFAULT_CLIP_WINDOW_MS,
    viewport: tuple[int, int] = _DEFAULT_VIEWPORT,
    speed: int = 4,
) -> list[RecordingResult]:
    """Record short clips around specific timestamps in a session.

    For each timestamp, records a window of [-window_ms, +window_ms] around
    it. Overlapping windows are merged. Each clip is saved as a separate
    WebM file (caller can convert to MP4).

    Returns list of paths to generated clip files.
    """
    speed = max(1, min(speed, 8))
    prepared = _prepare_events(blob_events)
    if prepared is None:
        raise ValueError("No replayable events in blob_events")

    _, first_ts, last_ts = prepared

    clips = _plan_clips(timestamps_ms, first_ts, last_ts, window_ms)
    if not clips:
        logger.warning("No valid clips to record after planning")
        return []

    logger.info(
        "record_session_clips: %d clips planned from %d timestamps, speed=%dx",
        len(clips), len(timestamps_ms), speed,
    )
    for i, clip in enumerate(clips):
        logger.info(
            "  Clip %d: %s, range=[%d, %d], duration=%.1fs",
            i + 1, clip.label, clip.start_ms, clip.end_ms,
            clip.duration_ms / 1000,
        )

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    try:
        from playwright.async_api import async_playwright
    except ImportError:
        raise RuntimeError("playwright is not installed")

    result_paths: list[RecordingResult] = []

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, args=_BROWSER_ARGS)
        try:
            for clip_idx, clip in enumerate(clips):
                clip_events = _slice_events_for_clip(blob_events, clip)
                if not clip_events:
                    logger.warning("Clip %s has no events, skipping", clip.label)
                    continue

                by_window: dict[str, list[dict]] = defaultdict(list)
                for ev in clip_events:
                    by_window[ev.window_id].append(ev.rrweb_event)
                for events in by_window.values():
                    events.sort(key=lambda e: _event_ts(e))

                window_chain = _build_window_chain(by_window)
                if not window_chain:
                    logger.warning("Clip %s: no replayable windows", clip.label)
                    continue

                total_clip_events = sum(len(e) for _, e in window_chain)
                logger.info(
                    "Recording clip %d/%d (%s): %d windows, %d events",
                    clip_idx + 1, len(clips), clip.label,
                    len(window_chain), total_clip_events,
                )

                tmp_video_dir = tempfile.mkdtemp(prefix=f"flick_clip_{clip_idx}_")
                clip_path = output_dir / f"{session_id}_{clip.label}.webm"

                try:
                    context = await browser.new_context(
                        viewport={"width": viewport[0], "height": viewport[1]},
                        record_video_dir=tmp_video_dir,
                        record_video_size={
                            "width": viewport[0], "height": viewport[1],
                        },
                    )
                    page = await context.new_page()
                    page.on(
                        "pageerror",
                        lambda err: logger.warning("Clip JS error: %s", err),
                    )

                    await page.set_content(_MINIMAL_HTML)
                    await page.add_script_tag(path=str(_RRWEB_JS))

                    await page.evaluate(
                        "window.__timeMapping = []; window.__videoStartTime = performance.now();"
                    )

                    clip_timeout_ms = min(
                        (clip.duration_ms // speed) + 30_000 * len(window_chain),
                        _MAX_REPLAY_TIMEOUT_MS,
                    )
                    page.set_default_timeout(clip_timeout_ms + 30_000)
                    viewport_set = False

                    for win_idx, (wid, events) in enumerate(window_chain):
                        if len(events) < 2:
                            continue

                        events_json = json.dumps(events, separators=(",", ":"))
                        if len(events_json) > 80 * 1024 * 1024:
                            continue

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
                            logger.exception("Clip %s: parse failed for window %s", clip.label, wid)
                            continue

                        if ok != "ok":
                            continue

                        try:
                            await page.evaluate("""(speed) => {
                                if (window.__replayer) {
                                    try { window.__replayer.destroy(); } catch(e) {}
                                }
                                document.getElementById('player').innerHTML = '';

                                const events = window.__allEvents;
                                const replayer = new rrweb.Replayer(events, {
                                    root: document.getElementById('player'),
                                    speed: speed,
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
                            }""", speed)
                        except Exception:
                            logger.exception("Clip %s: replayer failed for window %s", clip.label, wid)
                            continue

                        await page.wait_for_timeout(500 if win_idx == 0 else 300)

                        if not viewport_set:
                            try:
                                dimensions = await page.evaluate("""() => {
                                    const iframe = document.querySelector('iframe');
                                    if (iframe) return {
                                        width: iframe.offsetWidth || iframe.clientWidth,
                                        height: iframe.offsetHeight || iframe.clientHeight
                                    };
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
                            except Exception:
                                dimensions = None
                            if dimensions and dimensions["width"] > 200 and dimensions["height"] > 200:
                                vw = min(dimensions["width"], 1920)
                                vh = min(dimensions["height"], 1080)
                                await page.set_viewport_size({"width": vw, "height": vh})
                                await page.wait_for_timeout(200)
                            viewport_set = True

                        window_span = _event_ts(events[-1]) - _event_ts(events[0])
                        win_timeout = min(
                            (window_span // speed) + 30_000,
                            _MAX_REPLAY_TIMEOUT_MS,
                        )
                        first_event_ts = _event_ts(events[0])
                        try:
                            result = await page.evaluate("""(args) => {
                                const { timeoutMs, firstEventTs } = args;
                                if (!window.__timeMapping) window.__timeMapping = [];
                                if (!window.__videoStartTime) window.__videoStartTime = performance.now();

                                if (window.__mapInterval) {
                                    clearInterval(window.__mapInterval);
                                    window.__mapInterval = null;
                                }

                                const startElapsed = (performance.now() - window.__videoStartTime) / 1000;
                                window.__timeMapping.push([startElapsed, firstEventTs]);

                                window.__mapInterval = setInterval(() => {
                                    try {
                                        const elapsed = (performance.now() - window.__videoStartTime) / 1000;
                                        const rt = window.__replayer.getCurrentTime();
                                        window.__timeMapping.push([elapsed, firstEventTs + rt]);
                                    } catch(e) {}
                                }, 500);

                                return new Promise((resolve) => {
                                    const replayer = window.__replayer;
                                    const timer = setTimeout(() => {
                                        clearInterval(window.__mapInterval);
                                        window.__mapInterval = null;
                                        resolve('timeout');
                                    }, timeoutMs);
                                    replayer.on('finish', () => {
                                        clearTimeout(timer);
                                        clearInterval(window.__mapInterval);
                                        window.__mapInterval = null;
                                        try {
                                            const elapsed = (performance.now() - window.__videoStartTime) / 1000;
                                            const rt = replayer.getCurrentTime();
                                            window.__timeMapping.push([elapsed, firstEventTs + rt]);
                                        } catch(e) {}
                                        resolve('finished');
                                    });
                                    replayer.play();
                                });
                            }""", {"timeoutMs": win_timeout, "firstEventTs": first_event_ts})
                            logger.info(
                                "Clip %s window %d/%d: %s",
                                clip.label, win_idx + 1, len(window_chain), result,
                            )
                        except Exception:
                            logger.exception(
                                "Clip %s: playback failed window %d/%d",
                                clip.label, win_idx + 1, len(window_chain),
                            )
                        await page.wait_for_timeout(300)

                    try:
                        raw_mapping = await page.evaluate("window.__timeMapping || []")
                        clip_time_mapping = [
                            (float(v), int(a)) for v, a in raw_mapping
                        ] if raw_mapping else []
                    except Exception:
                        clip_time_mapping = []

                    await page.wait_for_timeout(500)
                    video_path_str = await page.video.path()
                    await context.close()

                    src = Path(video_path_str)
                    if src.exists() and src.stat().st_size > 1000:
                        clip_path.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(src), str(clip_path))
                        logger.info(
                            "Clip %s saved: %s (%.1f MB, %d time mapping points)",
                            clip.label, clip_path,
                            clip_path.stat().st_size / (1024 * 1024),
                            len(clip_time_mapping),
                        )
                        result_paths.append(RecordingResult(
                            path=clip_path,
                            time_mapping=clip_time_mapping,
                        ))
                    else:
                        logger.warning("Clip %s: no video file produced", clip.label)

                finally:
                    shutil.rmtree(tmp_video_dir, ignore_errors=True)

        finally:
            await browser.close()

    return result_paths


async def record_session_video(
    blob_events: list[ParsedBlobEvent],
    output_path: Path,
    viewport: tuple[int, int] = _DEFAULT_VIEWPORT,
    max_duration_s: int = 600,
    speed: int = 1,
) -> RecordingResult:
    """Record a full session replay as a WebM video.

    Chains all window_ids in chronological order so the entire session is
    captured, even when PostHog splits the recording across multiple windows
    (tab switches, full-page navigations, etc.).

    Uses Playwright's native ``record_video_dir`` to capture the browser
    while rrweb Replayer plays each window sequentially with
    ``skipInactive: true``.

    Args:
        speed: Replay speed multiplier (1, 2, 4, 8). Higher values reduce
               recording time proportionally but may drop frames on very
               fast DOM mutations.
    """
    speed = max(1, min(speed, 8))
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

    window_chain = _build_window_chain(by_window)
    total_events = sum(len(events) for _, events in window_chain)

    logger.info(
        "record_session_video: %d windows in chain, %d total events, "
        "span=%dms (%.1fs), speed=%dx",
        len(window_chain), total_events,
        session_span_ms, session_span_ms / 1000, speed,
    )
    for i, (wid, events) in enumerate(window_chain):
        span = _event_ts(events[-1]) - _event_ts(events[0]) if len(events) > 1 else 0
        logger.info(
            "  Window %d/%d: id=%s, events=%d, span=%.1fs",
            i + 1, len(window_chain), wid, len(events), span / 1000,
        )

    total_playback_ms = sum(
        _event_ts(events[-1]) - _event_ts(events[0])
        for _, events in window_chain
        if len(events) > 1
    )
    timeout_ms = min(
        (total_playback_ms // speed) + 30_000 * len(window_chain),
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

                await page.evaluate(
                    "window.__timeMapping = []; window.__videoStartTime = performance.now();"
                )

                page.set_default_timeout(timeout_ms + 30_000)
                viewport_set = False

                for win_idx, (wid, events) in enumerate(window_chain):
                    if len(events) < 2:
                        continue

                    events_json = json.dumps(events, separators=(",", ":"))
                    events_size_mb = len(events_json) / (1024 * 1024)

                    if len(events_json) > 80 * 1024 * 1024:
                        logger.warning(
                            "Window %s events too large (%.1f MB), skipping",
                            wid, events_size_mb,
                        )
                        continue

                    logger.info(
                        "Playing window %d/%d: %s (%d events, %.1f MB)",
                        win_idx + 1, len(window_chain), wid,
                        len(events), events_size_mb,
                    )

                    # Inject events and create Replayer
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
                        logger.exception("Failed to parse events for window %s", wid)
                        continue

                    if ok != "ok":
                        logger.warning("Event injection for window %s returned: %s", wid, ok)
                        continue

                    try:
                        await page.evaluate("""(speed) => {
                            if (window.__replayer) {
                                try { window.__replayer.destroy(); } catch(e) {}
                            }
                            document.getElementById('player').innerHTML = '';

                            const events = window.__allEvents;
                            const replayer = new rrweb.Replayer(events, {
                                root: document.getElementById('player'),
                                speed: speed,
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
                        }""", speed)
                    except Exception:
                        logger.exception("Failed to create replayer for window %s", wid)
                        continue

                    await page.wait_for_timeout(500 if win_idx == 0 else 300)

                    # Measure and set viewport on the first window only
                    if not viewport_set:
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
                            logger.info("Replayer dimensions: %dx%d, resizing viewport", vw, vh)
                            await page.set_viewport_size({"width": vw, "height": vh})
                            await page.wait_for_timeout(200)
                        viewport_set = True

                    # Play this window's events to completion
                    window_span_ms = _event_ts(events[-1]) - _event_ts(events[0])
                    window_timeout_ms = min(
                        (window_span_ms // speed) + 30_000,
                        _MAX_REPLAY_TIMEOUT_MS,
                    )

                    first_event_ts = _event_ts(events[0])
                    try:
                        result = await page.evaluate("""(args) => {
                            const { timeoutMs, firstEventTs } = args;
                            if (!window.__timeMapping) window.__timeMapping = [];
                            if (!window.__videoStartTime) window.__videoStartTime = performance.now();

                            if (window.__mapInterval) {
                                clearInterval(window.__mapInterval);
                                window.__mapInterval = null;
                            }

                            const startElapsed = (performance.now() - window.__videoStartTime) / 1000;
                            window.__timeMapping.push([startElapsed, firstEventTs]);

                            window.__mapInterval = setInterval(() => {
                                try {
                                    const elapsed = (performance.now() - window.__videoStartTime) / 1000;
                                    const rt = window.__replayer.getCurrentTime();
                                    window.__timeMapping.push([elapsed, firstEventTs + rt]);
                                } catch(e) {}
                            }, 500);

                            return new Promise((resolve) => {
                                const replayer = window.__replayer;
                                const timer = setTimeout(() => {
                                    clearInterval(window.__mapInterval);
                                    window.__mapInterval = null;
                                    resolve('timeout');
                                }, timeoutMs);
                                replayer.on('finish', () => {
                                    clearTimeout(timer);
                                    clearInterval(window.__mapInterval);
                                    window.__mapInterval = null;
                                    try {
                                        const elapsed = (performance.now() - window.__videoStartTime) / 1000;
                                        const rt = replayer.getCurrentTime();
                                        window.__timeMapping.push([elapsed, firstEventTs + rt]);
                                    } catch(e) {}
                                    resolve('finished');
                                });
                                replayer.play();
                            });
                        }""", {"timeoutMs": window_timeout_ms, "firstEventTs": first_event_ts})
                        logger.info(
                            "Window %d/%d playback: %s",
                            win_idx + 1, len(window_chain), result,
                        )
                    except Exception:
                        logger.exception(
                            "Playback failed for window %d/%d (%s)",
                            win_idx + 1, len(window_chain), wid,
                        )

                    await page.wait_for_timeout(300)

                # Read time mapping before closing context
                try:
                    raw_mapping = await page.evaluate("window.__timeMapping || []")
                    video_time_mapping = [
                        (float(v), int(a)) for v, a in raw_mapping
                    ] if raw_mapping else []
                except Exception:
                    video_time_mapping = []

                # Finalize video
                await page.wait_for_timeout(500)

                video_path_str = await page.video.path()
                await context.close()

                src = Path(video_path_str)
                if src.exists():
                    shutil.move(str(src), str(output_path))
                    logger.info(
                        "Video saved: %s (%.1f MB, %d time mapping points)",
                        output_path, output_path.stat().st_size / (1024 * 1024),
                        len(video_time_mapping),
                    )
                else:
                    raise FileNotFoundError(
                        f"Playwright video file not found at {src}"
                    )

            finally:
                await browser.close()
    finally:
        shutil.rmtree(tmp_video_dir, ignore_errors=True)

    return RecordingResult(path=output_path, time_mapping=video_time_mapping)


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
    """Convert a WebM file to MP4 (H.264) using ffmpeg."""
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

    logger.info("Converting WebM->MP4: %s -> %s", webm_path.name, mp4_path.name)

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
        "MP4 conversion done: %.1f MB -> %.1f MB (%.0f%% of original)",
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
    """Extract a single frame from a video as a JPEG thumbnail."""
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
