"""Custom Session Rules Pipeline.

Replaces the generic LLM epoch selection with event-driven POIs and
injects user-defined verification prompts into the video analysis step.

Reuses:
  - Session ingestion (shared with generic pipeline)
  - Video clip recording infrastructure
  - Gemini video analysis (with custom prompt)
  - Issue creation and publishing
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any, Optional

import sentry_sdk

from app.config import settings as app_settings
from app.services.llm_client import create_gemini_genai_client
from src.posthog_pipeline.extraction.models import SessionStreams
from src.posthog_pipeline.extraction.pipeline import extract_all_streams
from src.posthog_pipeline.ingestion.orchestrator import SessionIngestionResult
from src.posthog_pipeline.verification.epoch_selector import Epoch
from src.posthog_pipeline.verification.video_analyzer import (
    VideoIssue,
    analyze_video_clip,
    ClipAnalysisResult,
)

logger = logging.getLogger(__name__)

CLIP_SPEED = 4


@dataclass
class MatchedRule:
    rule_id: str
    rule_name: str
    posthog_event_name: str
    property_filters: dict
    verification_prompt: str
    window_before_ms: int
    window_after_ms: int
    output_categories: list[str] | None = None


@dataclass
class RuleMatch:
    rule: MatchedRule
    event_timestamp_ms: int
    event_properties: dict


@dataclass
class CustomRulePipelineResult:
    issues: list[dict[str, Any]]
    clip_summaries: list[str]


def match_session_events_to_rules(
    events: list[dict[str, Any]] | None,
    rules: list[MatchedRule],
    session_start_ms: int | None,
) -> list[RuleMatch]:
    """Check if any session events match active custom rules.

    Returns the first match per rule (one POI per rule).
    """
    if not events or not rules:
        return []

    matches: list[RuleMatch] = []
    matched_rule_ids: set[str] = set()

    for event in events:
        event_name = event.get("event", "")
        event_props = event.get("properties", {})

        for rule in rules:
            if rule.rule_id in matched_rule_ids:
                continue
            if event_name != rule.posthog_event_name:
                continue
            if not _properties_match(event_props, rule.property_filters):
                continue

            event_ts = _event_to_session_relative_ms(event, session_start_ms)
            if event_ts is None:
                continue

            matches.append(RuleMatch(
                rule=rule,
                event_timestamp_ms=event_ts,
                event_properties=event_props,
            ))
            matched_rule_ids.add(rule.rule_id)

    return matches


def _properties_match(event_props: dict, filters: dict) -> bool:
    """Check if event properties satisfy all filter key-value pairs."""
    if not filters:
        return True
    for key, expected_value in filters.items():
        actual_value = event_props.get(key)
        if isinstance(expected_value, list):
            if actual_value not in expected_value:
                return False
        elif str(actual_value) != str(expected_value):
            return False
    return True


def _event_to_session_relative_ms(
    event: dict,
    session_start_ms: int | None,
) -> int | None:
    """Convert an event timestamp to session-relative milliseconds."""
    from datetime import datetime

    raw_ts = event.get("timestamp")
    if not raw_ts:
        return None

    try:
        if isinstance(raw_ts, (int, float)):
            event_epoch_ms = int(raw_ts)
        else:
            dt = datetime.fromisoformat(str(raw_ts).replace("Z", "+00:00"))
            event_epoch_ms = int(dt.timestamp() * 1000)
    except (ValueError, TypeError, AttributeError):
        return None

    if session_start_ms is not None:
        return max(0, event_epoch_ms - session_start_ms)
    return event_epoch_ms


DEFAULT_CATEGORIES = ["broken_flow", "ux_confusion", "performance_block", "silent_failure", "abandoned_journey", "repeated_friction"]

_CUSTOM_RULE_PROMPT_TEMPLATE = """\
You are a senior QA analyst reviewing a video recording of a real user session
on a web application. The video is played at 4x speed, so 1 second of video
corresponds to 4 seconds of real user time.

## Timestamp reporting
Report `video_timestamp_s` as the exact second mark in the video where you
observe the issue. Do NOT multiply or adjust for playback speed.

## Your task
You are verifying a specific user action based on a custom rule defined by the
product team. The rule says:

