from __future__ import annotations

import json
import logging
import tempfile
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
_PAUSE_SETTLE_MS = 500
_MAX_EVENTS_INLINE_BYTES = 5 * 1024 * 1024

_MINIMAL_HTML = """\
<!DOCTYPE html>
<html><head>
<style>
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body { background: #fff; overflow: hidden; }
  #player { width: 100vw; height: 100vh; position: relative; }
  #player iframe { width: 100% !important; height: 100% !important; }
  .replayer-wrapper { transform-origin: top left; }
  iframe { border: none; }
</style>
</head><body><div id="player"></div></body></html>
"""

_RRWEB_TYPE_FULL_SNAPSHOT = 2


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


def _build_global_capture_tasks(
    tier_findings: list[tuple[int, Finding]],
    first_ts: int,
    last_ts: int,
    radius_ms: int,
    step_ms: int,
) -> list[_CaptureTask]:
    """Collect capture plans from all signals, deduplicate by timestamp."""
    raw: list[tuple[int, int, str, float]] = []

    for signal_idx, finding in tier_findings:
        plan = _build_capture_plan(
            finding, first_ts, last_ts,
            radius_ms=radius_ms, step_ms=step_ms,
        )
        for label, target_ts in plan:
            relative_sec = (target_ts - finding.timestamp) / 1000
            raw.append((target_ts, signal_idx, label, relative_sec))

    raw.sort(key=lambda x: x[0])

    tasks: list[_CaptureTask] = []
    for target_ts, signal_idx, label, relative_sec in raw:
        if tasks and abs(target_ts - tasks[-1].target_ts) < _DEDUP_THRESHOLD_MS:
            tasks[-1].assignments.append((signal_idx, label, relative_sec))
        else:
            tasks.append(_CaptureTask(
                target_ts=target_ts,
                assignments=[(signal_idx, label, relative_sec)],
            ))

    return tasks


async def capture_frames(
    blob_events: list[ParsedBlobEvent],
    findings: list[Finding],
    viewport: tuple[int, int] = _DEFAULT_VIEWPORT,
    capture_radius_ms: int = _CAPTURE_RADIUS_MS,
    capture_step_ms: int = _CAPTURE_STEP_MS,
) -> list[CapturedFrame]:
    tier_findings = [(i, f) for i, f in enumerate(findings)]
    if not tier_findings:
        return []

    raw_events = _prepare_events(blob_events)
    if not raw_events:
        return []

    try:
        from playwright.async_api import async_playwright
    except ImportError:
        logger.error("playwright is not installed — pip install playwright && playwright install chromium")
        return []

    frames: list[CapturedFrame] = []

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        try:
            page = await browser.new_page(viewport={"width": viewport[0], "height": viewport[1]})
            first_ts = await _init_replayer(page, raw_events)
            if first_ts is None:
                return []

            last_ts = raw_events[-1].get("timestamp", first_ts)

            tasks = _build_global_capture_tasks(
                tier_findings, first_ts, last_ts,
                radius_ms=capture_radius_ms,
                step_ms=capture_step_ms,
            )

            logger.info(
                "Capture dedup: %d signals produced %d unique render tasks "
                "(from %d total assignments)",
                len(tier_findings), len(tasks),
                sum(len(t.assignments) for t in tasks),
            )

            for task in tasks:
                offset = max(0, task.target_ts - first_ts)

                result = await page.evaluate(f"""(() => {{
                    try {{ window.__replayer.pause({offset}); return true; }}
                    catch (e) {{ return e.message; }}
                }})()""")

                if result is not True:
                    logger.warning(
                        "Replayer.pause failed at ts=%d (offset=%d): %s",
                        task.target_ts, offset, result,
                    )
                    continue

                await page.evaluate("""() => {
                    const iframe = document.querySelector('#player iframe');
                    if (iframe) {
                        iframe.style.width = '100vw';
                        iframe.style.height = '100vh';
                        iframe.style.position = 'fixed';
                        iframe.style.top = '0';
                        iframe.style.left = '0';
                        iframe.style.zIndex = '9999';
                    }
                }""")
                await page.wait_for_timeout(_PAUSE_SETTLE_MS)

                try:
                    iframe_el = await page.query_selector("#player iframe")
                    if iframe_el:
                        screenshot = await iframe_el.screenshot(type="png")
                    else:
                        screenshot = await page.screenshot(type="png")
                except Exception:
                    logger.exception(
                        "Failed to screenshot at ts=%d (offset=%d)",
                        task.target_ts, offset,
                    )
                    continue

                for signal_idx, label, relative_sec in task.assignments:
                    frames.append(
                        CapturedFrame(
                            signal_index=signal_idx,
                            offset_label=label,
                            timestamp=task.target_ts,
                            relative_sec=relative_sec,
                            screenshot_bytes=screenshot,
                        )
                    )
        finally:
            await browser.close()

    return frames


