from __future__ import annotations

import json
import logging
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from src.posthog_pipeline.detection.clustering import SignalCluster
from src.posthog_pipeline.detection.models import Finding
from src.posthog_pipeline.extraction.models import NavigationEvent
from src.posthog_pipeline.models.rrweb import ParsedBlobEvent

logger = logging.getLogger(__name__)

_RRWEB_JS = Path(__file__).parent / "static" / "rrweb.umd.cjs.js"

_CAPTURE_STEP_MS = 1000
_CAPTURE_RADIUS_MS = 3000
_LONG_SPAN_THRESHOLD_MS = 5000
_DEDUP_THRESHOLD_MS = 500

_DEFAULT_VIEWPORT = (1280, 720)
_REUSE_SETTLE_MS = 300
_MAX_EVENTS_INLINE_BYTES = 5 * 1024 * 1024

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

_RRWEB_TYPE_FULL_SNAPSHOT = 2
_RRWEB_TYPE_INCREMENTAL = 3
_RRWEB_TYPE_META = 4


@dataclass
class CapturedFrame:
    signal_index: int
    offset_label: str      # e.g. "T-3s", "T+0s", "end+2s"
    timestamp: int
    relative_sec: float    # offset in seconds from finding.timestamp
    screenshot_bytes: bytes


@dataclass
class _CaptureTask:
    """A single unique timestamp to render, shared across multiple signals."""
    target_ts: int
    assignments: list[tuple[int, str, float]] = field(default_factory=list)


@dataclass
class _PreparedEvents:
    by_window: dict[str, list[dict]]
    first_ts: int
    last_ts: int


def _event_ts(event: dict, default: int = 0) -> int:
    ts = event.get("timestamp")
    return ts if isinstance(ts, int) else default


_CLUSTER_FRAME_OFFSETS_MS = (-4000, -2000, 0, 2000, 4000)
_MAX_CLUSTER_FRAMES = len(_CLUSTER_FRAME_OFFSETS_MS)

_EVENT_FRAME_OFFSETS_MS = (-10000, -8000, -6000, -4000, -2000, 0, 2000, 4000, 6000, 8000, 10000)


async def capture_cluster_frames(
    blob_events: list[ParsedBlobEvent],
    clusters: list[SignalCluster],
    viewport: tuple[int, int] = _DEFAULT_VIEWPORT,
) -> dict[int, list[CapturedFrame]]:
    """Capture screenshots for each cluster's center of gravity.

    Returns a dict mapping cluster index to its list of captured frames.
    Each cluster gets exactly 5 frames at fixed offsets from the cluster's
    center of gravity: -4s, -2s, 0, +2s, +4s (clamped to recording bounds).
    """
    if not clusters:
        return {}

    prepared = _prepare_events_by_window(blob_events)
    if prepared is None:
        return {}

    first_ts = prepared.first_ts
    last_ts = prepared.last_ts
    session_span_ms = last_ts - first_ts

    all_events = _flatten_events(prepared.by_window)
    diag = _analyse_events(all_events)
    logger.info(
        "rrweb timeline: first_ts=%d, last_ts=%d, span=%dms (%.1fs), "
        "events=%d, types=%s, type3_sources=%s",
        first_ts, last_ts, session_span_ms, session_span_ms / 1000,
        len(all_events), diag["type_counts"], diag["type3_sources"],
    )

    all_tasks: list[tuple[int, int, str, float]] = []

    for cluster_idx, cluster in enumerate(clusters):
        cog = cluster.center_of_gravity

        if cog < first_ts or cog > last_ts:
            logger.warning(
                "Cluster %d: center_of_gravity=%d is outside rrweb range "
                "[%d, %d], skipping",
                cluster_idx, cog, first_ts, last_ts,
            )
            continue

        logger.info(
            "Cluster %d: cog=%d, offset_from_first=%dms (%.1fs), findings=%d",
            cluster_idx, cog,
            cog - first_ts,
            (cog - first_ts) / 1000,
            len(cluster.findings),
        )

        for offset_ms in _CLUSTER_FRAME_OFFSETS_MS:
            cap_ts = max(first_ts, min(last_ts, cog + offset_ms))
            relative_sec = offset_ms / 1000
            label = f"C{cluster_idx}_{relative_sec:+.0f}s"
            all_tasks.append((cap_ts, cluster_idx, label, relative_sec))

    all_tasks.sort(key=lambda t: t[0])

    deduped_tasks: list[_CaptureTask] = []
    for target_ts, cluster_idx, label, relative_sec in all_tasks:
        if (
            deduped_tasks
            and abs(target_ts - deduped_tasks[-1].target_ts) < _DEDUP_THRESHOLD_MS
        ):
            deduped_tasks[-1].assignments.append((cluster_idx, label, relative_sec))
        else:
            deduped_tasks.append(
                _CaptureTask(
                    target_ts=target_ts,
                    assignments=[(cluster_idx, label, relative_sec)],
                )
            )

    logger.info(
        "Cluster capture: %d clusters produced %d unique render tasks",
        len(clusters), len(deduped_tasks),
    )

    screenshots = await _dispatch_render(
        prepared.by_window, deduped_tasks, first_ts, viewport,
    )
    return _tasks_to_frames(deduped_tasks, screenshots)


