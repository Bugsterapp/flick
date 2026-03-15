from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from urllib.parse import urlparse, urlunparse

from braintrust import init_logger

from app.config import settings
from app.services.llm_client import create_llm_client
from src.posthog_pipeline.extraction.models import SessionStreams

logger = logging.getLogger(__name__)

if settings.BRAINTRUST_API_KEY:
    bt_logger = init_logger(project="flick", api_key=settings.BRAINTRUST_API_KEY)
else:
    bt_logger = init_logger(project="flick")


ANALYSIS_PROMPT = """You are a UX analyst. Analyze this user session from a web application and identify UX issues.

## Session Metadata
- Duration: {duration}s
- Pages visited: {pages}

## Event Timeline
{events_timeline}

## Console Errors
{console_errors}

## Network Failures
{network_failures}

Identify concrete UX issues from this session. For each issue found, classify it as one of these types:
- rage_click: Rapid repeated clicks on same element indicating frustration
- dead_click: Click with no page response (element not interactive)
- error_state: User encounters JS error or failed API call
- slow_page: Page load > 3s
- form_abandonment: User starts form but doesn't submit
- navigation_confusion: User goes back/forth between pages repeatedly
- broken_element: Click on element that should work but doesn't
- api_failure: Network request returns 4xx/5xx error

Severity levels:
- critical: App crash, data loss, complete feature failure
- high: Repeated rage clicks, failed form submission, blocking errors
- medium: Dead clicks, slow loads, confusing navigation
- low: Minor UI glitches, single dead click, slight delays

Respond ONLY with valid JSON (no markdown, no code blocks):
{{
  "issues": [
    {{
      "type": "rage_click|dead_click|error_state|slow_page|form_abandonment|navigation_confusion|broken_element|api_failure",
      "severity": "critical|high|medium|low",
      "title": "Short descriptive title",
      "description": "What happened and why it's a problem for the user",
      "affected_element": "CSS selector or element description",
      "user_journey": ["Step 1: User did X", "Step 2: User did Y"],
      "technical_details": "Relevant technical context (errors, status codes, etc.)"
    }}
  ]
}}

If no issues are found, return: {{"issues": []}}
"""

USER_JOURNEY_PROMPT = """You are a UX researcher. Given a timeline of user actions in a web application and a list of bugs found during the session, write a brief user journey for each bug.

A user journey is 3-6 short steps describing what the user was doing BEFORE encountering the bug. Write from the user's perspective. Be concise and non-technical — no CSS selectors, no HTTP status codes, no DOM details. Use plain language a product manager would understand.

## User Activity Timeline
{activity_timeline}

## Bugs Found
{issues_list}

Respond ONLY with valid JSON (no markdown, no code blocks):
{{"journeys": [["Step 1: ...", "Step 2: ...", ...], ...]}}

Each inner array corresponds to the bug at the same index. If you cannot determine the journey for a bug, return ["User was browsing the application"].
"""


def _format_timestamp(ms: int, base_ms: int) -> str:
    """Format a millisecond epoch as a relative mm:ss offset from *base_ms*."""
    delta = max(0, ms - base_ms)
    t = timedelta(milliseconds=delta)
    total_seconds = int(t.total_seconds())
    minutes, seconds = divmod(total_seconds, 60)
    return f"{minutes}:{seconds:02d}"


def _build_activity_timeline(streams: SessionStreams) -> str:
    """Merge navigation + click/input interactions into a single chronological timeline."""
    entries: list[tuple[int, str]] = []

    for nav in streams.navigation[:50]:
        entries.append((nav.timestamp, f"Navigated to {nav.url}"))

    for inter in streams.interactions:
        if inter.interaction_type not in ("click", "input"):
            continue
        if inter.interaction_type == "click":
            label = f'Clicked "{inter.text}"' if inter.text else "Clicked on element"
        else:
            label = f'Typed "{inter.text}"' if inter.text else "Typed in a field"
        entries.append((inter.timestamp, label))
        if len(entries) >= 130:
            break

    if not entries:
        return "No user activity recorded"

    entries.sort(key=lambda e: e[0])
    base_ms = entries[0][0]
    return "\n".join(
        f"[{_format_timestamp(ts, base_ms)}] {label}"
        for ts, label in entries
    )