_CLUSTER_PADDING_MS = 3000
_CLUSTER_STEP_MS = 2000
_MAX_CLUSTER_FRAMES = 8


async def capture_cluster_frames(
    blob_events: list[ParsedBlobEvent],
    clusters: list[SignalCluster],
    viewport: tuple[int, int] = _DEFAULT_VIEWPORT,
) -> dict[int, list[CapturedFrame]]:
    """Capture screenshots for each cluster's time window.

    Returns a dict mapping cluster index to its list of captured frames.
    Each cluster gets screenshots spanning [min_ts - 3s, max_ts + 3s]
    at 2-second intervals.
    """
    if not clusters:
        return {}

    raw_events = _prepare_events(blob_events)
    if not raw_events:
        return {}

    try:
        from playwright.async_api import async_playwright
    except ImportError:
        logger.error("playwright is not installed")
        return {}

    result: dict[int, list[CapturedFrame]] = {}

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        try:
            page = await browser.new_page(
                viewport={"width": viewport[0], "height": viewport[1]},
            )
            first_ts = await _init_replayer(page, raw_events)
            if first_ts is None:
                return {}

            last_ts = raw_events[-1].get("timestamp", first_ts)

            all_tasks: list[tuple[int, int, str, float]] = []

            for cluster_idx, cluster in enumerate(clusters):
                window_start = max(first_ts, cluster.min_ts - _CLUSTER_PADDING_MS)
                window_end = min(last_ts, cluster.max_ts + _CLUSTER_PADDING_MS)

                capture_timestamps: list[int] = []
                ts = window_start
                while ts <= window_end:
                    capture_timestamps.append(ts)
                    ts += _CLUSTER_STEP_MS

                if not capture_timestamps or capture_timestamps[-1] < window_end:
                    capture_timestamps.append(window_end)

                if len(capture_timestamps) > _MAX_CLUSTER_FRAMES:
                    step = len(capture_timestamps) / _MAX_CLUSTER_FRAMES
                    capture_timestamps = [
                        capture_timestamps[int(i * step)]
                        for i in range(_MAX_CLUSTER_FRAMES)
                    ]

                for cap_ts in capture_timestamps:
                    relative_sec = (cap_ts - cluster.min_ts) / 1000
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

            for task in deduped_tasks:
                offset = max(0, task.target_ts - first_ts)

                eval_result = await page.evaluate(f"""(() => {{
                    try {{ window.__replayer.pause({offset}); return true; }}
                    catch (e) {{ return e.message; }}
                }})()""")

                if eval_result is not True:
                    logger.warning(
                        "Replayer.pause failed at ts=%d (offset=%d): %s",
                        task.target_ts, offset, eval_result,
                    )
                    continue

                await page.evaluate("""() => {
                    const iframe = document.querySelector('#player iframe');
                    if (iframe) {
                        iframe.style.width = '100vw';
                        iframe.style.height = '100vh';
                        iframe.style.position = 'fixed';
                        iframe.style.top = '0';
                        iframe.style.left = '0';
                        iframe.style.zIndex = '9999';
                    }
                }""")
                await page.wait_for_timeout(_PAUSE_SETTLE_MS)

                try:
                    iframe_el = await page.query_selector("#player iframe")
                    if iframe_el:
                        screenshot = await iframe_el.screenshot(type="png")
                    else:
                        screenshot = await page.screenshot(type="png")
                except Exception:
                    logger.exception(
                        "Failed to screenshot at ts=%d (offset=%d)",
                        task.target_ts, offset,
                    )
                    continue

                for cluster_idx, label, relative_sec in task.assignments:
                    frame = CapturedFrame(
                        signal_index=cluster_idx,
                        offset_label=label,
                        timestamp=task.target_ts,
                        relative_sec=relative_sec,
                        screenshot_bytes=screenshot,
                    )
                    result.setdefault(cluster_idx, []).append(frame)
        finally:
            await browser.close()

    for frames in result.values():
        frames.sort(key=lambda f: f.timestamp)

    return result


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


