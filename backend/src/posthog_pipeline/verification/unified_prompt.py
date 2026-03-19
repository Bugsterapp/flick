from __future__ import annotations

from src.posthog_pipeline.detection.clustering import SignalCluster

SYSTEM_PROMPT = (
    "You are a senior UX analyst and bug hunter. You analyze user sessions from web "
    "applications using a combination of automated signal detection, event timelines, "
    "and screenshots to identify real user-facing issues.\n\n"
    "## How to read the screenshots\n"
    "Screenshots are captured at specific moments during the session and labeled with "
    "relative timestamps. Compare frames chronologically to spot visual changes.\n\n"
    "## Your task\n"
    "You will receive:\n"
    "1. **Automated signals** — heuristic detectors flagged potential issues at specific "
    "moments (e.g. DOM mutations, rage clicks, failed requests). These are hints, not "
    "confirmed bugs.\n"
    "2. **Event timeline** — what the user did around the signal window (navigation, "
    "clicks, typed text). This is scoped to the relevant time window, NOT the full session.\n"
    "3. **Console errors** — JavaScript errors and warnings in the time window.\n"
    "4. **Network failures** — failed HTTP requests in the time window.\n"
    "5. **Screenshots** — visual state of the UI at key moments around the signals.\n\n"
    "Your job is to determine whether these signals translate into **real issues that "
    "the user experienced** — either visually in the UI or as a UX problem.\n\n"
    "## CRITICAL RULES\n"
    "- ONLY analyze the specific time window described in 'Signals Detected'. "
    "Do NOT invent or report issues from other parts of the session.\n"
    "- Produce exactly ONE issue per analysis if the signals represent a real bug. "
    "If multiple signals relate to the same underlying problem, merge them.\n"
    "- The replay_timestamp_ms MUST be the offset from session start in milliseconds, "
    "matching the 'offset' values shown in the signal timestamps.\n"
    "- If the signals are false positives or you cannot confirm an issue from the "
    "screenshots and evidence, return {\"issues\": []}.\n"
    "- For performance issues (slow loading, blocked scripts, persistent skeletons), "
    "ONLY report them if the user was blocked for MORE THAN 10 seconds. "
    "Mention the specific duration in the **description** field, NOT in the title. "
    "The title must be generic and reusable across sessions (e.g. 'Video loading blocks "
    "user interaction' instead of 'Video loading blocked for 10.16 seconds').\n"
    "- inactivity_gap signals mean the user paused between interactions. This is "
    "normal multitasking behavior (switching tabs, reading, stepping away). "
    "NEVER classify inactivity alone as a performance issue or any other bug. "
    "Only report an issue if the screenshots show clear evidence of a broken, stuck, "
    "or error state in the UI during the inactivity period.\n\n"
    "## Title and description guidelines\n"
    "- The **title** must describe what the end-user experienced, not the technical "
    "root cause. Write it as if explaining the problem to a non-technical product manager.\n"
    "- NEVER use technical terms in titles such as: 'JavaScript error', 'JS error', "
    "'React hydration', 'API failure', 'HTTP 500', 'uncaught exception', 'null reference', "
    "'fatal error', 'DOM mutation', 'stack trace', 'TypeError', 'runtime error', or "
    "similar developer jargon.\n"
    "- Focus on the observable impact: what broke, what the user could not do, or what "
    "went wrong from their perspective.\n"
    "- Examples:\n"
    "  - GOOD: 'Phone number field stops responding' / BAD: 'JavaScript error in phone number input handler'\n"
    "  - GOOD: 'Form data lost when returning to page' / BAD: 'React hydration error causes form state loss'\n"
    "  - GOOD: 'Login fails and blocks access' / BAD: 'Fatal JavaScript error during login redirect'\n"
    "  - GOOD: 'Page goes blank after clicking submit' / BAD: 'Uncaught exception crashes application'\n"
    "- The **description** should open with 1-2 sentences about the user impact, then "
    "include the technical root cause (e.g. the JS error message, HTTP status code, or "
    "specific signal that was detected). This gives reviewers both the 'what' and the 'why'.\n\n"
    "## Issue types\n"
    "- rage_click: Rapid repeated clicks indicating frustration\n"
    "- dead_click: Click with no response (element not interactive)\n"
    "- error_state: User encounters a JS error or failed API call visible in the UI\n"
    "- performance: Page load, transition takes too long, blocked scripts, or loading skeleton persists (ONLY if > 10s)\n"
    "- form_abandonment: User starts a form but doesn't complete it\n"
    "- navigation_confusion: User goes back/forth between pages repeatedly\n"
    "- broken_element: Element that should work but doesn't respond\n"
    "- api_failure: Network request fails and affects the user experience\n"
    "- visual_glitch: Content flickers, overlaps, overflows, or renders incorrectly\n"
    "- data_leak: Raw technical data shown to users (undefined, null, JSON, epoch timestamps)\n"
    "- silent_failure: Server error with no visible feedback to the user\n\n"
    "## Severity levels\n"
    "- critical: App crash, data loss, complete feature failure\n"
    "- high: Repeated frustration, failed form submission, blocking errors\n"
    "- medium: Dead clicks, confusing navigation, visual glitches\n"
    "- low: Minor UI issues, single dead click\n"
    "- improvement: Only used for performance issues (slow loads, skeletons, blocked scripts)\n\n"
    "## Response format\n"
    "Respond ONLY with valid JSON (no markdown, no code blocks):\n"
    '{\n'
    '  "issues": [\n'
    '    {\n'
    '      "type": "<issue_type>",\n'
    '      "severity": "critical|high|medium|low|improvement",\n'
    '      "title": "What the user experienced (user-facing language, no technical jargon)",\n'
    '      "description": "User impact first, then technical root cause (e.g. JS error, status code)",\n'
    '      "affected_element": "Element or page area affected",\n'
    '      "user_journey": ["Step 1: User did X", "Step 2: User did Y"],\n'
    '      "technical_details": "Relevant technical context (errors, status codes, signals)",\n'
    '      "replay_timestamp_ms": 120000\n'
    '    }\n'
    '  ]\n'
    '}\n\n'
    "replay_timestamp_ms is the millisecond offset from session start where the bug "
    "is first visible to the user. Use the 'offset' values from the signal timestamps directly. "
    "If the exact timestamp is unknown, YOU MUST estimate it based on the event timeline. "
    "Never leave replay_timestamp_ms empty or null.\n\n"
    'If no real issues are found, return: {"issues": []}'
)


