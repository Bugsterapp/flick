from __future__ import annotations

import json
import logging
from collections import Counter, defaultdict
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

    prepared = _prepare_events_by_window(blob_events)
    if prepared is None:
        return []

    try:
        from playwright.async_api import async_playwright
    except ImportError:
        logger.error("playwright is not installed — pip install playwright && playwright install chromium")
        return []

    first_ts = prepared.first_ts
    last_ts = prepared.last_ts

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

    frames: list[CapturedFrame] = []

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        try:
            page = await browser.new_page(viewport={"width": viewport[0], "height": viewport[1]})

            for task in tasks:
                screenshot = await _render_at_timestamp(
                    page, prepared.by_window, task.target_ts, first_ts,
                )
                if screenshot is None:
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

    prepared = _prepare_events_by_window(blob_events)
    if prepared is None:
        return {}

    try:
        from playwright.async_api import async_playwright
    except ImportError:
        logger.error("playwright is not installed")
        return {}

    result: dict[int, list[CapturedFrame]] = {}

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
        window_start = max(first_ts, cluster.min_ts - _CLUSTER_PADDING_MS)
        window_end = min(last_ts, cluster.max_ts + _CLUSTER_PADDING_MS)

        if window_start > window_end:
            logger.warning(
                "Cluster %d: signal_ts=%d is outside rrweb range "
                "[%d, %d] (offset=%dms), skipping",
                cluster_idx, cluster.min_ts, first_ts, last_ts,
                cluster.min_ts - first_ts,
            )
            continue

        logger.info(
            "Cluster %d: signal_ts=%d, offset_from_first=%dms (%.1fs), "
            "window=[%d, %d]",
            cluster_idx, cluster.min_ts,
            cluster.min_ts - first_ts,
            (cluster.min_ts - first_ts) / 1000,
            window_start, window_end,
        )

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

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        try:
            page = await browser.new_page(
                viewport={"width": viewport[0], "height": viewport[1]},
            )

            page.on("pageerror", lambda err: logger.warning(
                "Browser JS error: %s", err,
            ))

            for task in deduped_tasks:
                offset = max(0, task.target_ts - first_ts)

                logger.info(
                    "Rendering task: target_ts=%d, offset=%dms (%.1fs), labels=%s",
                    task.target_ts, offset, offset / 1000,
                    [a[1] for a in task.assignments],
                )

                screenshot = await _render_at_timestamp(
                    page, prepared.by_window, task.target_ts, first_ts,
                )
                if screenshot is None:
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

    discarded = sum(len(v) for v in by_window.values()) - len(events)
    type_counts = Counter(ev.get("type") for ev in events)
    logger.info(
        "Prepared events: %d windows, primary=%s (%d events, %d discarded). "
        "By type: %s",
        len(by_window), primary_wid, len(events), discarded,
        dict(type_counts),
    )

    events.sort(key=lambda e: _event_ts(e))
    return events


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
    """Choose the window active at target time; fallback to nearest prior one."""
    candidates: list[tuple[int, str]] = []
    fallback: tuple[int, str] | None = None

    for wid, events in by_window.items():
        if not events:
            continue
        first_ts = _event_ts(events[0])
        last_ts = _event_ts(events[-1])

        if first_ts <= target_ts <= last_ts:
            latest_before = first_ts
            for ev in events:
                ev_ts = _event_ts(ev)
                if ev_ts > target_ts:
                    break
                latest_before = ev_ts
            candidates.append((latest_before, wid))
            continue

        if first_ts <= target_ts:
            distance = target_ts - last_ts
            if fallback is None or distance < fallback[0]:
                fallback = (distance, wid)

    if candidates:
        candidates.sort(key=lambda item: item[0], reverse=True)
        return candidates[0][1]

    if fallback is not None:
        return fallback[1]

    return None


