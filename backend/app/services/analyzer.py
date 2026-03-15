import json
import logging
from typing import Optional

import anthropic
from braintrust import init_logger, wrap_anthropic

from app.config import settings

logger = logging.getLogger(__name__)

if settings.BRAINTRUST_API_KEY:
    bt_logger = init_logger(project="flick", api_key=settings.BRAINTRUST_API_KEY)
else:
    bt_logger = init_logger(project="flick")


ANALYSIS_PROMPT = """You are a UX analyst. Analyze this user session from a web application and identify UX issues.

## Session Metadata
- Session ID: {session_id}
- Duration: {duration}s
- Pages visited: {pages}

## Event Timeline
{events_timeline}

## Console Errors
{console_errors}

## Network Failures
{network_failures}

## Frustration Signals
{frustration_signals}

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


class SessionAnalyzer:
    def __init__(self):
        self.client = wrap_anthropic(
            anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY)
        )

    def format_events_timeline(self, events: list) -> str:
        """Format recording events into a readable timeline."""
        lines = []
        for event in events[:100]:  # Limit to 100 events to stay within context
            timestamp = event.get("timestamp", "")
            event_type = event.get("event", event.get("type", "unknown"))
            properties = event.get("properties", {})

            if event_type == "$pageview":
                url = properties.get("$current_url", "unknown page")
                lines.append(f"[{timestamp}] PAGE VIEW: {url}")
            elif event_type == "$rageclick":
                element = properties.get("$el_text", properties.get("tag_name", "unknown"))
                lines.append(f"[{timestamp}] RAGE CLICK on: {element}")
            elif event_type == "$dead_click":
                element = properties.get("$el_text", properties.get("tag_name", "unknown"))
                lines.append(f"[{timestamp}] DEAD CLICK on: {element}")
            elif event_type == "$autocapture":
                action = properties.get("$event_type", "click")
                element = properties.get("$el_text", properties.get("tag_name", ""))
                if element:
                    lines.append(f"[{timestamp}] {action.upper()}: {element}")
            elif event_type == "$exception":
                message = properties.get("$exception_message", "Unknown error")
                lines.append(f"[{timestamp}] EXCEPTION: {message}")
            elif event_type == "$web_vitals":
                name = properties.get("$web_vitals_name", "")
                value = properties.get("$web_vitals_value", "")
                lines.append(f"[{timestamp}] WEB VITAL {name}: {value}")
            else:
                lines.append(f"[{timestamp}] {event_type}")

        return "\n".join(lines) if lines else "No events recorded"

    def extract_console_errors(self, events: list) -> str:
        """Extract console errors from events."""
        errors = []
        for event in events:
            if event.get("event") == "$exception":
                props = event.get("properties", {})
                msg = props.get("$exception_message", "")
                source = props.get("$exception_source", "")
                if msg:
                    errors.append(f"- {msg}" + (f" (source: {source})" if source else ""))

            # Also check for console log events
            if event.get("type") == "console" or event.get("event") == "$console_log":
                props = event.get("properties", {})
                level = props.get("level", "")
                if level in ("error", "warn"):
                    payload = props.get("payload", [""])[0] if isinstance(props.get("payload"), list) else str(props.get("payload", ""))
                    errors.append(f"- [{level.upper()}] {payload}")

        return "\n".join(errors[:20]) if errors else "None"

    def extract_network_failures(self, events: list) -> str:
        """Extract failed network requests from events."""
        failures = []
        for event in events:
            props = event.get("properties", {})

            # Check for network request events
            if event.get("event") in ("$network_request", "$performance_event"):
                status_code = props.get("$status_code", props.get("status", 0))
                url = props.get("$url", props.get("name", ""))
                method = props.get("$method", "GET")

                if isinstance(status_code, int) and status_code >= 400:
                    failures.append(f"- {method} {url} → {status_code}")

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
        """Analyze a session using Claude AI and return detected issues."""
        duration = recording_data.get("recording_duration", 0)
        pages = ", ".join([
            e.get("properties", {}).get("$current_url", "")
            for e in events if e.get("event") == "$pageview"
        ][:10]) or "Unknown"

        prompt = ANALYSIS_PROMPT.format(
            session_id=session_id,
            duration=round(duration),
            pages=pages,
            events_timeline=self.format_events_timeline(events),
            console_errors=self.extract_console_errors(events),
            network_failures=self.extract_network_failures(events),
            frustration_signals=self.extract_frustration_signals(events),
        )

        try:
            response = self.client.messages.create(
                model="claude-sonnet-4-20250514",
                max_tokens=4096,
                messages=[{"role": "user", "content": prompt}],
            )
            content = response.content[0].text.strip()

            # Parse JSON response
            parsed = json.loads(content)
            return parsed.get("issues", [])

        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse AI response for session {session_id}: {e}")
            return []
        except Exception as e:
            logger.error(f"AI analysis failed for session {session_id}: {e}")
            return []
