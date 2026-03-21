"""Agentic session analyzer using Gemini function calling.

A separate pipeline that shares Phase 1-2 (ingestion + extraction) with the
unified pipeline but replaces heuristic detectors with an LLM agent.  The
agent reads a structured event timeline, uses tools to take targeted
screenshots for visual verification, and loops up to 3 times per session.
"""

from __future__ import annotations

import asyncio
import io
import logging
from datetime import datetime
from typing import Any
from urllib.parse import urlparse, urlunparse

from google.genai import types
from PIL import Image

from src.posthog_pipeline.models.rrweb import ParsedBlobEvent
from src.posthog_pipeline.rendering.frame_capture import (
    _CaptureTask,
    _choose_active_window,
    _dispatch_render,
    _prepare_events_by_window,
)

logger = logging.getLogger(__name__)

MAX_AGENT_TURNS = 3
MAX_SCREENSHOTS = 10

GEMINI_MODEL = "gemini-3-flash-preview"

# ---------------------------------------------------------------------------
# System prompt
# ---------------------------------------------------------------------------

AGENT_SYSTEM_PROMPT = """\
You are a senior UX analyst and bug hunter.  You receive a structured timeline
of a real user session from a web application together with console errors and
network failures.  Your job is to decide whether the session contains UX issues
worth reporting.

## Workflow

1. Read the session briefing carefully.  Look for patterns that indicate real
   user-facing problems: rage clicks, dead clicks, error states, navigation
   confusion, slow loads, failed API calls, broken elements, or form
   abandonment.
2. If you see suspicious patterns, call `take_screenshots` with the epoch_ms
   timestamps from the timeline to visually verify what the user saw.
   - You have a budget of 10 screenshots across all turns.
   - Pick timestamps strategically: before, during, and after the suspected
     issue so you can see the transition.
3. Examine the screenshots.  Only report issues you can confirm visually or
   that are clearly evidenced by the timeline data (e.g. a 500 error).
4. When done investigating, call either:
   - `report_issues` with your confirmed findings, OR
   - `report_no_issues` if nothing actionable was found.

## Rules

- Only report issues that block users or significantly degrade their
  experience.  Skip cosmetic glitches, momentary flickers, or minor delays.
- Do NOT report login redirects or normal form validation as bugs.
- Performance issues only count if the user was blocked for >10 seconds.
- Inactivity alone is not a bug.
- You MUST call a terminal tool (report_issues or report_no_issues) to
  finish.  Do not just return text.
- Be frugal with screenshots — use the minimum needed to verify or dismiss
  a suspicion.

## Issue types
rage_click, dead_click, error_state, slow_page, form_abandonment,
navigation_confusion, broken_element, api_failure, visual_glitch, silent_failure

## Severity levels
- critical: App crash, data loss, complete feature failure
- high: Repeated rage clicks, failed form submission, blocking errors
- medium: Dead clicks, slow loads, confusing navigation
- low: Minor UI glitches, single dead click, slight delays
"""

# ---------------------------------------------------------------------------
# Tool declarations
# ---------------------------------------------------------------------------

_take_screenshots_decl = types.FunctionDeclaration(
    name="take_screenshots",
    description=(
        "Render the session replay at specific timestamps and return "
        "screenshots as images.  Use to visually verify suspected UX issues.  "
        "Budget: 10 screenshots total per session.  "
        "Pass the epoch_ms values from the event timeline."
    ),
    parameters_json_schema={
        "type": "object",
        "properties": {
            "timestamps_ms": {
                "type": "array",
                "items": {"type": "integer"},
                "description": (
                    "Epoch millisecond timestamps to screenshot "
                    "(from the event timeline)."
                ),
            },
        },
        "required": ["timestamps_ms"],
    },
)

_report_issues_decl = types.FunctionDeclaration(
    name="report_issues",
    description=(
        "Report confirmed UX issues found in this session.  "
        "Only call after visually verifying with screenshots."
    ),
    parameters_json_schema={
        "type": "object",
        "properties": {
            "issues": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "type": {"type": "string"},
                        "severity": {
                            "type": "string",
                            "enum": ["critical", "high", "medium", "low"],
                        },
                        "title": {"type": "string"},
                        "description": {"type": "string"},
                        "affected_element": {"type": "string"},
                        "grouping_key": {"type": "string"},
                        "page_pattern": {"type": "string"},
                        "evidence_timestamp_ms": {"type": "integer"},
                        "user_journey": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                    },
                    "required": ["type", "severity", "title", "description"],
                },
            },
        },
        "required": ["issues"],
    },
)

