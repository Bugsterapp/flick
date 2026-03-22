"""Step 2 — LLM Epoch Selection.

Sends structured session data (user events, console logs, network requests,
metadata) to an LLM that identifies up to 3 moments most likely to contain
a UX issue worth analyzing on video.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import urlparse, urlunparse

from src.posthog_pipeline.extraction.models import ConsoleEntry, NetworkRequest, SessionStreams

logger = logging.getLogger(__name__)

MAX_EPOCHS = 3
MAX_TIMELINE_EVENTS = 150
MAX_CONSOLE_ENTRIES = 30
MAX_NETWORK_ENTRIES = 40


@dataclass(slots=True)
class Epoch:
    replay_timestamp_ms: int
    reason: str
    suspected_issue: str


EPOCH_SELECTION_SYSTEM_PROMPT = """\
You are a senior QA engineer analyzing a user session replay from a web application.
You receive a structured timeline of user events, console logs, and network requests.

Your task: identify up to 3 specific moments in the session that are MOST LIKELY
to contain a real UX issue worth investigating on video.

## What to look for (mapped to issue categories)
- BROKEN_FLOW signals: HTTP errors (4xx/5xx), clicks producing no response, form submissions with no server response, redirect loops, console exceptions during interactions
- UX_CONFUSION signals: clicks on non-interactive elements, ping-pong navigation (A→B→A→B), excessive time on a simple step, repeated form field edits
- PERFORMANCE_BLOCK signals: API responses >5s, visible spinners >8s, user abandoning during loading states
- SILENT_FAILURE signals: action completed but expected state change did not happen, values unchanged after an action
- ABANDONED_JOURNEY signals: user enters a multi-step flow and exits before completion, session ends mid-flow
- REPEATED_FRICTION signals: rage clicks (3+ rapid clicks), multiple corrections on same input, extensive scrolling to find an element

## Rules
- Return UP TO 3 epochs. If the session looks normal, return 0.
- Each epoch must have a `replay_timestamp_ms` (milliseconds from session start).
- Quality over quantity: only flag moments you are genuinely suspicious about.
- Do NOT flag normal login flows, expected redirects, or routine navigation.
- Space epochs apart — avoid flagging the same incident multiple times.