{verification_prompt}

## What to check
Watch the video carefully and verify whether the expected outcome described
above actually happened. Report issues ONLY if:
1. The expected state did NOT appear (e.g. wrong values, wrong labels)
2. An error or unexpected behavior occurred during or after the action
3. The UI is clearly inconsistent with what the rule expects

## Issue Categories
{categories_section}

## Severity Levels
- CRITICAL: The verification completely failed — the expected state is wrong.
- WARNING: Partial mismatch or ambiguous result that needs investigation.
- INFO: Minor cosmetic issue that doesn't affect the core verification.

## CRITICAL RULE — Visual evidence required
You can ONLY report what you can visually verify in the video. If you cannot
see the problem on screen, do not report it.

## Grouping Key Format
    {{category}}::{{element_identifier}}::{{qualifier}}

Where category is the lowercase issue type. Examples:
- "broken_flow::onboarding-modal::500-error"
- "drop_off::onboarding::step-2"

## Output format
Return a JSON object:
```json
{{
  "issues": [
    {{
      "type": "{type_example}",
      "severity": "critical|warning|info",
      "title": "Short descriptive title",
      "description": "What you observed vs what was expected",
      "video_timestamp_s": 45.5,
      "affected_element": "Element on screen",
      "grouping_key": "category::element::qualifier",
      "page_pattern": "/page-url",
      "user_journey": ["Step 1", "Step 2"],
      "technical_details": "Any technical observations"
    }}
  ],
  "summary": "Brief verification result"
}}
```

If the verification passes (everything looks correct):
```json
{{"issues": [], "summary": "Verification passed: [brief description of what was confirmed]"}}
```
"""

_DEFAULT_CATEGORIES_SECTION = """\
Use one of these categories for any issue found:

### BROKEN_FLOW
A technical failure occurred. Example: error modal, blank page, failed API call.

### UX_CONFUSION
The UI is ambiguous or misleading. Example: plan label says "Free" but credits show the paid amount.

### PERFORMANCE_BLOCK
The application is so slow the user is blocked while waiting.

### SILENT_FAILURE
The action appears to succeed but the outcome is incorrect.

### ABANDONED_JOURNEY
The user started a multi-step flow and left before completing it.