async def capture_event_frames(
    blob_events: list[ParsedBlobEvent],
    event_ts: int,
    viewport: tuple[int, int] = _DEFAULT_VIEWPORT,
) -> list[CapturedFrame]:
    """Capture screenshots around a specific event timestamp.

    Returns a flat list of 10 frames at fixed offsets from ``event_ts``:
    -30s, -20s, -12s, -6s, -2s, +2s, +6s, +12s, +20s, +30s
    (clamped to the recording bounds).
    """
    prepared = _prepare_events_by_window(blob_events)
    if prepared is None:
        return []

    first_ts = prepared.first_ts
    last_ts = prepared.last_ts

    if event_ts < first_ts or event_ts > last_ts:
        logger.warning(
            "capture_event_frames: event_ts=%d is outside rrweb range [%d, %d], "
            "clamping to session bounds",
            event_ts, first_ts, last_ts,
        )
        event_ts = max(first_ts, min(last_ts, event_ts))

    tasks: list[_CaptureTask] = []
    for i, offset_ms in enumerate(_EVENT_FRAME_OFFSETS_MS):
        cap_ts = max(first_ts, min(last_ts, event_ts + offset_ms))
        relative_sec = offset_ms / 1000
        if offset_ms < 0:
            label = f"T{relative_sec:+.0f}s"
        elif offset_ms == 0:
            label = "T+0s_EVENT"
        else:
            label = f"T{relative_sec:+.0f}s"

        if tasks and abs(cap_ts - tasks[-1].target_ts) < _DEDUP_THRESHOLD_MS:
            tasks[-1].assignments.append((0, label, relative_sec))
        else:
            tasks.append(
                _CaptureTask(
                    target_ts=cap_ts,
                    assignments=[(0, label, relative_sec)],
                )
            )

    logger.info(
        "capture_event_frames: event_ts=%d, %d unique render tasks",
        event_ts, len(tasks),
    )

    screenshots = await _dispatch_render(
        prepared.by_window, tasks, first_ts, viewport,
    )

    frames: list[CapturedFrame] = []
    for task, screenshot in zip(tasks, screenshots):
        if screenshot is None:
            continue
        for _, label, relative_sec in task.assignments:
            frames.append(CapturedFrame(
                signal_index=0,
                offset_label=label,
                timestamp=task.target_ts,
                relative_sec=relative_sec,
                screenshot_bytes=screenshot,
            ))
    frames.sort(key=lambda f: f.timestamp)
    return frames


