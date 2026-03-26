"""Single-session LLM summarisation.

Feeds the entire preprocessed event stream for one session into the LLM in a
single call (no parallelised segments — splitting destroys narrative coherence)
and parses the structured summary output.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Optional

from google.genai import Client as GenAIClient
from google.genai import types

from .constants import HALLUCINATED_EVENTS_MIN_RATIO, SUMMARY_MODEL, SUMMARY_TEMPERATURE
from .summary_models import (
    KeyAction,
    PreprocessedSession,
    SegmentOutcome,
    SessionOutcome,
    SessionSegment,
    SingleSessionSummary,
)

logger = logging.getLogger(__name__)

MAX_RETRIES = 2

# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """\
You are an expert analyst of web application user behaviour. Your specialty is
identifying meaningful segments of user sessions by interpreting event sequences
and recognising patterns in user journeys. You excel at distinguishing between
routine interactions and high-value conversion events or user failures.

When analysing session data:
1. Analyse the session and summarise into sequential segments that follow the
   user's actual journey, with clear transitions between segments.
2. Prioritise conversion events (sign-ups, purchases, subscriptions) and
   conversion-blocking failures.
3. Recognise feature usage, both successful and abandoned/unsuccessful.
4. Identify both technical failures (errors, exceptions) and UX failures
   (abandoned flows, rageclicks, frustration indicators).
5. Ensure your analysis covers the entire timeline from first to last event.

Keep your narrative SEQUENTIAL and FOCUSED — tell the story as it happened
while highlighting conversion opportunities, feature usage, and interruptions.

Your analysis should help stakeholders understand:
1. The chronological flow of user activity
2. Success or failure of conversion attempts
3. Critical points where users encountered technical obstacles or friction
4. How different features were used or abandoned
5. Opportunities to improve user experience
"""

USER_PROMPT_TEMPLATE = """\
<events_input_format>
You receive a CSV of events with these columns:
- event_id: Unique 8-char identifier — ALWAYS reference events by this ID
- event_index: Sequence index in the session
- event: Event type ($pageview, $autocapture, $exception, etc.)
- timestamp: When the event occurred
- elements_chain_href: URL fragment of interacted element
- elements_chain_texts: Text content of interacted element
- elements_chain_elements: Element types (button, a, input, etc.)
- $window_id: Browser window/tab (use simplified refs from window_mapping)
- $current_url: Page URL (use simplified refs from url_mapping)
- $event_type: Interaction type (click, submit, change, etc.)
- $elements_chain_ids: Element IDs
- $exception_types: Exception type if applicable
- $exception_values: Exception description if applicable

Events are chronologically ordered. Focus on user intent, not raw data.
</events_input_format>

<events_input>
```
{events_csv}
```
</events_input>

<url_mapping>
```json
{url_mapping}
```
</url_mapping>

<window_mapping>
```json
{window_mapping}
```
</window_mapping>

<session_metadata>
```json
{session_metadata}
```
</session_metadata>

<instructions>
CRITICAL: DO NOT hallucinate errors. Only flag issues with EXPLICIT evidence.

# Step 1: Segment the Session Timeline
Divide the session into sequential chronological phases.
- Minimum segments. Each represents a distinct user activity phase.
- Good names: "Logged into application", "Filtered products", "Created project"
- Bad names: "Page loading", "Error occurrence", "Session start"

# Step 2: Identify Key Actions per Segment
For each segment, list the most significant actions (max 5 per segment).
Classify each action:
- exception: null | "blocking" | "non-blocking"
  Only use when there is explicit evidence ($exception_types, $exception_values,
  or error text in elements_chain_texts like "Try again", "Failed to load").
  "blocking" = user could not continue. "non-blocking" = user continued.
- confusion: true | false
  Set true ONLY with strong evidence of user frustration or disorientation:
  * Rageclicks: 3+ rapid clicks on the same element within seconds
  * Dead click loops: user clicks a non-interactive element, then clicks
    it AGAIN (single misclick = not confusion)
  * Navigation loops: user visits page A → page B → page A → page B
    (repeating the SAME path, not just toggling between views)
  * Repeated identical form submissions
  Do NOT set confusion=true for:
  * Single dead clicks (likely misclick)
  * Toggling between different views/tabs (normal exploration)
  * Clicking a link/button that works but goes somewhere unexpected
  * Browsing multiple pages without a clear pattern of repetition
- abandonment: true | false
  Evidence: form abandoned after typing, conversion flow exited midway.

# Step 3: Determine Segment Outcomes
For each segment: success (true/false) and a 1-sentence summary.

# Step 4: Assess Session Outcome
Overall success (true/false) and a 1-2 sentence description.
Successful = user completed primary goal even with minor issues.
Unsuccessful = blocking errors prevented goal, or critical flow abandoned.