_report_no_issues_decl = types.FunctionDeclaration(
    name="report_no_issues",
    description=(
        "Report that no actionable UX issues were found after investigation."
    ),
    parameters_json_schema={
        "type": "object",
        "properties": {
            "reasoning": {"type": "string"},
        },
        "required": ["reasoning"],
    },
)

AGENT_TOOLS = types.Tool(function_declarations=[
    _take_screenshots_decl,
    _report_issues_decl,
    _report_no_issues_decl,
])

# ---------------------------------------------------------------------------
# Session briefing builder
# ---------------------------------------------------------------------------


def _parse_event_ts(value: str) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None


def _format_relative_ts(ts: datetime | None, base: datetime | None) -> str:
    if ts is None or base is None:
        return "?"
    delta = max(0, (ts - base).total_seconds())
    minutes, seconds = divmod(int(delta), 60)
    return f"{minutes}:{seconds:02d}"


def _epoch_ms(ts: datetime | None) -> int:
    if ts is None:
        return 0
    return int(ts.timestamp() * 1000)


def _strip_query(url: str) -> str:
    try:
        parsed = urlparse(url)
        return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))
    except Exception:
        return url


def build_session_briefing(
    events: list[dict] | None,
    session_duration: float,
    session_start_ms: int | None,
) -> str:
    """Build the text prompt the agent receives on turn 1.

    Uses PostHog query events (pageviews, clicks, rage clicks, exceptions,
    network requests, etc.) — the same ``events`` list that
    ``SessionAnalyzer.format_events_timeline`` processes.
    """
    events = events or []
    capped = events[:100]

    pages = ", ".join([
        e.get("properties", {}).get("$current_url", "")
        for e in events if e.get("event") == "$pageview"
    ][:10]) or "Unknown"

    sections: list[str] = [
        "## Session Metadata",
        f"- Duration: {round(session_duration)}s",
        f"- Pages visited: {pages}",
    ]
    if session_start_ms:
        sections.append(
            f"- Session start: {session_start_ms}ms "
            "(use this as base to compute screenshot timestamps)"
        )

    # --- Event timeline ---
    first_ts = _parse_event_ts(capped[0].get("timestamp", "")) if capped else None
    timeline_lines: list[str] = []
    for event in capped:
        ts = _parse_event_ts(event.get("timestamp", ""))
        rel = _format_relative_ts(ts, first_ts)
        epoch = _epoch_ms(ts)
        event_type = event.get("event", event.get("type", "unknown"))
        properties = event.get("properties", {})

        if event_type == "$pageview":
            url = properties.get("$current_url", "unknown page")
            timeline_lines.append(f"[{rel} | {epoch}] PAGE VIEW: {url}")
        elif event_type == "$rageclick":
            element = properties.get(
                "$el_text", properties.get("tag_name", "unknown"),
            )
            timeline_lines.append(f"[{rel} | {epoch}] RAGE CLICK on: {element}")
        elif event_type == "$dead_click":
            element = properties.get(
                "$el_text", properties.get("tag_name", "unknown"),
            )
            timeline_lines.append(f"[{rel} | {epoch}] DEAD CLICK on: {element}")
        elif event_type == "$autocapture":
            action = properties.get("$event_type", "click")
            element = properties.get(
                "$el_text", properties.get("tag_name", ""),
            )
            if element:
                timeline_lines.append(f"[{rel} | {epoch}] {action.upper()}: {element}")
        elif event_type == "$exception":
            message = properties.get(
                "$exception_message", "Unknown error",
            )[:200]
            timeline_lines.append(f"[{rel} | {epoch}] EXCEPTION: {message}")
        elif event_type == "$web_vitals":
            name = properties.get("$web_vitals_name", "")
            value = properties.get("$web_vitals_value", "")
            timeline_lines.append(f"[{rel} | {epoch}] WEB VITAL {name}: {value}")
        else:
            timeline_lines.append(f"[{rel} | {epoch}] {event_type}")

    sections.append("\n## Event Timeline")
    sections.append(
        "\n".join(timeline_lines) if timeline_lines else "No events recorded",
    )

    # --- Console errors (capped ~20) ---
    console_errors: list[str] = []
    for event in events:
        if event.get("event") == "$exception":
            props = event.get("properties", {})
            msg = props.get("$exception_message", "")
            source = props.get("$exception_source", "")
            if msg:
                entry = f"- {msg[:200]}"
                if source:
                    entry += f" (source: {source})"
                console_errors.append(entry)

        if event.get("type") == "console" or event.get("event") == "$console_log":
            props = event.get("properties", {})
            level = props.get("level", "")
            if level in ("error", "warn"):
                payload = (
                    props.get("payload", [""])[0]
                    if isinstance(props.get("payload"), list)
                    else str(props.get("payload", ""))
                )
                console_errors.append(f"- [{level.upper()}] {payload[:200]}")

        if len(console_errors) >= 20:
            break

    sections.append("\n## Console Errors")
    sections.append("\n".join(console_errors) if console_errors else "None")

    # --- Network failures (capped ~20) ---
    network_failures: list[str] = []
    for event in events:
        props = event.get("properties", {})
        if event.get("event") in ("$network_request", "$performance_event"):
            status_code = props.get("$status_code", props.get("status", 0))
            url = props.get("$url", props.get("name", ""))
            method = props.get("$method", "GET")

            if isinstance(status_code, int) and status_code >= 400:
                short_url = _strip_query(url) if url else url
                network_failures.append(f"- {method} {short_url} -> {status_code}")

        if len(network_failures) >= 20:
            break

    sections.append("\n## Network Failures")
    sections.append("\n".join(network_failures) if network_failures else "None")

    return "\n".join(sections)