def _build_capture_plan(
    finding: Finding,
    first_ts: int,
    last_ts: int,
    *,
    radius_ms: int = _CAPTURE_RADIUS_MS,
    step_ms: int = _CAPTURE_STEP_MS,
) -> list[tuple[str, int]]:
    """Return (label, absolute_ts) pairs for all frames to capture.

    Generates one frame per ``step_ms`` in the window
    [T - radius_ms, T + radius_ms] around ``finding.timestamp``.

    For findings whose screenshot_hint spans longer than
    ``_LONG_SPAN_THRESHOLD_MS``, an identical window is generated around
    the *end* of the span.

    All timestamps are clamped to ``[first_ts, last_ts]`` (the recording
    bounds) and then deduplicated so frames within ``_DEDUP_THRESHOLD_MS``
    of each other are collapsed to one, avoiding wasted captures near the
    session start or end.
    """
    raw: list[tuple[str, int]] = []

    for offset_ms in range(-radius_ms, radius_ms + 1, step_ms):
        ts = finding.timestamp + offset_ms
        label = f"T{offset_ms // 1000:+d}s"
        raw.append((label, ts))

    hint = finding.evidence.screenshot_hint
    if hint and (hint.to_ts - hint.from_ts) > _LONG_SPAN_THRESHOLD_MS:
        for offset_ms in range(-radius_ms, radius_ms + 1, step_ms):
            ts = hint.to_ts + offset_ms
            label = f"end{offset_ms // 1000:+d}s"
            raw.append((label, ts))

    clamped = [
        (label, max(first_ts, min(last_ts, ts)))
        for label, ts in raw
    ]

    clamped.sort(key=lambda x: x[1])
    deduped: list[tuple[str, int]] = []
    for label, ts in clamped:
        if deduped and abs(ts - deduped[-1][1]) < _DEDUP_THRESHOLD_MS:
            continue
        deduped.append((label, ts))

    return deduped


def _prepare_events_by_window(blob_events: list[ParsedBlobEvent]) -> _PreparedEvents | None:
    """Group rrweb events by window and compute global timeline bounds."""
    if not blob_events:
        return None

    by_window: dict[str, list[dict]] = defaultdict(list)
    for ev in blob_events:
        by_window[ev.window_id].append(ev.rrweb_event)

    first_ts: int | None = None
    last_ts: int | None = None
    total_events = 0
    for events in by_window.values():
        events.sort(key=lambda e: _event_ts(e))
        if not events:
            continue
        total_events += len(events)
        first = _event_ts(events[0])
        last = _event_ts(events[-1])
        first_ts = first if first_ts is None else min(first_ts, first)
        last_ts = last if last_ts is None else max(last_ts, last)

    if not by_window or first_ts is None or last_ts is None:
        return None

    logger.info(
        "Prepared events by window: %d windows, %d total events",
        len(by_window), total_events,
    )
    return _PreparedEvents(by_window=by_window, first_ts=first_ts, last_ts=last_ts)


def _flatten_events(by_window: dict[str, list[dict]]) -> list[dict]:
    all_events: list[dict] = []
    for events in by_window.values():
        all_events.extend(events)
    all_events.sort(key=lambda e: _event_ts(e))
    return all_events


def _choose_active_window(by_window: dict[str, list[dict]], target_ts: int) -> str | None:
    """Choose the window whose most recent FullSnapshot best covers *target_ts*.

    Preference order:
    1. The window with the latest FullSnapshot (type 2) at or before *target_ts*.
       This correctly follows page navigations that create new window IDs.
    2. Among windows whose event range covers *target_ts* but have no
       FullSnapshot before it, pick the one with the most recent event.
    3. Fallback to the nearest prior window (closest ``last_ts``).
    """
    best_fs: tuple[int, str] | None = None
    range_candidates: list[tuple[int, str]] = []
    fallback: tuple[int, str] | None = None

    for wid, events in by_window.items():
        if not events:
            continue
        first_ts = _event_ts(events[0])
        last_ts = _event_ts(events[-1])

        latest_fs_ts = 0
        for ev in events:
            if _event_ts(ev) > target_ts:
                break
            if ev.get("type") == _RRWEB_TYPE_FULL_SNAPSHOT:
                latest_fs_ts = _event_ts(ev)

        if latest_fs_ts > 0:
            if best_fs is None or latest_fs_ts > best_fs[0]:
                best_fs = (latest_fs_ts, wid)
            continue

        if first_ts <= target_ts <= last_ts:
            latest_before = first_ts
            for ev in events:
                ev_ts = _event_ts(ev)
                if ev_ts > target_ts:
                    break
                latest_before = ev_ts
            range_candidates.append((latest_before, wid))
            continue

        if first_ts <= target_ts:
            distance = target_ts - last_ts
            if fallback is None or distance < fallback[0]:
                fallback = (distance, wid)

    if best_fs is not None:
        return best_fs[1]

    if range_candidates:
        range_candidates.sort(key=lambda item: item[0], reverse=True)
        return range_candidates[0][1]

    if fallback is not None:
        return fallback[1]

    return None


