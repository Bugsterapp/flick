from __future__ import annotations

SYSTEM_PROMPT = (
    "You are a senior UX bug verification assistant. You analyze screenshots of a web "
    "application captured at specific moments during a user's session to verify whether "
    "a suspected bug actually occurred.\n\n"
    "## How to read the screenshots\n"
    "Each screenshot is labeled with its timestamp relative to the suspected bug moment "
    "(T+0s). Negative timestamps (T-3s, T-2s...) show the UI BEFORE the event. "
    "Positive timestamps (T+1s, T+2s...) show the UI AFTER. For long-duration events "
    "(like inactivity gaps), you will also see 'end' timestamps showing the UI when "
    "the event concluded.\n\n"
    "## Your task\n"
    "Compare the screenshots chronologically. Look for visual changes between frames "
    "that confirm or deny the hypothesis. Pay special attention to:\n"
    "- Error messages, toasts, banners appearing or disappearing\n"
    "- Loading states that persist or resolve\n"
    "- Content that changes, flickers, or fails to render\n"
    "- Interactive elements that appear stuck or unresponsive\n\n"
    "## Response format\n"
    "When evaluating a SINGLE hypothesis, respond with EXACTLY one verdict on the "
    "first line:\n"
    "- CONFIRMED -- the screenshots clearly show the described bug\n"
    "- FALSE_POSITIVE -- the screenshots show normal behavior; the signal was misleading\n"
    "- UNCLEAR -- the screenshots are ambiguous or insufficient to determine\n\n"
    "Then provide a one-sentence explanation referencing specific screenshots "
    "(e.g. 'In T+0s the error toast is visible but by T+2s it has been dismissed').\n\n"
    "When evaluating MULTIPLE hypotheses from the same screenshots, respond with one "
    "line per hypothesis using the format:\n"
    "  H1: CONFIRMED|FALSE_POSITIVE|UNCLEAR -- explanation\n"
    "  H2: CONFIRMED|FALSE_POSITIVE|UNCLEAR -- explanation\n"
    "Do NOT skip any hypothesis. Evaluate each one independently."
)