def _parse_event_ts(value: str) -> datetime | None:
    """Best-effort parse of an ISO timestamp string from PostHog events."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None


def _format_relative_ts(ts: datetime | None, base: datetime | None) -> str:
    """Return a relative mm:ss label. Falls back to '?' on bad input."""
    if ts is None or base is None:
        return "?"
    delta = max(0, (ts - base).total_seconds())
    minutes, seconds = divmod(int(delta), 60)
    return f"{minutes}:{seconds:02d}"


def _strip_query(url: str) -> str:
    """Strip query string and fragment from a URL to save prompt tokens."""
    try:
        parsed = urlparse(url)
        return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))
    except Exception:
        return url


class SessionAnalyzer:
    def __init__(self):
        self.client = create_llm_client()

    def format_events_timeline(self, events: list) -> str:
        """Format recording events into a readable timeline with relative timestamps."""
        capped = events[:100]
        if not capped:
            return "No events recorded"

        first_ts = _parse_event_ts(capped[0].get("timestamp", ""))

        lines = []
        for event in capped:
            ts = _parse_event_ts(event.get("timestamp", ""))
            rel = _format_relative_ts(ts, first_ts)
            event_type = event.get("event", event.get("type", "unknown"))
            properties = event.get("properties", {})

            if event_type == "$pageview":
                url = properties.get("$current_url", "unknown page")
                lines.append(f"[{rel}] PAGE VIEW: {url}")
            elif event_type == "$rageclick":
                element = properties.get("$el_text", properties.get("tag_name", "unknown"))
                lines.append(f"[{rel}] RAGE CLICK on: {element}")
            elif event_type == "$dead_click":
                element = properties.get("$el_text", properties.get("tag_name", "unknown"))
                lines.append(f"[{rel}] DEAD CLICK on: {element}")
            elif event_type == "$autocapture":
                action = properties.get("$event_type", "click")
                element = properties.get("$el_text", properties.get("tag_name", ""))
                if element:
                    lines.append(f"[{rel}] {action.upper()}: {element}")
            elif event_type == "$exception":
                message = properties.get("$exception_message", "Unknown error")[:200]
                lines.append(f"[{rel}] EXCEPTION: {message}")
            elif event_type == "$web_vitals":
                name = properties.get("$web_vitals_name", "")
                value = properties.get("$web_vitals_value", "")
                lines.append(f"[{rel}] WEB VITAL {name}: {value}")
            else:
                lines.append(f"[{rel}] {event_type}")

        return "\n".join(lines)

    def extract_console_errors(self, events: list) -> str:
        """Extract console errors from events, truncating long messages."""
        errors = []
        for event in events:
            if event.get("event") == "$exception":
                props = event.get("properties", {})
                msg = props.get("$exception_message", "")
                source = props.get("$exception_source", "")
                if msg:
                    msg = msg[:200]
                    errors.append(f"- {msg}" + (f" (source: {source})" if source else ""))

            if event.get("type") == "console" or event.get("event") == "$console_log":
                props = event.get("properties", {})
                level = props.get("level", "")
                if level in ("error", "warn"):
                    payload = props.get("payload", [""])[0] if isinstance(props.get("payload"), list) else str(props.get("payload", ""))
                    errors.append(f"- [{level.upper()}] {payload[:200]}")

        return "\n".join(errors[:20]) if errors else "None"

    def extract_network_failures(self, events: list) -> str:
        """Extract failed network requests, stripping query params to save tokens."""
        failures = []
        for event in events:
            props = event.get("properties", {})

            if event.get("event") in ("$network_request", "$performance_event"):
                status_code = props.get("$status_code", props.get("status", 0))
                url = props.get("$url", props.get("name", ""))
                method = props.get("$method", "GET")

                if isinstance(status_code, int) and status_code >= 400:
                    short_url = _strip_query(url) if url else url
                    failures.append(f"- {method} {short_url} → {status_code}")

        return "\n".join(failures[:20]) if failures else "None"

    def extract_frustration_signals(self, events: list) -> str:
        """Summarize frustration signals from events."""
        rage_clicks = []
        dead_clicks = []

        for event in events:
            props = event.get("properties", {})
            if event.get("event") == "$rageclick":
                element = props.get("$el_text", props.get("tag_name", "unknown element"))
                rage_clicks.append(element)
            elif event.get("event") == "$dead_click":
                element = props.get("$el_text", props.get("tag_name", "unknown element"))
                dead_clicks.append(element)

        lines = []
        if rage_clicks:
            lines.append(f"- Rage clicks: {len(rage_clicks)} occurrences on: {', '.join(set(rage_clicks[:5]))}")
        if dead_clicks:
            lines.append(f"- Dead clicks: {len(dead_clicks)} occurrences on: {', '.join(set(dead_clicks[:5]))}")
        if not lines:
            lines.append("- No explicit frustration signals detected")

        return "\n".join(lines)

    async def analyze_session(self, session_id: str, recording_data: dict, events: list) -> list:
        """Analyze a session using LLM and return detected issues."""
        duration = recording_data.get("recording_duration", 0)
        pages = ", ".join([
            e.get("properties", {}).get("$current_url", "")
            for e in events if e.get("event") == "$pageview"
        ][:10]) or "Unknown"

        prompt = ANALYSIS_PROMPT.format(
            duration=round(duration),
            pages=pages,
            events_timeline=self.format_events_timeline(events),
            console_errors=self.extract_console_errors(events),
            network_failures=self.extract_network_failures(events),
        )

        try:
            content = await self.client.generate(prompt)
            parsed = json.loads(content)
            return parsed.get("issues", [])

        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse AI response for session {session_id}: {e}")
            return []
        except Exception as e:
            logger.error(f"AI analysis failed for session {session_id}: {e}")
            return []

    async def generate_user_journeys(
        self,
        streams: SessionStreams,
        issue_dicts: list[dict],
    ) -> list[list[str]]:
        """Generate a user journey for each heuristic issue via a lightweight LLM call.

        Returns a list of journey step arrays, one per issue_dict (same order).
        On failure returns empty lists so issue creation is never blocked.
        """
        empty = [[] for _ in issue_dicts]

        activity_timeline = _build_activity_timeline(streams)
        if activity_timeline == "No user activity recorded":
            return empty

        issues_list_lines: list[str] = []
        base_ms = streams.navigation[0].timestamp if streams.navigation else 0
        for idx, issue in enumerate(issue_dicts):
            ts = (issue.get("technical_details") or {}).get("evidence", {}).get("timestamp")
            ts_label = f" [{_format_timestamp(ts, base_ms)}]" if ts else ""
            issues_list_lines.append(f'{idx + 1}.{ts_label} "{issue.get("title", "Unknown issue")}"')

        prompt = USER_JOURNEY_PROMPT.format(
            activity_timeline=activity_timeline,
            issues_list="\n".join(issues_list_lines),
        )

        try:
            content = await self.client.generate(prompt)
            parsed = json.loads(content)
            journeys = parsed.get("journeys", [])
            if not isinstance(journeys, list) or len(journeys) != len(issue_dicts):
                logger.warning(
                    "LLM returned %d journeys but expected %d, falling back to empty",
                    len(journeys) if isinstance(journeys, list) else 0,
                    len(issue_dicts),
                )
                return empty
            return [j if isinstance(j, list) else [] for j in journeys]

        except json.JSONDecodeError as e:
            logger.warning("Failed to parse user journey LLM response: %s", e)
            return empty
        except Exception as e:
            logger.warning("User journey LLM call failed: %s", e)
            return empty
