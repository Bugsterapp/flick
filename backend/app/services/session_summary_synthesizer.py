"""Synthesize a structured session summary from clip-level Gemini summaries.

Takes the raw clip summaries plus session metadata and produces a structured
dict suitable for persisting as a SessionSummary row.
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from google.genai import Client as GenAIClient
from google.genai import types

logger = logging.getLogger(__name__)

GEMINI_MODEL = "gemini-3-flash-preview"

SESSION_SUMMARY_PROMPT = """\
You are a UX analyst summarizing a user session on a web application.
You are given per-clip summaries from a video analysis, plus session metadata.

Produce a structured JSON summary of the ENTIRE session.

## Input
- Clip summaries: observations from different parts of the session
- Session metadata: duration, pages visited, user info, issue count

## Output format
Return a JSON object:
```json
{{
  "summary_text": "2-3 sentence overall summary of what happened in this session",
  "pages_visited": [
    {{"url": "/page-path", "description": "Brief description of what user did here"}}
  ],
  "friction_points": [
    {{
      "page": "/page-path",
      "type": "rage_click|dead_click|error|confusion|slow_load|form_issue",
      "description": "What friction the user experienced"
    }}
  ],
  "drop_off_page": "/last-meaningful-page or null if session completed normally",
  "drop_off_reason": "Why the user likely left, or null",
  "user_sentiment": "smooth|confused|frustrated|blocked",
  "session_outcome": "completed|abandoned|error_exit"
}}
```

Be concise. Focus on facts observed, not speculation.
If clip summaries indicate no issues, reflect that — a smooth session is valid.
"""


async def synthesize_session_summary(
    gemini_client: GenAIClient,
    clip_summaries: list[str],
    session_metadata: dict[str, Any],
    issues_found: int,
) -> dict[str, Any]:
    """Synthesize clip summaries into a structured session summary via Gemini."""
    if not clip_summaries:
        return _empty_summary(session_metadata, issues_found)

    meta_lines = [
        f"Session duration: {session_metadata.get('duration', 'unknown')}s",
        f"Start URL: {session_metadata.get('start_url', 'unknown')}",
        f"Issues found: {issues_found}",
        f"Click count: {session_metadata.get('click_count', 0)}",
        f"Console errors: {session_metadata.get('console_error_count', 0)}",
    ]

    user_message = (
        "## Clip Summaries\n"
        + "\n".join(f"- Clip {i+1}: {s}" for i, s in enumerate(clip_summaries))
        + "\n\n## Session Metadata\n"
        + "\n".join(f"- {line}" for line in meta_lines)
    )

    try:
        response = await asyncio.to_thread(
            gemini_client.models.generate_content,
            model=GEMINI_MODEL,
            contents=[user_message],
            config=types.GenerateContentConfig(
                temperature=0,
                system_instruction=SESSION_SUMMARY_PROMPT,
                response_mime_type="application/json",
            ),
        )

        raw_text = response.text or ""
        cleaned = raw_text.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.split("\n", 1)[-1].rsplit("```", 1)[0]
        data = json.loads(cleaned)

        return {
            "summary_text": data.get("summary_text", ""),
            "pages_visited": data.get("pages_visited", []),
            "friction_points": data.get("friction_points", []),
            "drop_off_page": data.get("drop_off_page"),
            "drop_off_reason": data.get("drop_off_reason"),
            "user_sentiment": data.get("user_sentiment", "smooth"),
            "session_outcome": data.get("session_outcome", "completed"),
        }
    except Exception as e:
        logger.warning("Session summary synthesis failed: %s", e)
        return _fallback_summary(clip_summaries, session_metadata, issues_found)


def _empty_summary(
    session_metadata: dict[str, Any],
    issues_found: int,
) -> dict[str, Any]:
    return {
        "summary_text": "No clip data available for summary.",
        "pages_visited": [],
        "friction_points": [],
        "drop_off_page": None,
        "drop_off_reason": None,
        "user_sentiment": "smooth" if issues_found == 0 else "confused",
        "session_outcome": "completed",
    }


def _fallback_summary(
    clip_summaries: list[str],
    session_metadata: dict[str, Any],
    issues_found: int,
) -> dict[str, Any]:
    combined = " ".join(clip_summaries)
    sentiment = "smooth"
    if issues_found > 0:
        sentiment = "frustrated" if issues_found >= 2 else "confused"

    return {
        "summary_text": combined[:500] if combined else "Session analyzed, summary generation failed.",
        "pages_visited": [],
        "friction_points": [],
        "drop_off_page": None,
        "drop_off_reason": None,
        "user_sentiment": sentiment,
        "session_outcome": "completed" if issues_found == 0 else "abandoned",
    }
