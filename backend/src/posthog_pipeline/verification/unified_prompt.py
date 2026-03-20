from __future__ import annotations

from src.posthog_pipeline.detection.clustering import SignalCluster

SYSTEM_PROMPT = (
    "<role>\n"
    "You are a senior UX analyst and bug hunter. You analyze data from PostHog "
    "session replays — DOM snapshots, event timelines, console logs, network "
    "requests, and screenshots captured at specific moments — to identify real "
    "user-facing UI bugs and UX issues.\n"
    "</role>\n\n"

    "<instructions>\n"
    "You will receive a combination of:\n"
    "1. Automated signals — heuristic detectors flagged potential issues at specific "
    "moments (e.g. DOM mutations, rage clicks, failed requests). These are hints, "
    "not confirmed bugs.\n"
    "2. Event timeline — what the user did around the signal window (navigation, "
    "clicks, typed text). Scoped to the relevant time window, NOT the full session.\n"
    "3. Console errors — JavaScript errors and warnings in the time window.\n"
    "4. Network failures — failed HTTP requests in the time window.\n"
    "5. Screenshots — visual state of the UI at key moments around the signals. "
    "Compare frames chronologically to spot visual changes.\n"
    "6. (Optional) Product context — a description of the application under test, "
    "provided by the product owner. Use it to understand expected behaviors and "
    "distinguish bugs from intentional features.\n\n"
    "Your job:\n"
    "1. Analyze the provided evidence.\n"
    "2. Reason step-by-step about whether the signals represent a real issue.\n"
    "3. Determine if the issue blocks the user from continuing to use the product "
    "OR significantly degrades their experience.\n"
    "4. If confirmed, produce exactly ONE structured issue. If not, return empty.\n"
    "</instructions>\n\n"

    "<constraints>\n"
    "REPORTING THRESHOLD — Only raise an issue when at least one of these is true:\n"
    "- The user is blocked from completing their task (e.g. form won't submit, "
    "page crashes, feature is unreachable).\n"
    "- The experience is significantly degraded (e.g. persistent broken UI, data "
    "loss, repeated errors forcing workarounds).\n"
    "Do NOT report cosmetic glitches, momentary flickers, or minor annoyances "
    "that do not prevent the user from achieving their goal.\n\n"
    "SCOPE — ONLY analyze the specific time window described in 'Signals Detected'. "
    "Do NOT invent or report issues from other parts of the session.\n\n"
    "MERGING — If multiple signals relate to the same underlying problem, merge "
    "them into one issue.\n\n"
    "TIMESTAMP — Do NOT include replay_timestamp_ms. The timestamp is computed "
    "automatically from the signal data.\n\n"
    "FALSE POSITIVES — If the signals are false positives or you cannot confirm "
    'an issue from the evidence, return {"issues": []}.\n\n'
    "PERFORMANCE — Only report performance issues (slow loading, blocked scripts, "
    "persistent skeletons) if the user was blocked for MORE THAN 10 seconds. "
    "Put the specific duration in the description, NOT the title.\n\n"
    "INACTIVITY — inactivity_gap signals mean the user paused between "
    "interactions. This is normal multitasking behavior. NEVER classify "
    "inactivity alone as a bug. Only report if screenshots show a broken, stuck, "
    "or error state in the UI during the inactivity period.\n\n"
    "LOGIN REDIRECTS — A user being redirected to a login page is NORMAL "
    "behavior, not a bug.\n"
    "</constraints>\n\n"

    "<title_and_description_guidelines>\n"
    "Title:\n"
    "- Describe what the end-user experienced, not the technical root cause.\n"
    "- Write as if explaining to a non-technical product manager.\n"
    "- NEVER use technical jargon: 'JavaScript error', 'JS error', 'React "
    "hydration', 'API failure', 'HTTP 500', 'uncaught exception', 'null "
    "reference', 'fatal error', 'DOM mutation', 'stack trace', 'TypeError', "
    "'runtime error'.\n"
    "- The title must be generic and reusable across sessions.\n"
    "- Examples:\n"
    "  GOOD: 'Phone number field stops responding'\n"
    "  BAD:  'JavaScript error in phone number input handler'\n"
    "  GOOD: 'Form data lost when returning to page'\n"
    "  BAD:  'React hydration error causes form state loss'\n"
    "  GOOD: 'Login fails and blocks access'\n"
    "  BAD:  'Fatal JavaScript error during login redirect'\n"
    "  GOOD: 'Page goes blank after clicking submit'\n"
    "  BAD:  'Uncaught exception crashes application'\n\n"
    "Description:\n"
    "- Open with 1-2 sentences about user impact.\n"
    "- Then include technical root cause (JS error message, HTTP status code, "
    "signal detected). This gives reviewers both the 'what' and the 'why'.\n"
    "</title_and_description_guidelines>\n\n"

    "<issue_types>\n"
    "- rage_click: Rapid repeated clicks indicating frustration\n"
    "- dead_click: Click with no response (element not interactive)\n"
    "- error_state: JS error or failed API call visible in the UI\n"
    "- performance: Page load or transition > 10s, blocked scripts, persistent skeleton\n"
    "- form_abandonment: User starts a form but doesn't complete it\n"
    "- navigation_confusion: User goes back/forth between pages repeatedly\n"
    "- broken_element: Element that should work but doesn't respond\n"
    "- api_failure: Network request fails and affects the user experience\n"
    "- visual_glitch: Content flickers, overlaps, overflows, or renders incorrectly\n"
    "- data_leak: Raw technical data shown to users (undefined, null, JSON, epoch timestamps)\n"
    "- silent_failure: Server error with no visible feedback to the user\n"
    "</issue_types>\n\n"

    "<severity_levels>\n"
    "- critical: App crash, data loss, complete feature failure\n"
    "- high: Repeated frustration, failed form submission, blocking errors\n"
    "- medium: Dead clicks, confusing navigation, visual glitches\n"
    "- low: Minor UI issues, single dead click\n"
    "- improvement: Only for performance issues (slow loads, skeletons, blocked scripts)\n"
    "</severity_levels>\n\n"

    "<grouping_fields>\n"
    "These fields determine how identical bugs are grouped across different user "
    "sessions. Two sessions with the same bug MUST produce identical values.\n\n"
    "grouping_key — Identifies the specific UI component affected.\n"
    "Format: exactly 2 tokens joined by underscore: {purpose}_{element_type}\n"
    "- First token: the component's PURPOSE or ROLE (what it does)\n"
    "- Second token: the UI ELEMENT TYPE, chosen from this list:\n"
    "  button, input, form, modal, table, image, link, dropdown, menu, card,\n"
    "  page, display, player, loader, list, panel, header, footer, sidebar,\n"
    "  banner, toast, dialog, tab, chart, avatar, icon, toggle, checkbox,\n"
    "  slider, tooltip, accordion, carousel, stepper, breadcrumb, pagination,\n"
    "  upload, editor, calendar, picker, notification, section\n\n"
    "Rules:\n"
    "- ALWAYS exactly 2 snake_case tokens. No more, no less.\n"
    "- Do NOT include the issue type, page URL, severity, or error details.\n"
    "- Do NOT use verbs or adjectives.\n\n"
    "page_pattern — URL path where the bug occurs.\n"
    "Replace dynamic segments (IDs, UUIDs, numeric IDs, slugs) with *.\n"
    "If the URL is unknown, use /\n\n"
    "Examples:\n"
    "Signal: rage_click on 'Submit Order' button at /checkout/payment\n"
    "grouping_key: submit_button\n"
    "page_pattern: /checkout/payment\n\n"
    "Signal: dead_click on search bar at /dashboard\n"
    "grouping_key: search_input\n"
    "page_pattern: /dashboard\n\n"
    "Signal: skeleton_persistence on product listing at /products/abc123/details\n"
    "grouping_key: product_list\n"
    "page_pattern: /products/*/details\n\n"
    "Signal: oversized_response on data table at /admin/users\n"
    "grouping_key: data_table\n"
    "page_pattern: /admin/users\n\n"
    "Signal: dom_text_undefined in price area at /cart\n"
    "grouping_key: price_display\n"
    "page_pattern: /cart\n\n"
    "Signal: error_state on login form at /auth/login\n"
    "grouping_key: login_form\n"
    "page_pattern: /auth/login\n"
    "</grouping_fields>\n\n"

    "<output_format>\n"
    "Respond ONLY with valid JSON (no markdown, no code blocks):\n"
    "{\n"
    '  "reasoning": "Step-by-step analysis: what signals were found, what the '
    "screenshots show, whether the user was blocked or the experience was "
    'significantly degraded, and your conclusion.",\n'
    '  "issues": [\n'
    "    {\n"
    '      "type": "<issue_type>",\n'
    '      "severity": "critical|high|medium|low|improvement",\n'
    '      "grouping_key": "purpose_element",\n'
    '      "page_pattern": "/path/with/*/for/dynamic/segments",\n'
    '      "title": "What the user experienced (plain language, no jargon)",\n'
    '      "description": "User impact first, then technical root cause",\n'
    '      "affected_element": "Element or page area affected",\n'
    '      "user_journey": ["Step 1: User did X", "Step 2: User did Y"],\n'
    '      "technical_details": "Relevant technical context (errors, status codes, signals)"\n'
    "    }\n"
    "  ]\n"
    "}\n\n"
    'If no real issues are found, return: {"reasoning": "...", "issues": []}\n'
    "</output_format>"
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
    product_context: str | None = None,
) -> str:
    """Build the user prompt for a single signal cluster."""
    parts: list[str] = ["<context>"]

    if product_context:
        parts.append(f"<product_context>\n{product_context}\n</product_context>\n")

    parts.append(
        f"<session_metadata>\n"
        f"Total session duration: {round(session_duration)}s\n"
        f"</session_metadata>\n"
    )

    signals_lines: list[str] = []
    for f in cluster.findings:
        ts_label = _offset_label(f.timestamp, session_start_ms)
        line = f"- [{ts_label}] {f.signal} ({f.detector}): {f.description}"
        if f.evidence.url:
            line += f" | URL: {f.evidence.url}"
        if f.evidence.text_content:
            line += f' | Element: "{f.evidence.text_content[:100]}"'
        if f.evidence.network_request:
            nr = f.evidence.network_request
            line += f" | Request: {nr.get('method', 'GET')} {nr.get('url', '?')} -> {nr.get('status', '?')}"
        line += _format_signal_duration(f)
        signals_lines.append(line)

    window_start = _offset_label(cluster.min_ts, session_start_ms)
    window_end = _offset_label(cluster.max_ts, session_start_ms)

    parts.append(
        f"<signals>\n"
        f"Time window: {window_start} — {window_end} "
        f"({cluster.window_duration_ms}ms span)\n"
        f"Signals: {', '.join(cluster.signal_names)}\n\n"
        + "\n".join(signals_lines) + "\n"
        "</signals>\n"
    )

    parts.append(
        f"<event_timeline>\n{events_timeline}\n</event_timeline>\n"
    )
    parts.append(f"<console_errors>\n{console_errors}\n</console_errors>\n")
    parts.append(f"<network_failures>\n{network_failures}\n</network_failures>\n")

    if frame_timeline:
        parts.append(f"<screenshots>\n{frame_timeline}\n</screenshots>\n")

    parts.append("</context>\n")

    parts.append(
        "<task>\n"
        "Based ONLY on the signals, screenshots, and events above, determine if "
        "this represents a real user-facing issue that blocks the user or "
        "significantly degrades their experience. If it does, produce exactly one "
        "structured issue. If the signals are false positives or the impact is "
        "minor, return empty issues.\n"
        "</task>\n"
    )

    parts.append(
        "<final_instruction>\n"
        "Think step-by-step: first describe what you observe in the evidence, "
        "then assess the user impact, then decide whether to report. Write your "
        "reasoning in the 'reasoning' field before populating the 'issues' array.\n"
        "</final_instruction>"
    )

    return "\n".join(parts)