### REPEATED_FRICTION
The user completed their task but with visible difficulty (rage clicks, repeated corrections)."""


def _build_custom_categories_section(categories: list[str]) -> str:
    lines = ["Use EXACTLY one of these user-defined categories for the `type` field:\n"]
    for cat in categories:
        snake = cat.lower().replace(" ", "_").replace("-", "_")
        lines.append(f"- **{snake}**")
    lines.append("\nUse the category name exactly as listed above (lowercase with underscores).")
    return "\n".join(lines)


def build_custom_rule_system_prompt(
    verification_prompt: str,
    output_categories: list[str] | None = None,
) -> str:
    if output_categories and len(output_categories) > 0:
        categories_section = _build_custom_categories_section(output_categories)
        type_example = output_categories[0].lower().replace(" ", "_").replace("-", "_")
    else:
        categories_section = _DEFAULT_CATEGORIES_SECTION
        type_example = "broken_flow"

    return _CUSTOM_RULE_PROMPT_TEMPLATE.format(
        verification_prompt=verification_prompt,
        categories_section=categories_section,
        type_example=type_example,
    )


async def run_custom_rule_pipeline(
    ingestion_result: SessionIngestionResult,
    events: list[dict[str, Any]] | None,
    session_duration: float,
    session_start_ms: int | None,
    session_id: str,
    project_id: str,
    rule_match: RuleMatch,
    *,
    streams: SessionStreams | None = None,
    product_context: str | None = None,
) -> CustomRulePipelineResult:
    """Run the custom rule pipeline for a single session + rule match.

    Skips LLM epoch selection — uses the matched event timestamp as the POI.
    Injects the rule's verification prompt into the video analysis.
    """
    from src.posthog_pipeline.rendering.video_capture import (
        convert_webm_to_mp4,
        record_session_clips,
    )
    from pathlib import Path
    import shutil

    rule = rule_match.rule

    logger.info(
        "Custom rule pipeline [%s]: rule=%s, event=%s at %dms",
        session_id, rule.rule_name, rule.posthog_event_name,
        rule_match.event_timestamp_ms,
    )

    # Step 1: Create epoch from the matched event timestamp
    epoch = Epoch(
        replay_timestamp_ms=rule_match.event_timestamp_ms,
        reason=f"Custom rule '{rule.rule_name}': matched event '{rule.posthog_event_name}'",
        suspected_issue=rule.verification_prompt[:200],
    )

    # Step 2: Calculate asymmetric clip window
    # Shift the center to achieve the desired asymmetric window:
    #   center = event_ts + (window_after - window_before) / 2
    #   half_window = (window_before + window_after) / 2
    window_before = rule.window_before_ms
    window_after = rule.window_after_ms
    center_offset_ms = (window_after - window_before) // 2
    half_window_ms = (window_before + window_after) // 2

    shifted_epoch_ms = rule_match.event_timestamp_ms + center_offset_ms

    # Convert to absolute timestamp for clip recording
    absolute_ts = (session_start_ms or 0) + shifted_epoch_ms

    # Step 3: Record video clip
    output_dir = Path(app_settings.VIDEO_OUTPUT_DIR) / f"{session_id}_custom_rule"
    output_dir.mkdir(parents=True, exist_ok=True)

    try:
        recording_results = await record_session_clips(
            blob_events=ingestion_result.blob_events,
            timestamps_ms=[absolute_ts],
            output_dir=output_dir,
            session_id=session_id,
            window_ms=half_window_ms,
            speed=CLIP_SPEED,
        )
    except Exception as e:
        sentry_sdk.capture_exception(e)
        logger.exception("Custom rule pipeline [%s]: clip recording failed", session_id)
        return CustomRulePipelineResult(issues=[], clip_summaries=[])

    if not recording_results:
        logger.warning("Custom rule pipeline [%s]: no clips produced", session_id)
        return CustomRulePipelineResult(issues=[], clip_summaries=[])

    rec = recording_results[0]
    video_path = rec.path
    raw_time_mapping = rec.time_mapping

    if video_path.suffix == ".webm":
        try:
            video_path = await convert_webm_to_mp4(video_path, remove_webm=True)
        except RuntimeError:
            logger.warning("ffmpeg not available, using WebM: %s", video_path.name)

    # Convert time mapping to session-relative
    time_mapping = None
    if raw_time_mapping and session_start_ms is not None:
        time_mapping = [
            (video_s, max(0, abs_ts - session_start_ms))
            for video_s, abs_ts in raw_time_mapping
        ]

    # Step 4: Video analysis with custom prompt
    gemini_client = create_gemini_genai_client(app_settings.GEMINI_API_KEY)

    prompt_context = rule.verification_prompt
    if product_context:
        prompt_context = f"{product_context}\n\n{rule.verification_prompt}"

    system_prompt = build_custom_rule_system_prompt(
        verification_prompt=prompt_context,
        output_categories=rule.output_categories,
    )

    session_duration_ms = int(session_duration * 1000) if session_duration else None
    clip_start_rel = shifted_epoch_ms - half_window_ms

    clip_result = await _analyze_clip_with_custom_prompt(
        gemini_client=gemini_client,
        video_path=video_path,
        epoch=epoch,
        clip_start_ms=max(0, clip_start_rel),
        system_prompt=system_prompt,
        time_mapping=time_mapping,
        session_duration_ms=session_duration_ms,
    )

    # Step 5: Convert VideoIssues to issue dicts
    issue_dicts = []
    for vi in clip_result.issues:
        issue_dicts.append({
            "type": vi.type,
            "severity": vi.severity,
            "title": vi.title,
            "description": vi.description,
            "replay_timestamp_ms": vi.replay_timestamp_ms,
            "affected_element": vi.affected_element,
            "grouping_key": vi.grouping_key,
            "page_pattern": vi.page_pattern,
            "user_journey": vi.user_journey or [],
            "technical_details": vi.technical_details or "",
        })

    clip_summaries = [clip_result.summary] if clip_result.summary else []

    # Keep videos locally for debugging (session_videos/ is gitignored)
    logger.info("Custom rule pipeline [%s]: video kept at %s", session_id, output_dir)

    logger.info(
        "Custom rule pipeline [%s]: found %d issues, rule=%s",
        session_id, len(issue_dicts), rule.rule_name,
    )

    return CustomRulePipelineResult(issues=issue_dicts, clip_summaries=clip_summaries)


async def _analyze_clip_with_custom_prompt(
    gemini_client: Any,
    video_path: Any,
    epoch: Epoch,
    clip_start_ms: int,
    system_prompt: str,
    time_mapping: list[tuple[float, int]] | None = None,
    session_duration_ms: int | None = None,
) -> ClipAnalysisResult:
    """Analyze a video clip using a custom system prompt.

    Reuses the Gemini upload + parsing logic from video_analyzer but with
    the custom rule prompt instead of the generic one.
    """
    import json
    import time
    from pathlib import Path
    from google.genai import types

    from src.posthog_pipeline.verification.video_analyzer import (
        _upload_and_wait,
        _interpolate_replay_time,
        GEMINI_MODEL,
    )

    if not video_path.exists() or video_path.stat().st_size < 10_000:
        return ClipAnalysisResult(issues=[], summary="")

    uploaded_file = await _upload_and_wait(gemini_client, video_path)

    try:
        response = await asyncio.to_thread(
            gemini_client.models.generate_content,
            model=GEMINI_MODEL,
            contents=[
                uploaded_file,
                "Analyze this session replay video clip according to the custom verification rule. "
                "The video plays at 4x speed. Only report issues you can visually confirm.",
            ],
            config=types.GenerateContentConfig(
                temperature=0,
                system_instruction=system_prompt,
                response_mime_type="application/json",
            ),
        )
    finally:
        try:
            await asyncio.to_thread(gemini_client.files.delete, name=uploaded_file.name)
        except Exception as e:
            logger.debug("Failed to delete uploaded file %s: %s", uploaded_file.name, e)

    raw_text = response.text or ""
    try:
        cleaned = raw_text.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.split("\n", 1)[-1].rsplit("```", 1)[0]
        data = json.loads(cleaned)
    except (json.JSONDecodeError, ValueError) as e:
        logger.warning("Custom rule analysis: failed to parse Gemini response: %s", e)
        return ClipAnalysisResult(issues=[], summary="")

    clip_summary = ""
    if isinstance(data, list):
        raw_issues = data
    else:
        raw_issues = data.get("issues", [])
        clip_summary = data.get("summary", "")

    if not isinstance(raw_issues, list):
        return ClipAnalysisResult(issues=[], summary=clip_summary)

    issues: list[VideoIssue] = []
    for item in raw_issues:
        if not isinstance(item, dict):
            continue
        video_ts_s = item.get("video_timestamp_s", 0)
        if not isinstance(video_ts_s, (int, float)):
            video_ts_s = 0

        if time_mapping and len(time_mapping) >= 2:
            interpolated = _interpolate_replay_time(video_ts_s, time_mapping)
            if interpolated is not None:
                issue_replay_ts_ms = max(0, interpolated)
            else:
                real_offset_ms = int(video_ts_s * 4 * 1000)
                issue_replay_ts_ms = max(0, clip_start_ms + real_offset_ms)
        else:
            real_offset_ms = int(video_ts_s * 4 * 1000)
            issue_replay_ts_ms = max(0, clip_start_ms + real_offset_ms)

        if session_duration_ms and session_duration_ms > 0:
            issue_replay_ts_ms = min(issue_replay_ts_ms, session_duration_ms)

        issue_type = item.get("type", "unknown")
        title = (item.get("title") or "")[:500]
        if not title or issue_type == "unknown":
            continue

        issues.append(VideoIssue(
            type=issue_type,
            severity=item.get("severity", "warning"),
            title=title,
            description=item.get("description", ""),
            video_timestamp_s=video_ts_s,
            replay_timestamp_ms=issue_replay_ts_ms,
            affected_element=item.get("affected_element"),
            grouping_key=item.get("grouping_key"),
            page_pattern=item.get("page_pattern"),
            user_journey=item.get("user_journey"),
            technical_details=item.get("technical_details"),
        ))

    return ClipAnalysisResult(issues=issues, summary=clip_summary)
