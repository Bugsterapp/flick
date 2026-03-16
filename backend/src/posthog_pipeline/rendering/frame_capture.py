from __future__ import annotations

import json
import logging
import tempfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.posthog_pipeline.detection.models import Finding
from src.posthog_pipeline.models.rrweb import ParsedBlobEvent

logger = logging.getLogger(__name__)

_RRWEB_JS = Path(__file__).parent / "static" / "rrweb.umd.cjs.js"

_FRAME_OFFSETS = [
    ("context", -3000),
    ("before", -1000),
    ("at", 0),
    ("after", 2000),
]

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
    offset_label: str
    timestamp: int
    screenshot_bytes: bytes


async def capture_frames(
    blob_events: list[ParsedBlobEvent],
    findings: list[Finding],
    viewport: tuple[int, int] = _DEFAULT_VIEWPORT,
) -> list[CapturedFrame]:
    tier_findings = [
        (i, f) for i, f in enumerate(findings)
        if f.confidence_tier is not None and f.confidence_tier >= 2
    ]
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

            for signal_idx, finding in tier_findings:
                for label, offset_ms in _FRAME_OFFSETS:
                    target_ts = finding.timestamp + offset_ms
                    offset = max(0, target_ts - first_ts)

                    result = await page.evaluate(f"""(() => {{
                        try {{ window.__replayer.pause({offset}); return true; }}
                        catch (e) {{ return e.message; }}
                    }})()""")

                    if result is not True:
                        logger.warning(
                            "Replayer.pause failed for signal %d at %s (offset=%d): %s",
                            signal_idx, label, offset, result,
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
                        frames.append(
                            CapturedFrame(
                                signal_index=signal_idx,
                                offset_label=label,
                                timestamp=target_ts,
                                screenshot_bytes=screenshot,
                            )
                        )
                    except Exception:
                        logger.exception(
                            "Failed to screenshot for signal %d at %s (offset=%d)",
                            signal_idx, label, offset,
                        )
        finally:
            await browser.close()

    return frames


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