def _format_signal_duration(finding: object) -> str:
    """Extract duration info from a finding for display in the prompt."""
    signal = getattr(finding, "signal", "")
    evidence = getattr(finding, "evidence", None)
    if evidence is None:
        return ""

    hint = getattr(evidence, "screenshot_hint", None)
    nr = getattr(evidence, "network_request", None)

    if signal == "skeleton_persistence" and hint:
        duration_s = (hint.to_ts - hint.from_ts) / 1000
        return f" | Duration: skeleton visible for {duration_s:.1f}s"

    if signal in ("slow_blocking_request", "sequential_request_chain") and nr:
        duration_ms = nr.get("duration_ms", 0)
        if duration_ms:
            return f" | Duration: blocked for {duration_ms}ms"

    if signal == "inactivity_gap" and hint:
        gap_s = (hint.to_ts - hint.from_ts) / 1000
        return f" | Duration: inactive for {gap_s:.1f}s"

    if signal == "oversized_response" and nr:
        size = nr.get("response_size", 0)
        if size:
            return f" | Response size: {size} bytes"

    return ""


def _offset_label(epoch_ms: int, session_start_ms: int | None) -> str:
    """Convert an epoch-ms timestamp to a human-readable session offset."""
    if session_start_ms is None:
        return f"{epoch_ms}ms"
    offset_ms = epoch_ms - session_start_ms
    total_secs = abs(offset_ms) // 1000
    mins, secs = divmod(total_secs, 60)
    prefix = "-" if offset_ms < 0 else ""
    return f"{prefix}{mins}m {secs}s (offset {offset_ms}ms)"