def _prepare_events(blob_events: list[ParsedBlobEvent]) -> list[dict]:
    if not blob_events:
        return []

    by_window: dict[str, list[dict]] = defaultdict(list)
    for ev in blob_events:
        by_window[ev.window_id].append(ev.rrweb_event)

    primary_wid = max(by_window, key=lambda w: len(by_window[w]))
    events = by_window[primary_wid]

    logger.info(
        "Prepared events: %d windows, primary=%s (%d events, %d discarded)",
        len(by_window), primary_wid, len(events),
        sum(len(v) for v in by_window.values()) - len(events),
    )

    seen: set[tuple] = set()
    deduped: list[dict] = []
    for ev in events:
        key = (ev.get("type"), ev.get("timestamp"))
        if key not in seen:
            seen.add(key)
            deduped.append(ev)

    deduped.sort(key=lambda e: e.get("timestamp", 0))
    return deduped


async def _init_replayer(page: Any, events: list[dict]) -> int | None:
    await page.set_content(_MINIMAL_HTML)
    await page.add_script_tag(path=str(_RRWEB_JS))

    events_json = json.dumps(events, separators=(",", ":"))

    if len(events_json.encode()) > _MAX_EVENTS_INLINE_BYTES:
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False, mode="w") as f:
            f.write(events_json)
            tmp_path = f.name
        events_json = Path(tmp_path).read_text()

    try:
        first_ts = await page.evaluate("""(eventsJson) => {
            const events = JSON.parse(eventsJson);
            if (!events.length) return null;

            function sanitizeNode(node) {
                if (!node || typeof node !== 'object') return null;
                if (Array.isArray(node.childNodes)) {
                    node.childNodes = node.childNodes
                        .filter(c => c != null && typeof c === 'object')
                        .map(c => sanitizeNode(c))
                        .filter(Boolean);
                }
                return node;
            }

            for (const ev of events) {
                if (ev.type === 2 && ev.data && ev.data.node) {
                    sanitizeNode(ev.data.node);
                }
            }

            window.__replayer = new rrweb.Replayer(events, {
                root: document.getElementById('player'),
                skipInactive: true,
            });
            window.__replayer.pause(0);
            return events[0].timestamp;
        }""", events_json)
    except Exception:
        logger.exception("Failed to initialize rrweb Replayer")
        return None

    if first_ts is None:
        logger.warning("No events to replay")

    return first_ts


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

    raw_events = _prepare_events(blob_events)
    if not raw_events:
        return []

    try:
        from playwright.async_api import async_playwright
    except ImportError:
        logger.error("playwright is not installed")
        return []

    nav_timestamps = sorted(set(n.timestamp for n in navigation_events))
    if len(nav_timestamps) > _MAX_NAV_FRAMES:
        step = len(nav_timestamps) / _MAX_NAV_FRAMES
        nav_timestamps = [nav_timestamps[int(i * step)] for i in range(_MAX_NAV_FRAMES)]

    frames: list[CapturedFrame] = []

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        try:
            page = await browser.new_page(
                viewport={"width": viewport[0], "height": viewport[1]},
            )
            first_ts = await _init_replayer(page, raw_events)
            if first_ts is None:
                return []

            for idx, nav_ts in enumerate(nav_timestamps):
                offset = max(0, nav_ts - first_ts)

                result = await page.evaluate(f"""(() => {{
                    try {{ window.__replayer.pause({offset}); return true; }}
                    catch (e) {{ return e.message; }}
                }})()""")

                if result is not True:
                    continue

                await page.evaluate("""() => {
                    const iframe = document.querySelector('#player iframe');
                    if (iframe) {
                        iframe.style.width = '100vw';
                        iframe.style.height = '100vh';
                        iframe.style.position = 'fixed';
                        iframe.style.top = '0';
                        iframe.style.left = '0';
                        iframe.style.zIndex = '9999';
                    }
                }""")
                await page.wait_for_timeout(_PAUSE_SETTLE_MS)

                try:
                    iframe_el = await page.query_selector("#player iframe")
                    if iframe_el:
                        screenshot = await iframe_el.screenshot(type="png")
                    else:
                        screenshot = await page.screenshot(type="png")
                except Exception:
                    logger.exception("Failed nav screenshot at ts=%d", nav_ts)
                    continue

                relative_sec = (nav_ts - first_ts) / 1000
                frames.append(CapturedFrame(
                    signal_index=idx,
                    offset_label=f"Nav{idx + 1}",
                    timestamp=nav_ts,
                    relative_sec=relative_sec,
                    screenshot_bytes=screenshot,
                ))
        finally:
            await browser.close()

    return frames
