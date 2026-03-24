"""Optional video validation for blocking exceptions.

When the event-based summary flags an exception as "blocking", this module
generates a short video clip around the flagged timestamp and sends it to a
multimodal LLM to confirm or deny the issue actually affected the user.

Gated behind EVENT_PIPELINE_VIDEO_VALIDATION_ENABLED.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Optional

import sentry_sdk
from google.genai import Client as GenAIClient
from google.genai import types

from .constants import (
    SECONDS_BEFORE_EVENT_FOR_VALIDATION_VIDEO,
    VALIDATION_VIDEO_PLAYBACK_SPEED,
    VIDEO_VALIDATION_MODEL,
)
from .summary_models import ExceptionSeverity, KeyAction, SingleSessionSummary

logger = logging.getLogger(__name__)


VALIDATION_SYSTEM_PROMPT = """\
You are a QA analyst reviewing a short video clip of a user session.
The clip starts a few seconds before a suspected blocking error and lasts
about 12 seconds.

Your job: determine whether the error actually impacted the user's experience.

Return JSON:
```json
{
  "actually_blocking": true | false,
  "explanation": "Brief explanation of what you observed"
}
```

- true = the user was clearly stuck, saw an error, or could not proceed.
- false = the user continued normally; the error was invisible or recovered.
"""


async def validate_blocking_exceptions(
    gemini_client: GenAIClient,
    summary: SingleSessionSummary,
    blob_events: list,
    session_id: str,
    event_id_to_timestamp_ms: dict[str, int],
    output_dir: Path,
) -> SingleSessionSummary:
    """Validate each blocking exception in the summary via short video clips.

    Modifies the summary in-place: downgrades ``blocking`` to ``non-blocking``
    when the video shows the user was unaffected.

    Returns the (possibly modified) summary.
    """
    from app.services.llm_client import start_span

    blocking_actions = _find_blocking_actions(summary)
    if not blocking_actions:
        return summary

    logger.info(
        "Video validation [%s]: validating %d blocking exceptions",
        session_id, len(blocking_actions),
    )

    with start_span(name="validate_blocking_exceptions"):
        for seg_idx, action_idx, action in blocking_actions:
            ts_ms = _resolve_event_timestamp_ms(action.event_id, event_id_to_timestamp_ms)
            if ts_ms is None:
                logger.warning(
                    "Video validation [%s]: no timestamp for event %s, skipping",
                    session_id, action.event_id,
                )
                continue

            try:
                clip_paths = await _generate_clip(
                    blob_events=blob_events,
                    timestamp_ms=ts_ms,
                    session_id=session_id,
                    output_dir=output_dir,
                )
                if not clip_paths:
                    continue

                clip_path = clip_paths[0].path
                is_blocking = await _validate_clip(gemini_client, clip_path, action.description)

                if not is_blocking:
                    logger.info(
                        "Video validation [%s]: downgrading event %s from blocking to non-blocking",
                        session_id, action.event_id,
                    )
                    summary.segments[seg_idx].key_actions[action_idx].exception = (
                        ExceptionSeverity.NON_BLOCKING
                    )

            except Exception as exc:
                sentry_sdk.capture_exception(exc)
                logger.warning(
                    "Video validation [%s]: failed for event %s — %s",
                    session_id, action.event_id, exc,
                )

    return summary


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------

def _find_blocking_actions(
    summary: SingleSessionSummary,
) -> list[tuple[int, int, KeyAction]]:
    """Return (segment_index, action_index, action) for all blocking exceptions."""
    results: list[tuple[int, int, KeyAction]] = []
    for seg_idx, segment in enumerate(summary.segments):
        for act_idx, action in enumerate(segment.key_actions):
            if action.exception == ExceptionSeverity.BLOCKING:
                results.append((seg_idx, act_idx, action))
    return results


def _resolve_event_timestamp_ms(
    event_id: str,
    event_id_to_timestamp_ms: dict[str, int],
) -> Optional[int]:
    """Look up the absolute epoch-ms timestamp for a deterministic event_id."""
    return event_id_to_timestamp_ms.get(event_id)


async def _generate_clip(
    blob_events: list,
    timestamp_ms: int,
    session_id: str,
    output_dir: Path,
) -> list:
    """Generate a short video clip around the given timestamp.

    Uses record_session_clips which records a window of
    [-window_ms, +window_ms] around the timestamp.
    """
    from src.posthog_pipeline.rendering.video_capture import record_session_clips

    output_dir.mkdir(parents=True, exist_ok=True)
    window_ms = SECONDS_BEFORE_EVENT_FOR_VALIDATION_VIDEO * 1000

    try:
        results = await record_session_clips(
            blob_events=blob_events,
            timestamps_ms=[timestamp_ms],
            output_dir=output_dir,
            session_id=f"{session_id}_validate",
            window_ms=window_ms,
            speed=VALIDATION_VIDEO_PLAYBACK_SPEED,
        )
        return [r for r in results if r.path.exists() and r.path.stat().st_size > 500]
    except Exception as exc:
        logger.warning("Clip generation failed for %s: %s", session_id, exc)
        return []


async def _validate_clip(
    client: GenAIClient,
    clip_path: Path,
    issue_description: str,
) -> bool:
    """Send a clip to Gemini multimodal and return True if genuinely blocking."""
    import json
    from app.services.llm_client import start_span

    video_bytes = clip_path.read_bytes()
    mime = "video/webm" if clip_path.suffix == ".webm" else "video/mp4"

    prompt = (
        f"The event-based analysis flagged this moment as a BLOCKING error:\n"
        f"\"{issue_description}\"\n\n"
        f"Watch the video clip and determine: did this error actually block the "
        f"user from continuing their task?"
    )

    parts = [
        types.Part.from_bytes(data=video_bytes, mime_type=mime),
        types.Part.from_text(text=prompt),
    ]

    with start_span(name="validate_video_clip"):
        response = await asyncio.to_thread(
            client.models.generate_content,
            model=VIDEO_VALIDATION_MODEL,
            contents=parts,
            config=types.GenerateContentConfig(
                temperature=0,
                system_instruction=VALIDATION_SYSTEM_PROMPT,
                response_mime_type="application/json",
            ),
        )

    raw = (response.text or "").strip()
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0]

    try:
        data = json.loads(raw)
        return bool(data.get("actually_blocking", True))
    except (json.JSONDecodeError, ValueError):
        logger.warning("Video validation: failed to parse response, assuming blocking")
        return True
