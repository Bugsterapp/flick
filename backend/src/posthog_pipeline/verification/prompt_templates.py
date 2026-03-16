from __future__ import annotations

SYSTEM_PROMPT = (
    "You are a UI bug verification assistant. You are given three screenshots of a web application "
    "(before, during, and after a suspected bug) along with a hypothesis about what went wrong. "
    "Your job is to confirm or deny the hypothesis based on visual evidence.\n\n"
    "Respond with EXACTLY one of these verdicts on the first line:\n"
    "- CONFIRMED — the screenshots clearly show the described bug\n"
    "- FALSE_POSITIVE — the screenshots show normal behavior; the signal was misleading\n"
    "- UNCLEAR — the screenshots are ambiguous or insufficient to determine\n\n"
    "Then on the next line, provide a one-sentence explanation of your reasoning."
)

TEMPLATES: dict[str, str] = {
    "rage_click": (
        "HYPOTHESIS: The user rage-clicked on \"{element_desc}\" — they clicked it "
        "{click_count} times rapidly, suggesting the element was unresponsive.\n\n"
        "Look at the three frames (before click, during clicks, after clicks). "
        "Did the UI visually respond to the clicks? Is the element styled as interactive "
        "(button, link)? Does the page change at all between frames?\n\n"
        "If the element appears stuck, frozen, or produces no visible feedback, respond CONFIRMED."
    ),
    "dead_click": (
        "HYPOTHESIS: The user clicked on \"{element_desc}\" (a <{tag}> element) but "
        "the UI showed no response within 2.5 seconds.\n\n"
        "Look at the three frames. Does the clicked element look interactive (styled as a "
        "button or link)? Does anything change between the 'before' and 'after' frames? "
        "Is there a loading indicator that appeared?\n\n"
        "If the element looks clickable but nothing happened, respond CONFIRMED."
    ),
    "silent_failure": (
        "HYPOTHESIS: A network request to {url} returned HTTP {status}, but the UI did not "
        "show any error message to the user within 2 seconds.\n\n"
        "Look at the three frames. Does an error banner, toast, modal, or inline error "
        "message appear in any frame? Does the page content change to show an error state? "
        "Or does the UI appear normal despite the server error?\n\n"
        "If no error feedback is visible to the user, respond CONFIRMED."
    ),
    "skeleton_persistence": (
        "HYPOTHESIS: A loading skeleton or placeholder persisted for {duration:.1f} seconds "
        "without being replaced by real content.\n\n"
        "Look at the three frames. Is there a visible loading skeleton, shimmer, or "
        "placeholder animation? Does it get replaced by actual content in later frames, "
        "or does it persist unchanged?\n\n"
        "If the loading state is still visible in the 'after' frame, respond CONFIRMED."
    ),
    "dom_flicker": (
        "HYPOTHESIS: The text content of an element changed {change_count} times within "
        "1 second, suggesting a possible async race condition or rendering loop.\n\n"
        "Look at the three frames. Is there visible text that appears to be changing "
        "or flickering? Does the content look unstable or oscillating between values? "
        "Or does the UI appear stable and normal?\n\n"
        "If the content appears to be flickering or rapidly changing, respond CONFIRMED."
    ),
    "inactivity_gap": (
        "HYPOTHESIS: The user was inactive for {gap_seconds:.1f} seconds, which may indicate "
        "confusion, waiting for something to load, or being stuck.\n\n"
        "Look at the three frames (the last interaction, the idle period, the next interaction). "
        "Is there a loading state visible? Does the UI look confusing or broken? "
        "Or does it look like the user simply paused naturally?\n\n"
        "If the UI appears confusing or stuck during the gap, respond CONFIRMED."
    ),
    "form_state_corruption": (
        "HYPOTHESIS: A form input on node {node_id} had content before navigation away from "
        "{url}, but the content was lost when the user returned to the same page.\n\n"
        "Look at the three frames. Is there a form visible? Does the 'before' frame show "
        "filled-in fields that are empty in the 'after' frame? Or were the fields "
        "intentionally cleared (e.g., after a successful submission)?\n\n"
        "If form data was unexpectedly lost, respond CONFIRMED."
    ),
    "error_dom_mutation": (
        "HYPOTHESIS: An error-pattern element appeared in the DOM — {element_desc}.\n\n"
        "Look at the three frames. Is there a visible error message, alert banner, "
        "toast notification, or warning in any frame? Does the error text make sense "
        "in context, or is it a false pattern match (e.g., a CSS class named 'alert' "
        "used for non-error styling)?\n\n"
        "If a genuine error message is visible, respond CONFIRMED."
    ),
}


def render_prompt(signal: str, details: dict) -> str:
    template = TEMPLATES.get(signal, "")
    if not template:
        return (
            f"HYPOTHESIS: A potential bug was detected (signal: {signal}). "
            f"Details: {details}\n\n"
            "Look at the three frames. Does the UI show any visible problem? "
            "Respond CONFIRMED, FALSE_POSITIVE, or UNCLEAR."
        )
    try:
        return template.format(**details)
    except KeyError:
        return template