def _analyse_events(events: list[dict]) -> dict:
    """Return diagnostic info about event composition."""
    type_counts: dict[int, int] = {}
    type3_sources: dict[int, int] = {}
    string_data = 0
    for ev in events:
        t = ev.get("type")
        type_counts[t] = type_counts.get(t, 0) + 1
        if isinstance(ev.get("data"), str):
            string_data += 1
        if t == 3 and isinstance(ev.get("data"), dict):
            src = ev["data"].get("source")
            type3_sources[src] = type3_sources.get(src, 0) + 1
    return {
        "type_counts": type_counts,
        "type3_sources": type3_sources,
        "string_data": string_data,
    }


def _tasks_to_frames(
    tasks: list[_CaptureTask],
    screenshots: list[bytes | None],
) -> dict[int, list[CapturedFrame]]:
    """Convert a list of render-task screenshots into the per-signal frame dict."""
    result: dict[int, list[CapturedFrame]] = {}
    for task, screenshot in zip(tasks, screenshots):
        if screenshot is None:
            continue
        for signal_idx, label, relative_sec in task.assignments:
            frame = CapturedFrame(
                signal_index=signal_idx,
                offset_label=label,
                timestamp=task.target_ts,
                relative_sec=relative_sec,
                screenshot_bytes=screenshot,
            )
            result.setdefault(signal_idx, []).append(frame)
    for frames in result.values():
        frames.sort(key=lambda f: f.timestamp)
    return result


_BLANK_RETRY_FORWARD_MS = 1500
_BLANK_SAMPLE_THRESHOLD = 0.97
_POST_SNAPSHOT_SETTLE_MS = 2000