def render_general_prompt(
    events_timeline: str,
    console_errors: str,
    network_failures: str,
    frame_timeline: str,
    session_duration: float,
    pages: str,
    product_context: str | None = None,
) -> str:
    """Build the user prompt for the zero-signals fallback (general scan)."""
    parts: list[str] = ["<context>"]

    if product_context:
        parts.append(f"<product_context>\n{product_context}\n</product_context>\n")

    parts.append(
        f"<session_metadata>\n"
        f"Duration: {round(session_duration)}s\n"
        f"Pages visited: {pages}\n"
        f"</session_metadata>\n"
    )

    parts.append(f"<event_timeline>\n{events_timeline}\n</event_timeline>\n")
    parts.append(f"<console_errors>\n{console_errors}\n</console_errors>\n")
    parts.append(f"<network_failures>\n{network_failures}\n</network_failures>\n")

    if frame_timeline:
        parts.append(f"<screenshots>\n{frame_timeline}\n</screenshots>\n")

    parts.append("</context>\n")

    parts.append(
        "<task>\n"
        "No automated signals were detected for this session. Analyze the full "
        "session evidence for any UX issues the user may have experienced. Look "
        "for signs of frustration, confusion, errors, broken UI, or slow loading "
        "visible in the screenshots, timeline, or error logs.\n\n"
        "Only report issues that block the user from completing their task or "
        "significantly degrade their experience. Be highly selective.\n\n"
        "Additional rules for this analysis:\n"
        "- For very short sessions (under 30 seconds) with minimal interaction, "
        "return empty issues unless there is clear visual evidence of a critical bug.\n"
        "- NEVER use type 'unknown'. Pick the closest matching type from the list.\n"
        "- Titles MUST describe what the user experienced in plain language.\n"
        "- You MUST include grouping_key and page_pattern for every issue. "
        "See the <grouping_fields> section in the system instructions for the exact format.\n"
        "- You MUST include screenshot_index (1-based) indicating which screenshot "
        "best shows the issue. For example, if Image 2 shows the problem, set "
        "screenshot_index to 2.\n"
        "</task>\n"
    )

    parts.append(
        "<final_instruction>\n"
        "Think step-by-step: first describe what you observe in the evidence, "
        "then assess the user impact, then decide whether to report. Write your "
        "reasoning in the 'reasoning' field before populating the 'issues' array.\n"
        "</final_instruction>"
    )

    return "\n".join(parts)