def _trim_events_to_timestamp(
    events: list[dict], target_ts: int,
) -> list[dict]:
    """Return the minimal set of events needed to render the DOM at *target_ts*.

    Strategy:
    - nearest Meta (type=4) at or before the chosen FullSnapshot
    - latest FullSnapshot (type=2) at or before target_ts
    - all IncrementalSnapshot (type=3) from FullSnapshot through target_ts
    """
    last_fs_idx: int | None = None
    for i, ev in enumerate(events):
        if ev.get("type") == _RRWEB_TYPE_FULL_SNAPSHOT and _event_ts(ev) <= target_ts:
            last_fs_idx = i

    if last_fs_idx is None:
        return []

    meta_idx: int | None = None
    for i in range(last_fs_idx, -1, -1):
        if events[i].get("type") == _RRWEB_TYPE_META:
            meta_idx = i
            break

    if meta_idx is None:
        return []

    trimmed: list[dict] = [events[meta_idx], events[last_fs_idx]]
    for ev in events[last_fs_idx + 1:]:
        if _event_ts(ev) > target_ts:
            break
        if ev.get("type") == _RRWEB_TYPE_INCREMENTAL:
            trimmed.append(ev)

    return trimmed


async def _render_at_timestamp(
    page: Any,
    events_by_window: dict[str, list[dict]],
    target_ts: int,
    first_ts: int,
) -> bytes | None:
    """Create a fresh Replayer with events trimmed to *target_ts*, play to
    the end at max speed, and return a PNG screenshot of the result."""

    await page.set_content(_MINIMAL_HTML)
    await page.add_script_tag(path=str(_RRWEB_JS))

    window_id = _choose_active_window(events_by_window, target_ts)
    if not window_id:
        logger.warning("No active window found for ts=%d", target_ts)
        return None

    source_events = events_by_window.get(window_id) or []
    trimmed_events = _trim_events_to_timestamp(source_events, target_ts)
    if len(trimmed_events) < 2:
        logger.warning(
            "Invalid rrweb chain for ts=%d in window=%s (events=%d)",
            target_ts, window_id, len(trimmed_events),
        )
        return None

    trimmed_json = json.dumps(trimmed_events, separators=(",", ":"))
    if len(trimmed_json) > _MAX_EVENTS_INLINE_BYTES:
        logger.warning(
            "Trimmed event payload too large for ts=%d in window=%s (%d bytes)",
            target_ts, window_id, len(trimmed_json),
        )
        return None

    replay_span_ms = max(
        0,
        _event_ts(trimmed_events[-1], target_ts) - _event_ts(trimmed_events[0], target_ts),
    )
    replay_timeout_ms = min(60_000, max(5_000, int(replay_span_ms / 4) + 5_000))

    offset = max(0, target_ts - first_ts)

    try:
        ok = await page.evaluate("""(args) => {
            const { eventsJson } = args;
            const trimmed = JSON.parse(eventsJson);
            if (trimmed.length < 2) return 'too_few_events';

            window.__replayDone = false;
            const replayer = new rrweb.Replayer(trimmed, {
                root: document.getElementById('player'),
                skipInactive: true,
                speed: 16,
            });
            replayer.on('finish', () => { window.__replayDone = true; });
            replayer.play();
            return 'ok';
        }""", {"eventsJson": trimmed_json})
    except Exception:
        logger.exception("Failed to create Replayer for ts=%d window=%s", target_ts, window_id)
        return None

    if ok != "ok":
        logger.warning(
            "Render setup returned %s for ts=%d window=%s (offset=%d)",
            ok, target_ts, window_id, offset,
        )
        return None

    try:
        await page.wait_for_function(
            "window.__replayDone === true",
            timeout=replay_timeout_ms,
        )
    except Exception:
        logger.warning(
            "Replay did not finish within timeout for ts=%d window=%s (offset=%dms)",
            target_ts, window_id, offset,
        )
        return None

    await page.wait_for_timeout(_PAUSE_SETTLE_MS)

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
    await page.wait_for_timeout(200)

    try:
        iframe_el = await page.query_selector("#player iframe")
        if iframe_el:
            return await iframe_el.screenshot(type="png")
        return await page.screenshot(type="png")
    except Exception:
        logger.exception("Failed to screenshot at ts=%d (offset=%d)", target_ts, offset)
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

    try:
        from playwright.async_api import async_playwright
    except ImportError:
        logger.error("playwright is not installed")
        return []

    first_ts = prepared.first_ts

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

            for idx, nav_ts in enumerate(nav_timestamps):
                screenshot = await _render_at_timestamp(
                    page, prepared.by_window, nav_ts, first_ts,
                )
                if screenshot is None:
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