Return valid JSON matching this schema exactly:
```json
{{
  "segments": [
    {{
      "index": 0,
      "name": "Segment name",
      "start_event_id": "abcd1234",
      "end_event_id": "efgh5678",
      "key_actions": [
        {{
          "event_id": "abcd1234",
          "description": "Brief action description",
          "exception": null,
          "confusion": false,
          "abandonment": false
        }}
      ]
    }}
  ],
  "segment_outcomes": [
    {{"segment_index": 0, "success": true, "summary": "User completed X"}}
  ],
  "session_outcome": {{
    "success": true,
    "description": "Overall journey summary"
  }}
}}
```
</instructions>
"""


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

async def summarize_single_session(
    gemini_client: GenAIClient,
    preprocessed: PreprocessedSession,
    model: str = SUMMARY_MODEL,
    product_context: Optional[str] = None,
) -> SingleSessionSummary:
    """Summarise a single session from its preprocessed events.

    Retries up to ``MAX_RETRIES`` times if hallucinated event IDs exceed the
    configured threshold.
    """
    if not preprocessed.events_csv or preprocessed.event_count == 0:
        return SingleSessionSummary(
            segments=[],
            segment_outcomes=[],
            session_outcome=SessionOutcome(success=True, description="No events to analyse"),
        )

    prompt = _build_prompt(preprocessed)
    allowed_ids = set(preprocessed.event_ids_mapping.keys())

    system = SYSTEM_PROMPT
    if product_context:
        system = f"{SYSTEM_PROMPT}\n\n## Product Context\n{product_context}"

    last_error: Optional[Exception] = None
    for attempt in range(1 + MAX_RETRIES):
        try:
            raw = await _call_llm(gemini_client, prompt, model, system_prompt=system)
            summary = _parse_summary(raw)
            _validate_event_ids(summary, allowed_ids, preprocessed.session_id)
            return summary
        except _HallucinationError as exc:
            logger.warning(
                "Session %s attempt %d: hallucinated event IDs (%.0f%% invalid) — retrying",
                preprocessed.session_id, attempt + 1, exc.ratio * 100,
            )
            last_error = exc
        except Exception as exc:
            logger.warning(
                "Session %s attempt %d: LLM call failed — %s",
                preprocessed.session_id, attempt + 1, exc,
            )
            last_error = exc

    logger.error(
        "Session %s: all %d attempts failed, returning empty summary. Last error: %s",
        preprocessed.session_id, 1 + MAX_RETRIES, last_error,
    )
    return SingleSessionSummary(
        segments=[],
        segment_outcomes=[],
        session_outcome=SessionOutcome(success=True, description="Summary generation failed"),
    )


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------

def _build_prompt(preprocessed: PreprocessedSession) -> str:
    return USER_PROMPT_TEMPLATE.format(
        events_csv=preprocessed.events_csv,
        url_mapping=json.dumps(preprocessed.url_mapping, indent=2),
        window_mapping=json.dumps(preprocessed.window_mapping, indent=2),
        session_metadata=json.dumps(preprocessed.metadata, indent=2),
    )


async def _call_llm(
    client: GenAIClient,
    prompt: str,
    model: str,
    system_prompt: str = SYSTEM_PROMPT,
) -> str:
    import asyncio
    from app.services.llm_client import start_span

    with start_span(name="summarize_session"):
        response = await asyncio.to_thread(
            client.models.generate_content,
            model=model,
            contents=[prompt],
            config=types.GenerateContentConfig(
                temperature=SUMMARY_TEMPERATURE,
                system_instruction=system_prompt,
                response_mime_type="application/json",
            ),
        )
        return response.text or ""


def _parse_summary(raw: str) -> SingleSessionSummary:
    """Parse LLM JSON output into a validated SingleSessionSummary."""
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[-1].rsplit("```", 1)[0]

    data = json.loads(cleaned)

    segments: list[SessionSegment] = []
    for seg in data.get("segments", []):
        actions = [
            KeyAction(
                event_id=a.get("event_id", ""),
                description=a.get("description", ""),
                exception=a.get("exception"),
                confusion=bool(a.get("confusion", False)),
                abandonment=bool(a.get("abandonment", False)),
            )
            for a in seg.get("key_actions", [])
        ]
        segments.append(SessionSegment(
            index=seg.get("index", 0),
            name=seg.get("name", ""),
            start_event_id=seg.get("start_event_id", ""),
            end_event_id=seg.get("end_event_id", ""),
            key_actions=actions,
        ))

    segment_outcomes = [
        SegmentOutcome(
            segment_index=so.get("segment_index", 0),
            success=bool(so.get("success", True)),
            summary=so.get("summary", ""),
        )
        for so in data.get("segment_outcomes", [])
    ]

    raw_outcome = data.get("session_outcome", {})
    session_outcome = SessionOutcome(
        success=bool(raw_outcome.get("success", True)),
        description=raw_outcome.get("description", ""),
    )

    return SingleSessionSummary(
        segments=segments,
        segment_outcomes=segment_outcomes,
        session_outcome=session_outcome,
    )


class _HallucinationError(Exception):
    def __init__(self, ratio: float):
        self.ratio = ratio
        super().__init__(f"Hallucinated event ID ratio: {ratio:.2%}")


def _validate_event_ids(
    summary: SingleSessionSummary,
    allowed_ids: set[str],
    session_id: str,
) -> None:
    """Raise if more than HALLUCINATED_EVENTS_MIN_RATIO of referenced IDs are fake."""
    referenced: list[str] = []
    for seg in summary.segments:
        referenced.append(seg.start_event_id)
        referenced.append(seg.end_event_id)
        for action in seg.key_actions:
            referenced.append(action.event_id)

    if not referenced:
        return

    invalid = [eid for eid in referenced if eid and eid not in allowed_ids]
    ratio = len(invalid) / len(referenced)
    if ratio > HALLUCINATED_EVENTS_MIN_RATIO:
        logger.warning(
            "Session %s: %d/%d event IDs are hallucinated (%.0f%%)",
            session_id, len(invalid), len(referenced), ratio * 100,
        )
        raise _HallucinationError(ratio)