# ---------------------------------------------------------------------------
# Screenshot helper
# ---------------------------------------------------------------------------

_MAX_JPEG_WIDTH = 960
_JPEG_QUALITY = 70


def _compress_screenshot(raw: bytes) -> bytes:
    try:
        img = Image.open(io.BytesIO(raw))
        if img.width > _MAX_JPEG_WIDTH:
            ratio = _MAX_JPEG_WIDTH / img.width
            img = img.resize(
                (_MAX_JPEG_WIDTH, int(img.height * ratio)),
                Image.LANCZOS,
            )
        if img.mode in ("RGBA", "P"):
            img = img.convert("RGB")
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=_JPEG_QUALITY, optimize=True)
        return buf.getvalue()
    except Exception:
        logger.warning(
            "Screenshot compression failed, using original (%d bytes)", len(raw),
        )
        return raw


async def _capture_at_timestamps(
    blob_events: list[ParsedBlobEvent],
    timestamps_ms: list[int],
) -> list[tuple[int, bytes]]:
    """Capture screenshots at arbitrary timestamps using existing rendering."""
    prepared = _prepare_events_by_window(blob_events)
    if not prepared:
        return []

    tasks: list[_CaptureTask] = []
    for ts in timestamps_ms:
        clamped = max(prepared.first_ts, min(prepared.last_ts, ts))
        task = _CaptureTask(target_ts=clamped)
        task.assignments.append((0, "agent", 0.0))
        tasks.append(task)

    screenshots = await _dispatch_render(
        prepared.by_window, tasks, prepared.first_ts,
    )
    return [
        (tasks[i].target_ts, img)
        for i, img in enumerate(screenshots)
        if img is not None
    ]


# ---------------------------------------------------------------------------
# Agent loop
# ---------------------------------------------------------------------------