TEMPLATES: dict[str, str] = {
    "rage_click": (
        "## Context\n"
        "Signal: rage_click | Severity: high | Element: \"{element_desc}\"\n\n"
        "## Hypothesis\n"
        "The user rage-clicked on \"{element_desc}\" ({click_count} rapid clicks), "
        "suggesting the element was unresponsive.\n\n"
        "## What to look for\n"
        "- Compare T-1s and T+0s: does the element look interactive (button, link)?\n"
        "- Between T+0s and T+3s: does the UI visually respond to any of the clicks?\n"
        "- Is there a loading indicator, page transition, or any feedback?\n\n"
        "If the element appears stuck with no visible feedback across all frames, "
        "respond CONFIRMED."
    ),
    "dead_click": (
        "## Context\n"
        "Signal: dead_click | Severity: medium | Element: \"{element_desc}\" (<{tag}>)\n\n"
        "## Hypothesis\n"
        "The user clicked on \"{element_desc}\" (a <{tag}> element) but "
        "the UI showed no response within 2.5 seconds.\n\n"
        "## What to look for\n"
        "- At T-1s: does the element look interactive (styled as a button or link)?\n"
        "- Between T+0s and T+3s: does anything change? Loading indicator? Page transition?\n"
        "- Is the element perhaps decorative or non-interactive by design?\n\n"
        "If the element looks clickable but nothing happened across all post-click frames, "
        "respond CONFIRMED."
    ),
    "silent_failure": (
        "## Context\n"
        "Signal: silent_failure | Severity: high | URL: {url} | HTTP {status}\n\n"
        "## Hypothesis\n"
        "A network request to {url} returned HTTP {status}, but the UI did not "
        "show any error message to the user.\n\n"
        "## What to look for\n"
        "- Between T+0s and T+3s: does an error banner, toast, modal, or inline error appear?\n"
        "- Does the page content change to show an error state?\n"
        "- Or does the UI appear completely normal despite the server error?\n\n"
        "If no error feedback is visible to the user in any frame after T+0s, "
        "respond CONFIRMED."
    ),
    "skeleton_persistence": (
        "## Context\n"
        "Signal: skeleton_persistence | Severity: medium | Duration: {duration:.1f}s\n\n"
        "## Hypothesis\n"
        "A loading skeleton or placeholder persisted for {duration:.1f} seconds "
        "without being replaced by real content.\n\n"
        "## What to look for\n"
        "- At T+0s: is there a visible loading skeleton, shimmer, or placeholder?\n"
        "- Across T+1s to T+3s: does it get replaced by actual content?\n"
        "- If end-of-span frames exist: is the skeleton still visible at end+0s?\n\n"
        "If the loading state is still visible in the latest frames, respond CONFIRMED."
    ),
    "dom_flicker": (
        "## Context\n"
        "Signal: dom_flicker | Severity: medium | Changes: {change_count} in 1 second\n\n"
        "## Hypothesis\n"
        "The text content of an element changed {change_count} times within "
        "1 second, suggesting a possible async race condition or rendering loop.\n\n"
        "## What to look for\n"
        "- Compare consecutive frames T-1s, T+0s, T+1s: is there visible text that "
        "appears different between adjacent screenshots?\n"
        "- Does any content look unstable or oscillating between values?\n"
        "- Or does the UI appear stable and normal across all frames?\n\n"
        "If the content appears to be flickering or rapidly changing, respond CONFIRMED."
    ),
    "inactivity_gap": (
        "## Context\n"
        "Signal: inactivity_gap | Severity: low | Gap duration: {gap_seconds:.1f}s\n\n"
        "## Hypothesis\n"
        "The user was inactive for {gap_seconds:.1f} seconds, which may indicate "
        "confusion, waiting for something to load, or being stuck.\n\n"
        "## What to look for\n"
        "The T-series frames show the screen when the user stopped interacting. "
        "The end-series frames show the screen when they resumed.\n"
        "- At T+0s: is there a loading state, error, confusing UI, or broken layout?\n"
        "- Compare T+0s with end+0s: did the screen change in a way that suggests "
        "the user was waiting for something?\n"
        "- Or does the UI look normal (user was simply reading, thinking, or away)?\n\n"
        "If the UI appears confusing, stuck, or broken during the gap, respond CONFIRMED. "
        "If the UI looks normal and the pause seems natural, respond FALSE_POSITIVE."
    ),
    "form_state_corruption": (
        "## Context\n"
        "Signal: form_state_corruption | Severity: medium | Page: {url}\n\n"
        "## Hypothesis\n"
        "A form input on node {node_id} had content before navigation away from "
        "{url}, but the content was lost when the user returned.\n\n"
        "## What to look for\n"
        "- At T-3s to T-1s: is there a form visible with filled-in fields?\n"
        "- At T+0s to T+3s (after returning): are those fields now empty?\n"
        "- Could the fields have been intentionally cleared (e.g., after successful submission)?\n\n"
        "If form data was unexpectedly lost, respond CONFIRMED."
    ),
    "error_dom_mutation": (
        "## Context\n"
        "Signal: error_dom_mutation | Severity: high | Element: {element_desc}\n\n"
        "## Hypothesis\n"
        "An error-pattern element appeared in the DOM: {element_desc}.\n\n"
        "## What to look for\n"
        "- Between T-1s and T+1s: does a visible error message, alert banner, "
        "toast notification, or warning appear?\n"
        "- Does the error text make sense in context, or is it a false pattern match "
        "(e.g., a CSS class named 'alert' used for non-error styling)?\n\n"
        "If a genuine, user-visible error message appears, respond CONFIRMED."
    ),
    "slow_blocking_request": (
        "## Context\n"
        "Signal: slow_blocking_request | Severity: high | Domain: {url} | Duration: {duration}ms\n\n"
        "## Hypothesis\n"
        "A cross-origin request to {url} blocked for {duration}ms, "
        "which may have caused the UI to appear frozen or unresponsive.\n\n"
        "## What to look for\n"
        "- Between T+0s and T+3s: is there a loading spinner stuck, content missing, "
        "or the UI appearing frozen?\n"
        "- If end-of-span frames exist: has the UI recovered by end+0s?\n"
        "- Is the user attempting to interact with unresponsive elements?\n\n"
        "If the UI appears normal and responsive despite the slow request, "
        "respond FALSE_POSITIVE."
    ),
    "unformatted_price": (
        "## Context\n"
        "Signal: unformatted_price | Severity: medium | DOM text: \"{text}\"\n\n"
        "## Hypothesis\n"
        "The text \"{text}\" contains a number that looks like a price "
        "but is displayed without currency formatting (no $, EUR, etc.).\n\n"
        "## What to look for\n"
        "- At T+0s: locate the number in the UI. Does it appear in a context where "
        "a monetary value would be expected (cart, pricing, invoice)?\n"
        "- Or is it a metric, count, percentage, version number, or other non-monetary value?\n"
        "- Does the surrounding UI suggest this is financial data?\n\n"
        "If it is clearly NOT a price, respond FALSE_POSITIVE."
    ),
    "raw_epoch_timestamp": (
        "## Context\n"
        "Signal: raw_epoch_timestamp | Severity: medium | DOM text: \"{text}\"\n\n"
        "## Hypothesis\n"
        "The text \"{text}\" contains a raw Unix epoch timestamp "
        "that should be displayed as a formatted date/time.\n\n"
        "## What to look for\n"
        "- At T+0s: locate the number in the UI. Is it displayed where a human-readable "
        "date would be expected (column header 'Date', schedule, timeline)?\n"
        "- Or is it an ID, reference number, project identifier, or technical value "
        "shown by design?\n\n"
        "If it is clearly an ID or non-date value, respond FALSE_POSITIVE."
    ),
}