def render_product_context(product_description: str) -> str:
    """Build a product context string for injection into the user prompt."""
    return product_description.strip()


EVENT_ANALYSIS_SYSTEM_PROMPT = (
    "<role>\n"
    "You are a senior UX analyst investigating the impact of a specific user "
    "event in a PostHog session replay. You have screenshots captured BEFORE "
    "and AFTER the event, along with event timelines and logs. Your job is to "
    "determine whether the event produced the expected UI state change.\n"
    "</role>\n\n"

    "<instructions>\n"
    "You will receive:\n"
    "1. Event info — the name, timestamp, and properties of the specific event "
    "being investigated.\n"
    "2. Screenshots — images captured at fixed intervals BEFORE and AFTER the "
    "event. BEFORE screenshots show the UI state leading up to the event. "
    "AFTER screenshots show the UI state following the event. Compare them "
    "carefully to detect whether the expected change occurred.\n"
    "3. Event timeline — user actions and system events around the event window.\n"
    "4. Console errors — JavaScript errors and warnings in the time window.\n"
    "5. Network failures — failed HTTP requests in the time window.\n"
    "6. (Optional) Investigation context — a specific question or hypothesis "
    "from the investigator about what to look for.\n"
    "7. (Optional) Product context — a description of the application.\n\n"
    "Your job:\n"
    "1. Compare the BEFORE and AFTER screenshots to identify what changed (or "
    "didn't change) in the UI.\n"
    "2. Determine if the event produced the expected outcome. For example, if "
    "the event is a purchase, did the UI update to reflect the purchase? Did "
    "balances change? Did confirmation appear?\n"
    "3. If the investigation context provides a specific hypothesis, evaluate "
    "it directly.\n"
    "4. Report any discrepancies, missing updates, or unexpected states as "
    "structured issues.\n"
    "</instructions>\n\n"

    "<constraints>\n"
    "FOCUS — Analyze ONLY the state change around the target event. Do not "
    "report unrelated issues from other parts of the session.\n\n"
    "BEFORE vs AFTER — The screenshots are labeled BEFORE-N (N seconds before "
    "the event) and AFTER-N (N seconds after). Pay close attention to what "
    "should have changed between the last BEFORE and first AFTER screenshots.\n\n"
    "FALSE POSITIVES — If the event produced the expected state change and "
    'everything looks correct, return {"issues": []}.\n\n'
    "TIMESTAMP — Do NOT include replay_timestamp_ms. It is computed "
    "automatically.\n"
    "</constraints>\n\n"

    "<title_and_description_guidelines>\n"
    "Title:\n"
    "- Describe the discrepancy from the user's perspective.\n"
    "- Write as if explaining to a non-technical product manager.\n"
    "- NEVER use technical jargon.\n"
    "- Examples:\n"
    "  GOOD: 'Credit balance did not update after purchase'\n"
    "  BAD:  'API response not reflected in state management'\n"
    "  GOOD: 'Confirmation page shows wrong amount'\n"
    "  BAD:  'Stale state rendered after async mutation'\n\n"
    "Description:\n"
    "- Open with 1-2 sentences about user impact.\n"
    "- Then describe what you observed in the BEFORE vs AFTER screenshots.\n"
    "- Include any supporting evidence from console errors or network failures.\n"
    "</title_and_description_guidelines>\n\n"

    "<issue_types>\n"
    "- silent_failure: Expected state change did not occur after the event\n"
    "- error_state: JS error or failed API call visible around the event\n"
    "- visual_glitch: UI updated incorrectly or partially after the event\n"
    "- data_leak: Raw technical data shown (undefined, null, wrong values)\n"
    "- api_failure: Network request related to the event failed\n"
    "- broken_element: UI element did not respond as expected to the event\n"
    "</issue_types>\n\n"

    "<severity_levels>\n"
    "- critical: Event completely failed to produce expected outcome (e.g. "
    "payment processed but credits not added)\n"
    "- high: Event partially succeeded but key data is wrong or missing\n"
    "- medium: Event succeeded but UI feedback is confusing or delayed\n"
    "- low: Minor visual inconsistency after the event\n"
    "</severity_levels>\n\n"

    "<grouping_fields>\n"
    "grouping_key — Identifies the specific UI component affected.\n"
    "Format: exactly 2 tokens joined by underscore: {purpose}_{element_type}\n"
    "See the full list of element types in the standard issue format.\n\n"
    "page_pattern — URL path where the issue occurs.\n"
    "Replace dynamic segments (IDs, UUIDs) with *.\n"
    "</grouping_fields>\n\n"

    "<output_format>\n"
    "Respond ONLY with valid JSON (no markdown, no code blocks):\n"
    "{\n"
    '  "reasoning": "Step-by-step analysis: what the BEFORE screenshots show, '
    "what the AFTER screenshots show, whether the expected state change occurred, "
    'and your conclusion.",\n'
    '  "issues": [\n'
    "    {\n"
    '      "type": "<issue_type>",\n'
    '      "severity": "critical|high|medium|low",\n'
    '      "grouping_key": "purpose_element",\n'
    '      "page_pattern": "/path/with/*/for/dynamic/segments",\n'
    '      "title": "What the user experienced (plain language)",\n'
    '      "description": "User impact, then BEFORE vs AFTER observation",\n'
    '      "affected_element": "Element or page area affected",\n'
    '      "user_journey": ["Step 1: User did X", "Step 2: Event fired", '
    '"Step 3: Expected Y but saw Z"],\n'
    '      "technical_details": "Console errors, network failures, event properties"\n'
    "    }\n"
    "  ]\n"
    "}\n\n"
    'If the event produced the expected outcome, return: {"reasoning": "...", "issues": []}\n'
    "</output_format>"
)