async def run_agent_analysis(
    gemini_client: Any,
    briefing: str,
    blob_events: list[ParsedBlobEvent],
    session_start_ms: int | None,
    *,
    system_prompt: str | None = None,
    session_id: str | None = None,
    product_context: str | None = None,
) -> list[dict]:
    """Run the agentic analysis loop for a single session.

    Returns a list of issue dicts (may be empty).
    """
    system = system_prompt or AGENT_SYSTEM_PROMPT
    if product_context:
        system += f"\n\n## Product Context\n{product_context}"

    contents: list[types.Content] = [
        types.Content(
            role="user",
            parts=[types.Part.from_text(text=briefing)],
        ),
    ]

    config = types.GenerateContentConfig(
        system_instruction=system,
        tools=[AGENT_TOOLS],
        automatic_function_calling=types.AutomaticFunctionCallingConfig(
            disable=True,
        ),
        temperature=0,
    )

    screenshots_used = 0

    for turn in range(MAX_AGENT_TURNS):
        logger.info(
            "Session %s: agent turn %d/%d (screenshots used: %d/%d)",
            session_id, turn + 1, MAX_AGENT_TURNS,
            screenshots_used, MAX_SCREENSHOTS,
        )

        response = await asyncio.to_thread(
            gemini_client.models.generate_content,
            model=GEMINI_MODEL,
            contents=contents,
            config=config,
        )

        if not response.candidates:
            logger.warning(
                "Session %s: agent response has no candidates on turn %d, ending loop",
                session_id, turn + 1,
            )
            break

        if not response.function_calls:
            logger.info(
                "Session %s: agent returned text on turn %d, ending loop",
                session_id, turn + 1,
            )
            break

        model_content = response.candidates[0].content
        contents.append(model_content)

        tool_parts: list[types.Part] = []
        terminal_result: list[dict] | None = None

        for fc in response.function_calls:
            if fc.name == "take_screenshots":
                timestamps = fc.args.get("timestamps_ms", [])
                remaining = MAX_SCREENSHOTS - screenshots_used
                if remaining <= 0:
                    tool_parts.append(types.Part.from_function_response(
                        name="take_screenshots",
                        response={
                            "error": "Screenshot budget exhausted",
                            "budget_remaining": 0,
                        },
                    ))
                    continue

                timestamps = timestamps[:remaining]
                logger.info(
                    "Session %s: agent requests %d screenshots at %s",
                    session_id, len(timestamps), timestamps,
                )

                frames = await _capture_at_timestamps(blob_events, timestamps)
                screenshots_used += len(frames)

                image_parts: list[types.FunctionResponsePart] = []
                labels: list[str] = []
                for ts, img_bytes in frames:
                    compressed = _compress_screenshot(img_bytes)
                    image_parts.append(
                        types.FunctionResponsePart.from_bytes(
                            data=compressed, mime_type="image/jpeg",
                        ),
                    )
                    if session_start_ms:
                        offset_s = (ts - session_start_ms) / 1000
                        labels.append(f"{offset_s:.1f}s")
                    else:
                        labels.append(f"{ts}")

                tool_parts.append(types.Part.from_function_response(
                    name="take_screenshots",
                    response={
                        "count": len(frames),
                        "budget_remaining": MAX_SCREENSHOTS - screenshots_used,
                        "labels": labels,
                    },
                    parts=image_parts,
                ))

            elif fc.name == "report_issues":
                issues = fc.args.get("issues", [])
                logger.info(
                    "Session %s: agent reported %d issues on turn %d",
                    session_id, len(issues), turn + 1,
                )
                terminal_result = issues
                tool_parts.append(types.Part.from_function_response(
                    name="report_issues",
                    response={"status": "accepted", "count": len(issues)},
                ))

            elif fc.name == "report_no_issues":
                reasoning = fc.args.get("reasoning", "")
                logger.info(
                    "Session %s: agent found no issues on turn %d (%s)",
                    session_id, turn + 1, reasoning[:120],
                )
                terminal_result = []
                tool_parts.append(types.Part.from_function_response(
                    name="report_no_issues",
                    response={"status": "accepted"},
                ))

            else:
                logger.warning(
                    "Session %s: agent called unknown tool '%s'",
                    session_id, fc.name,
                )
                tool_parts.append(types.Part.from_function_response(
                    name=fc.name,
                    response={"error": f"Unknown tool: {fc.name}"},
                ))

        contents.append(types.Content(role="tool", parts=tool_parts))

        if terminal_result is not None:
            return _filter_valid_issues(terminal_result, session_start_ms)

    logger.info(
        "Session %s: agent exhausted %d turns without terminal call",
        session_id, MAX_AGENT_TURNS,
    )
    return []


# ---------------------------------------------------------------------------
# Post-agent verification gate
# ---------------------------------------------------------------------------

_VALID_TYPES = frozenset({
    "rage_click", "dead_click", "error_state", "slow_page",
    "form_abandonment", "navigation_confusion", "broken_element",
    "api_failure", "visual_glitch", "silent_failure",
})
_VALID_SEVERITIES = frozenset({"critical", "high", "medium", "low"})


def _filter_valid_issues(
    raw_issues: list[dict],
    session_start_ms: int | None,
) -> list[dict]:
    """Drop malformed issues and normalise fields.

    Converts ``evidence_timestamp_ms`` (absolute epoch from the agent) to
    ``replay_timestamp_ms`` (relative offset from session start) so
    ``_llm_issues_to_issue_dicts`` can correctly window console/network
    entries around the bug moment.
    """
    valid: list[dict] = []
    for issue in raw_issues:
        title = (issue.get("title") or "").strip()
        if not title:
            continue

        issue_type = (issue.get("type") or "unknown").lower().strip()
        if issue_type not in _VALID_TYPES:
            issue_type = "unknown"

        severity = (issue.get("severity") or "medium").lower().strip()
        if severity not in _VALID_SEVERITIES:
            severity = "medium"

        evidence_epoch = issue.get("evidence_timestamp_ms")
        if evidence_epoch is not None and session_start_ms is not None:
            replay_ts_ms = max(0, int(evidence_epoch) - session_start_ms)
        else:
            replay_ts_ms = evidence_epoch

        valid.append({
            "type": issue_type,
            "severity": severity,
            "title": title[:500],
            "description": (issue.get("description") or "")[:2000],
            "affected_element": issue.get("affected_element"),
            "grouping_key": issue.get("grouping_key"),
            "page_pattern": issue.get("page_pattern"),
            "replay_timestamp_ms": replay_ts_ms,
            "user_journey": issue.get("user_journey", []),
        })
    return valid