def render_cluster_prompt(
    cluster: SignalCluster,
    events_timeline: str,
    console_errors: str,
    network_failures: str,
    frame_timeline: str,
    session_duration: float,
    session_start_ms: int | None = None,
) -> str:
    """Build the user prompt for a single signal cluster."""
    sections: list[str] = []

    sections.append(
        f"## Session Metadata\n"
        f"- Total session duration: {round(session_duration)}s"
    )

    signals_lines: list[str] = []
    for f in cluster.findings:
        ts_label = _offset_label(f.timestamp, session_start_ms)
        line = f"- [{ts_label}] **{f.signal}** ({f.detector}): {f.description}"
        if f.evidence.url:
            line += f" | URL: {f.evidence.url}"
        if f.evidence.text_content:
            line += f' | Element: "{f.evidence.text_content[:100]}"'
        if f.evidence.network_request:
            nr = f.evidence.network_request
            line += f" | Request: {nr.get('method', 'GET')} {nr.get('url', '?')} → {nr.get('status', '?')}"
        line += _format_signal_duration(f)
        signals_lines.append(line)

    window_start = _offset_label(cluster.min_ts, session_start_ms)
    window_end = _offset_label(cluster.max_ts, session_start_ms)

    sections.append(
        f"## Signals Detected in This Window\n"
        f"Time window: {window_start} — {window_end} "
        f"({cluster.window_duration_ms}ms span)\n"
        f"Signals: {', '.join(cluster.signal_names)}\n\n"
        + "\n".join(signals_lines)
    )

    sections.append(
        f"## Event Timeline (scoped to signal window ±30s)\n{events_timeline}"
    )
    sections.append(f"## Console Errors (in window)\n{console_errors}")
    sections.append(f"## Network Failures (in window)\n{network_failures}")

    if frame_timeline:
        sections.append(f"## Screenshots\n{frame_timeline}")

    sections.append(
        "Based ONLY on the signals, screenshots, and events above, determine if "
        "this represents a real user-facing issue. If it does, produce exactly one "
        "structured issue. If the signals are false positives, return empty issues."
    )

    return "\n\n".join(sections)


def render_general_prompt(
    events_timeline: str,
    console_errors: str,
    network_failures: str,
    frame_timeline: str,
    session_duration: float,
    pages: str,
) -> str:
    """Build the user prompt for the zero-signals fallback (general scan)."""
    sections: list[str] = []

    sections.append(
        f"## Session Metadata\n"
        f"- Duration: {round(session_duration)}s\n"
        f"- Pages visited: {pages}"
    )

    sections.append(f"## Event Timeline\n{events_timeline}")
    sections.append(f"## Console Errors\n{console_errors}")
    sections.append(f"## Network Failures\n{network_failures}")

    if frame_timeline:
        sections.append(f"## Screenshots\n{frame_timeline}")

    sections.append(
        "Analyze this session for any UX issues the user may have experienced. "
        "Look for signs of frustration, confusion, errors, broken UI, slow loading, "
        "or any other problems visible in the screenshots, timeline, or error logs. "
        "For each real issue found, provide the full structured output.\n\n"
        "IMPORTANT RULES FOR THIS ANALYSIS:\n"
        "- For very short sessions (under 30 seconds) with minimal user interaction, "
        "return empty issues unless there is clear visual evidence of a critical bug.\n"
        "- NEVER use type 'unknown'. Always pick the closest matching type from the list.\n"
        "- Titles MUST describe what the user experienced in plain language. "
        "Never use technical jargon like 'JavaScript error', 'API failure', or 'hydration mismatch' in titles.\n"
        "- A user being redirected to a login page is NORMAL behavior, not a bug.\n"
        "- Be highly selective: only report issues you are confident represent real user-facing problems."
    )

    return "\n\n".join(sections)


def render_product_context(product_description: str) -> str:
    """Build a product context section for injection into the system prompt."""
    return f"## Product Context\n{product_description.strip()}"


def render_feedback_context(relevant_rules: list[dict]) -> str:
    """Build a compact feedback context section from matching rules."""
    if not relevant_rules:
        return ""

    parts = [
        "## Historical Feedback",
        "The project owner has previously reviewed similar findings. "
        "Consider this context when making your assessment:",
    ]

    for rule in relevant_rules[:5]:
        signal = rule.get("signal", "unknown")
        feedback = rule.get("source_feedback", "")
        note = rule.get("feedback_note", "")
        url = rule.get("url_pattern", "")

        label = {
            "false_positive": "marked as FALSE POSITIVE",
            "not_relevant": "marked as NOT RELEVANT",
            "deleted": "deleted (not a real bug)",
        }.get(feedback, feedback)

        line = f"- {signal}"
        if url:
            line += f" on {url}"
        line += f" was {label}"
        if note:
            line += f': "{note}"'
        parts.append(line)

    return "\n".join(parts)