## Output format
Return a JSON object with a single key "epochs" containing an array:
```json
{
  "epochs": [
    {
      "replay_timestamp_ms": 45000,
      "reason": "Rage click detected on submit button followed by a 500 error",
      "suspected_issue": "Form submission failure"
    }
  ]
}
```
If nothing suspicious is found, return: {"epochs": []}
"""


def _parse_event_ts(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(value / 1000)
        except (OSError, ValueError, OverflowError):
            return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None


def _epoch_ms(ts: datetime | None) -> int | None:
    if ts is None:
        return None
    return int(ts.timestamp() * 1000)


def _relative_ms(ts: datetime | None, base_ms: int | None) -> int | None:
    if ts is None or base_ms is None:
        return None
    abs_ms = _epoch_ms(ts)
    if abs_ms is None:
        return None
    return max(0, abs_ms - base_ms)


def _format_time(ms: int) -> str:
    total_secs = ms // 1000
    minutes, secs = divmod(total_secs, 60)
    return f"{minutes}:{secs:02d}"


def _strip_query(url: str) -> str:
    try:
        parsed = urlparse(url)
        return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))
    except Exception:
        return url


def build_epoch_selection_prompt(
    events: list[dict[str, Any]] | None,
    streams: SessionStreams,
    session_duration: float,
    session_start_ms: int | None,
) -> str:
    """Build a structured prompt with session data for epoch selection."""
    events = events or []
    capped_events = events[:MAX_TIMELINE_EVENTS]

    pages = ", ".join([
        _strip_query(e.get("properties", {}).get("$current_url", ""))
        for e in events if e.get("event") == "$pageview"
    ][:10]) or "Unknown"

    sections: list[str] = [
        "## Session Metadata",
        f"- Duration: {round(session_duration)}s",
        f"- Pages visited: {pages}",
    ]

    # Event timeline
    timeline_lines: list[str] = []
    for event in capped_events:
        ts = _parse_event_ts(event.get("timestamp", ""))
        rel = _relative_ms(ts, session_start_ms)
        rel_label = _format_time(rel) if rel is not None else "?"
        rel_ms = rel if rel is not None else 0

        event_type = event.get("event", event.get("type", "unknown"))
        properties = event.get("properties", {})

        if event_type == "$pageview":
            url = _strip_query(properties.get("$current_url", "unknown"))
            timeline_lines.append(
                f"[{rel_label} | {rel_ms}ms] PAGE VIEW: {url}"
            )
        elif event_type == "$rageclick":
            element = properties.get("$el_text", properties.get("tag_name", "unknown"))
            timeline_lines.append(
                f"[{rel_label} | {rel_ms}ms] RAGE CLICK on: {element}"
            )
        elif event_type == "$dead_click":
            element = properties.get("$el_text", properties.get("tag_name", "unknown"))
            timeline_lines.append(
                f"[{rel_label} | {rel_ms}ms] DEAD CLICK on: {element}"
            )
        elif event_type == "$autocapture":
            action = properties.get("$event_type", "click")
            element = properties.get("$el_text", properties.get("tag_name", ""))
            if element:
                timeline_lines.append(
                    f"[{rel_label} | {rel_ms}ms] {action.upper()}: {element}"
                )
        elif event_type == "$exception":
            message = (properties.get("$exception_message", "Unknown error"))[:200]
            timeline_lines.append(
                f"[{rel_label} | {rel_ms}ms] EXCEPTION: {message}"
            )
        elif event_type in ("$console_log",):
            level = properties.get("level", "log")
            if level in ("error", "warn"):
                payload = properties.get("payload", "")
                if isinstance(payload, list):
                    msg = " ".join(str(p) for p in payload if p is not None)[:150]
                else:
                    msg = str(payload)[:150] if payload else ""
                if msg:
                    timeline_lines.append(
                        f"[{rel_label} | {rel_ms}ms] CONSOLE {level.upper()}: {msg}"
                    )
        elif event_type == "$web_vitals":
            name = properties.get("$web_vitals_name", "")
            value = properties.get("$web_vitals_value", "")
            timeline_lines.append(
                f"[{rel_label} | {rel_ms}ms] WEB VITAL {name}: {value}"
            )
        elif not event_type.startswith("$"):
            timeline_lines.append(f"[{rel_label} | {rel_ms}ms] {event_type}")

    sections.append("\n## Event Timeline")
    sections.append(
        "\n".join(timeline_lines) if timeline_lines else "No events recorded"
    )

    # Console errors from extracted streams
    if streams.console:
        error_entries = [
            e for e in streams.console if e.level in ("error", "warn")
        ][:MAX_CONSOLE_ENTRIES]
        if error_entries:
            console_lines: list[str] = []
            for entry in error_entries:
                rel = entry.timestamp - (session_start_ms or 0) if session_start_ms else entry.timestamp
                rel = max(0, rel)
                console_lines.append(
                    f"[{_format_time(rel)} | {rel}ms] [{entry.level.upper()}] {entry.message[:200]}"
                )
            sections.append("\n## Console Errors")
            sections.append("\n".join(console_lines))

    # Network failures from extracted streams
    if streams.network:
        failures = [
            r for r in streams.network
            if (r.status and r.status >= 400) or (r.duration_ms and r.duration_ms > 10000)
        ][:MAX_NETWORK_ENTRIES]
        if failures:
            net_lines: list[str] = []
            for req in failures:
                rel = req.timestamp - (session_start_ms or 0) if session_start_ms else req.timestamp
                rel = max(0, rel)
                dur = f" ({req.duration_ms:.0f}ms)" if req.duration_ms else ""
                net_lines.append(
                    f"[{_format_time(rel)} | {rel}ms] {req.method} {_strip_query(req.url)} "
                    f"→ {req.status or '?'}{dur}"
                )
            sections.append("\n## Network Failures / Slow Requests")
            sections.append("\n".join(net_lines))

    return "\n\n".join(sections)


async def select_epochs(
    events: list[dict[str, Any]] | None,
    streams: SessionStreams,
    session_duration: float,
    session_start_ms: int | None,
    llm_client: Any,
) -> list[Epoch]:
    """Use an LLM to select up to 3 epochs from the session data.

    Returns an empty list if the LLM finds nothing suspicious.
    """
    prompt = build_epoch_selection_prompt(
        events=events,
        streams=streams,
        session_duration=session_duration,
        session_start_ms=session_start_ms,
    )

    logger.info(
        "Epoch selection: sending %d chars to LLM (session_duration=%.0fs)",
        len(prompt), session_duration,
    )

    response = await llm_client.generate(
        prompt,
        system=EPOCH_SELECTION_SYSTEM_PROMPT,
    )

    try:
        cleaned = response.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.split("\n", 1)[-1].rsplit("```", 1)[0]
        data = json.loads(cleaned)
    except (json.JSONDecodeError, ValueError) as e:
        logger.warning("Epoch selection: failed to parse LLM response: %s", e)
        return []

    raw_epochs = data.get("epochs", [])
    if not isinstance(raw_epochs, list):
        logger.warning("Epoch selection: 'epochs' is not a list")
        return []

    epochs: list[Epoch] = []
    session_duration_ms = int(session_duration * 1000)
    for item in raw_epochs[:MAX_EPOCHS]:
        ts = item.get("replay_timestamp_ms")
        if not isinstance(ts, (int, float)):
            continue
        ts = int(ts)
        if ts < 0 or ts > session_duration_ms:
            logger.warning(
                "Epoch selection: skipping out-of-range timestamp %d (session duration %dms)",
                ts, session_duration_ms,
            )
            continue
        epochs.append(Epoch(
            replay_timestamp_ms=ts,
            reason=str(item.get("reason", "")),
            suspected_issue=str(item.get("suspected_issue", "")),
        ))

    logger.info("Epoch selection: LLM selected %d epochs", len(epochs))
    for i, ep in enumerate(epochs):
        logger.info(
            "  Epoch %d: %s (%dms) — %s",
            i + 1, _format_time(ep.replay_timestamp_ms),
            ep.replay_timestamp_ms, ep.reason[:80],
        )

    return epochs