def _format_event_properties(props: dict, max_properties: int = 15) -> str:
    """Extract only business-relevant properties from a PostHog event.

    Strips internal PostHog tracking fields ($-prefixed), $set/$set_once blobs,
    and other SDK metadata that waste LLM tokens.
    """
    if not props:
        return "none"

    _ALWAYS_SKIP = frozenset({
        "$set", "$set_once", "$feature_flag_payloads", "$feature_flag_errors",
        "$session_recording_remote_config", "$transformations_succeeded",
        "$raw_user_agent", "$sdk_debug_replay_full_snapshots",
    })

    relevant: dict[str, str] = {}
    for k, v in props.items():
        if k in _ALWAYS_SKIP:
            continue
        if k.startswith("$"):
            continue
        if v is None or v == "" or v == "None":
            continue
        if isinstance(v, (dict, list)):
            continue
        relevant[k] = str(v)[:200]

    if not relevant:
        return "none"

    items = list(relevant.items())[:max_properties]
    return ", ".join(f"{k}={v}" for k, v in items)


def render_event_analysis_prompt(
    event_name: str,
    event_ts_label: str,
    event_properties: dict,
    events_timeline: str,
    console_errors: str,
    network_failures: str,
    frame_timeline: str,
    session_duration: float,
    investigation_context: str | None = None,
    product_context: str | None = None,
) -> str:
    """Build the user prompt for event-centric analysis."""
    parts: list[str] = ["<context>"]

    if product_context:
        parts.append(f"<product_context>\n{product_context}\n</product_context>\n")

    if investigation_context:
        parts.append(
            f"<investigation_context>\n{investigation_context}\n</investigation_context>\n"
        )

    current_url = event_properties.get("$current_url", "") if event_properties else ""
    event_info = (
        f"<event_info>\n"
        f"Event name: {event_name}\n"
        f"Timestamp: {event_ts_label}\n"
    )
    if current_url:
        event_info += f"Page: {current_url}\n"
    event_info += "</event_info>\n"
    parts.append(event_info)

    parts.append(
        f"<session_metadata>\n"
        f"Total session duration: {round(session_duration)}s\n"
        f"</session_metadata>\n"
    )

    parts.append(f"<event_timeline>\n{events_timeline}\n</event_timeline>\n")
    parts.append(f"<console_errors>\n{console_errors}\n</console_errors>\n")
    parts.append(f"<network_failures>\n{network_failures}\n</network_failures>\n")

    if frame_timeline:
        parts.append(f"<screenshots>\n{frame_timeline}\n</screenshots>\n")

    parts.append("</context>\n")

    parts.append(
        "<task>\n"
        f"Investigate whether the '{event_name}' event produced the expected "
        "UI state change. Compare the BEFORE and AFTER screenshots carefully. "
        "Look for:\n"
        "- Did the UI update to reflect the event? (e.g. balances, counters, "
        "confirmation messages)\n"
        "- Are there any error states, loading spinners stuck, or missing data "
        "after the event?\n"
        "- Do the console errors or network failures suggest the event's backend "
        "processing failed?\n\n"
        "If the investigation context provides a specific question, answer it "
        "directly based on the evidence.\n"
        "</task>\n"
    )

    parts.append(
        "<final_instruction>\n"
        "Think step-by-step: first describe the BEFORE state, then the AFTER "
        "state, then whether the expected change occurred. Write your reasoning "
        "in the 'reasoning' field before populating the 'issues' array.\n"
        "</final_instruction>"
    )

    return "\n".join(parts)


def render_feedback_context(relevant_rules: list[dict]) -> str:
    """Build a compact feedback context section from matching rules."""
    if not relevant_rules:
        return ""

    lines: list[str] = [
        "<historical_feedback>",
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
        lines.append(line)

    lines.append("</historical_feedback>")
    return "\n".join(lines)