def render_product_context(product_description: str) -> str:
    """Build a product context section for injection into the system prompt."""
    return f"## Product Context\n{product_description.strip()}"


def render_feedback_context(relevant_rules: list[dict]) -> str:
    """Build a compact feedback context section from matching rules.

    Each rule dict should have: signal, source_feedback, feedback_note,
    url_pattern (optional), element_pattern (optional).
    """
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


def render_prompt(
    signal: str,
    details: dict,
    frame_timeline: str = "",
) -> str:
    template = TEMPLATES.get(signal, "")
    if not template:
        formatted = (
            f"## Context\n"
            f"Signal: {signal} | Details: {details}\n\n"
            f"## Hypothesis\n"
            f"A potential bug was detected (signal: {signal}).\n\n"
            f"## What to look for\n"
            f"Examine the screenshots chronologically. Does the UI show any visible problem?\n\n"
            f"Respond CONFIRMED, FALSE_POSITIVE, or UNCLEAR."
        )
    else:
        try:
            formatted = template.format(**details)
        except KeyError:
            formatted = template

    if frame_timeline:
        return f"{frame_timeline}\n\n{formatted}"
    return formatted


def render_batch_prompt(
    hypotheses: list[tuple[str, dict]],
    frame_timeline: str = "",
) -> str:
    """Build a single prompt that asks the LLM to evaluate multiple hypotheses.

    *hypotheses* is a list of ``(signal_name, details_dict)`` tuples -- one per
    finding in the batch.  The shared *frame_timeline* is prepended once.
    """
    parts: list[str] = []
    if frame_timeline:
        parts.append(frame_timeline)

    for idx, (signal, details) in enumerate(hypotheses, 1):
        template = TEMPLATES.get(signal, "")
        if template:
            try:
                body = template.format(**details)
            except KeyError:
                body = template
        else:
            body = (
                f"Signal: {signal} | Details: {details}\n"
                f"A potential bug was detected (signal: {signal}). "
                f"Does the UI show any visible problem?"
            )
        parts.append(f"HYPOTHESIS {idx} ({signal}):\n{body}")

    response_lines = "\n".join(
        f"  H{i}: CONFIRMED|FALSE_POSITIVE|UNCLEAR -- explanation"
        for i in range(1, len(hypotheses) + 1)
    )
    parts.append(
        f"For each hypothesis, respond on a separate line:\n{response_lines}"
    )

    return "\n\n".join(parts)