def _is_blank_frame(screenshot_bytes: bytes, threshold: float = _BLANK_SAMPLE_THRESHOLD) -> bool:
    """Return True if the screenshot is dominated by a single colour."""
    try:
        import io
        from PIL import Image

        img = Image.open(io.BytesIO(screenshot_bytes)).convert("RGB")
        w, h = img.size
        if w < 10 or h < 10:
            return True

        step_x = max(1, w // 20)
        step_y = max(1, h // 20)
        pixels: list[tuple[int, int, int]] = []
        for y in range(0, h, step_y):
            for x in range(0, w, step_x):
                pixels.append(img.getpixel((x, y)))

        if not pixels:
            return True

        from collections import Counter
        counter = Counter(pixels)
        dominant_count = counter.most_common(1)[0][1]
        return dominant_count / len(pixels) >= threshold
    except Exception:
        return False


async def _render_batch(
    page: Any,
    events_by_window: dict[str, list[dict]],
    tasks: list[_CaptureTask],
) -> list[bytes | None]:
    """Render multiple timestamps reusing the page setup across frames.

    Loads HTML and rrweb.js **once**, parses the window's events JSON into
    ``window.__allEvents`` **once** per window, then for each frame creates
    a fresh Replayer with the full event stream and seeks to the target
    timestamp via ``replayer.pause()``.

    When the target timestamp falls within a short window after a
    FullSnapshot (page navigation), a small forward-settle buffer is
    added so that post-navigation DOM mutations are included.

    If a captured frame appears blank (single dominant colour), the
    renderer retries with a forward-shifted timestamp.
    """
    results: list[bytes | None] = [None] * len(tasks)
    current_window_id: str | None = None
    failed_windows: set[str] = set()

    for idx, task in enumerate(tasks):
        window_id = _choose_active_window(events_by_window, task.target_ts)
        if not window_id:
            logger.warning("Batch: no active window for ts=%d", task.target_ts)
            continue

        if window_id in failed_windows:
            continue

        if window_id != current_window_id:
            current_window_id = window_id
            source_events = events_by_window.get(window_id) or []
            if len(source_events) < 2:
                logger.warning(
                    "Batch: window %s has < 2 events, skipping", window_id,
                )
                current_window_id = None
                failed_windows.add(window_id)
                continue

            events_json = json.dumps(source_events, separators=(",", ":"))
            if len(events_json) > 50 * 1024 * 1024:
                logger.warning(
                    "Batch: events too large for window %s (%d bytes)",
                    window_id, len(events_json),
                )
                current_window_id = None
                failed_windows.add(window_id)
                continue

            await page.set_content(_MINIMAL_HTML)
            await page.add_script_tag(path=str(_RRWEB_JS))

            try:
                ok = await page.evaluate("""(eventsJson) => {
                    window.__allEvents = JSON.parse(eventsJson);
                    if (window.__allEvents.length < 2) return 'too_few_events';
                    return 'ok';
                }""", events_json)
            except Exception:
                logger.exception(
                    "Batch: failed to parse events for window=%s", window_id,
                )
                current_window_id = None
                failed_windows.add(window_id)
                continue

            if ok != "ok":
                logger.warning(
                    "Batch: event parse returned %s for window=%s", ok, window_id,
                )
                current_window_id = None
                failed_windows.add(window_id)
                continue

            logger.info(
                "Batch: page setup for window=%s (%d events, %d bytes JSON)",
                window_id, len(source_events), len(events_json),
            )

        screenshot = await _render_and_capture(page, task.target_ts)
        if screenshot and _is_blank_frame(screenshot):
            logger.info(
                "Batch: blank frame detected at ts=%d, retrying with +%dms",
                task.target_ts, _BLANK_RETRY_FORWARD_MS,
            )
            retry = await _render_and_capture(
                page, task.target_ts + _BLANK_RETRY_FORWARD_MS,
            )
            if retry and not _is_blank_frame(retry):
                screenshot = retry

        results[idx] = screenshot

    return results


async def _render_and_capture(page: Any, target_ts: int) -> bytes | None:
    """Create an rrweb Replayer, seek to *target_ts*, and screenshot."""
    try:
        ok = await page.evaluate("""(targetTs) => {
            if (window.__allEvents.length < 2) return 'too_few_events';

            if (window.__replayer) {
                try { window.__replayer.destroy(); } catch(e) {}
            }

            const player = document.getElementById('player');
            player.innerHTML = '';

            const firstTs = window.__allEvents[0].timestamp;
            const relativeTime = Math.max(0, targetTs - firstTs);

            // Detect if targetTs is near a FullSnapshot (page transition)
            // and add a forward-settle buffer so post-nav mutations render.
            const POST_SNAPSHOT_SETTLE = 2000;
            const FORWARD_BUFFER = 1500;
            let lastFsTs = 0;
            for (let i = window.__allEvents.length - 1; i >= 0; i--) {
                if (window.__allEvents[i].type === 2
                    && window.__allEvents[i].timestamp <= targetTs) {
                    lastFsTs = window.__allEvents[i].timestamp;
                    break;
                }
            }
            let seekTime = relativeTime;
            const msSinceSnapshot = targetTs - lastFsTs;
            if (lastFsTs > 0
                && msSinceSnapshot >= 0
                && msSinceSnapshot < POST_SNAPSHOT_SETTLE) {
                seekTime = relativeTime
                    + Math.min(FORWARD_BUFFER, POST_SNAPSHOT_SETTLE - msSinceSnapshot);
            }

            window.__replayer = new rrweb.Replayer(window.__allEvents, {
                root: player,
                triggerFocus: false,
                insertStyleRules: [
                    ".ph-no-capture { mask-image: paint(mask-empty); }"
                ],
                UNSAFE_replayCanvas: true,
                mouseTail: false,
            });
            window.__replayer.pause(seekTime);
            return 'ok';
        }""", target_ts)
    except Exception:
        logger.exception("Batch: failed to render at ts=%d", target_ts)
        return None

    if ok != "ok":
        return None

    await page.wait_for_timeout(_REUSE_SETTLE_MS)

    try:
        dimensions = await page.evaluate("""() => {
            const el = document.querySelector('.replayer-wrapper');
            if (el) {
                const rect = el.getBoundingClientRect();
                return {
                    width: Math.max(Math.ceil(rect.width), el.offsetWidth, 100),
                    height: Math.max(Math.ceil(rect.height), el.offsetHeight, 100)
                };
            }
            return null;
        }""")
        if dimensions:
            await page.set_viewport_size({
                "width": dimensions["width"],
                "height": dimensions["height"],
            })
            await page.wait_for_timeout(100)
    except Exception as exc:
        logger.warning("Batch: viewport resize failed: %s", exc)

    try:
        return await page.screenshot(type="png", full_page=True)
    except Exception:
        logger.exception("Batch: screenshot failed at ts=%d", target_ts)
        return None


_BROWSER_ARGS = [
    "--disable-web-security",
    "--disable-features=IsolateOrigins,site-per-process",
    "--disable-dev-shm-usage",
    "--no-sandbox",
    "--disable-gpu",
]


async def _dispatch_render(
    events_by_window: dict[str, list[dict]],
    tasks: list[_CaptureTask],
    first_ts: int,
    viewport: tuple[int, int] = _DEFAULT_VIEWPORT,
) -> list[bytes | None]:
    """Launch a headless browser and render all tasks via ``_render_batch``."""
    if not tasks:
        return []

    try:
        from playwright.async_api import async_playwright
    except ImportError:
        logger.error("playwright is not installed")
        return [None] * len(tasks)

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, args=_BROWSER_ARGS)
        try:
            page = await browser.new_page(
                viewport={"width": viewport[0], "height": viewport[1]},
            )
            page.on(
                "pageerror",
                lambda err: logger.warning("Browser JS error: %s", err),
            )
            return await _render_batch(
                page, events_by_window, tasks,
            )
        finally:
            await browser.close()


_MAX_NAV_FRAMES = 8


async def capture_navigation_frames(
    blob_events: list[ParsedBlobEvent],
    navigation_events: list[NavigationEvent],
    viewport: tuple[int, int] = _DEFAULT_VIEWPORT,
) -> list[CapturedFrame]:
    """Capture screenshots at navigation timestamps for the zero-signals fallback.

    Takes up to ``_MAX_NAV_FRAMES`` screenshots spread across the
    session's page navigations so the LLM has visual context even when
    no heuristic signals were found.
    """
    if not navigation_events:
        return []

    prepared = _prepare_events_by_window(blob_events)
    if prepared is None:
        return []

    first_ts = prepared.first_ts

    nav_timestamps = sorted(set(n.timestamp for n in navigation_events))
    if len(nav_timestamps) > _MAX_NAV_FRAMES:
        step = len(nav_timestamps) / _MAX_NAV_FRAMES
        nav_timestamps = [nav_timestamps[int(i * step)] for i in range(_MAX_NAV_FRAMES)]

    nav_tasks = [
        _CaptureTask(
            target_ts=nav_ts,
            assignments=[(idx, f"Nav{idx + 1}", (nav_ts - first_ts) / 1000)],
        )
        for idx, nav_ts in enumerate(nav_timestamps)
    ]

    screenshots = await _dispatch_render(
        prepared.by_window, nav_tasks, first_ts, viewport,
    )

    frames_dict = _tasks_to_frames(nav_tasks, screenshots)
    frames = [f for flist in frames_dict.values() for f in flist]
    frames.sort(key=lambda f: f.timestamp)
    return frames
