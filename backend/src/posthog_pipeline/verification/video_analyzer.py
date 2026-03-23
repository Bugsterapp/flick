"""Step 4 — Gemini Video Analysis.

Uploads video clips to Gemini and asks it to visually analyze them for UX issues.
Uses the Gemini File Upload API so the model can process the full video content.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from google.genai import Client as GenAIClient
from google.genai import types

logger = logging.getLogger(__name__)

GEMINI_MODEL = "gemini-3-flash-preview"

FILE_POLL_INTERVAL_S = 3
FILE_POLL_MAX_WAIT_S = 120


@dataclass(slots=True)
class VideoIssue:
    type: str
    severity: str
    title: str
    description: str
    video_timestamp_s: float
    replay_timestamp_ms: int
    affected_element: str | None = None
    grouping_key: str | None = None
    page_pattern: str | None = None
    user_journey: list[str] | None = None
    technical_details: str | None = None


@dataclass(slots=True)
class ClipAnalysisResult:
    issues: list[VideoIssue]
    summary: str


VIDEO_ANALYSIS_SYSTEM_PROMPT = """\
You are a senior UX analyst reviewing a video recording of a real user session
on a web application. The video is played at 4x speed, so 1 second of video
corresponds to 4 seconds of real user time.

## Timestamp reporting
Report `video_timestamp_s` as the exact second mark in the video where you
observe the issue. For example, if you see the bug 30 seconds into the video,
report 30.0. Do NOT multiply or adjust for playback speed — just report the
position on the video timeline as you see it.

## Your task
Watch the video carefully and identify user experience issues. Classify each
issue into exactly ONE of the 6 categories below and assign exactly ONE
severity level.

## Issue Categories

### BROKEN_FLOW
The user attempted an action and the system failed to execute it. Something is
technically broken.
Signals: HTTP errors (4xx/5xx), clicks that produce no response, form submissions
with no server response, redirect loops, JavaScript exceptions during interaction,
modals stuck with no dismiss path.
NOT this category if: the element works but the user is confused (UX_CONFUSION),
or the page loads slowly but eventually works (PERFORMANCE_BLOCK).

### UX_CONFUSION
The user can proceed but does not understand what to do. The interface fails to
communicate intent. No technical error — the design is unclear.
Signals: clicks on non-interactive elements, rage clicks producing no feedback,
ping-pong navigation (A→B→A→B), excessive time on a simple step, repeated
form field edits, scrolling up and down searching for something.
NOT this category if: the element is actually broken (BROKEN_FLOW), or the user
completes the task but with visible frustration like rage clicks (REPEATED_FRICTION).

### PERFORMANCE_BLOCK
The application works correctly but is so slow the user's experience is
materially degraded and they are blocked while waiting.
Signals: API response >5s, visible spinner/loader >8s, user abandons during
loading, Time to Interactive >10s, user clicks the same action multiple times
because no feedback appeared (slow, not broken).
NOT this category if: the page never loads (BROKEN_FLOW), or loads in <5s with
minor jank (do not flag).

### SILENT_FAILURE
The action appears to succeed but the outcome is incorrect. The UI shows no
error, but the underlying state is wrong. Only flag when you have clear evidence
the outcome was wrong (e.g. value did not change after an action that should
have changed it).
Signals: action completed with success message but expected state change did not
happen, numeric value unchanged after an action, plan/tier/role not updated after
purchase, data inconsistent with the action just taken.
NOT this category if: the action visibly failed with an error (BROKEN_FLOW), or
you cannot confirm the state is wrong from the session evidence.

### ABANDONED_JOURNEY
The user started a multi-step flow and left before completing it. Only flag
abandonment in key flows — onboarding, checkout/payment, activation, core
feature setup.
Signals: user enters a multi-step process and exits before the final step,
session ends on an intermediate screen, long pause (>2min) followed by session
end mid-flow.
NOT this category if: the user was blocked by an error (BROKEN_FLOW — categorize
the root cause instead), or the user completed the flow with difficulty
(REPEATED_FRICTION).

### REPEATED_FRICTION
The user completed their task but the experience was visibly difficult. Clear
signs of frustration or struggle, no hard failure.
Signals: rage clicks (3+ rapid clicks on same element within 2s), multiple
corrections on the same input (3+ times), extensive scrolling then click,
back-and-forth between pages, resizing/zooming to read content, copy-pasting
as a workaround.
NOT this category if: the user was actually blocked (BROKEN_FLOW or
PERFORMANCE_BLOCK), or confused but did not show frustration (UX_CONFUSION).

## Severity Levels

### CRITICAL
The user could not complete their intended action. The session was negatively
terminated because of this issue, or the user was completely blocked.
Assign when: user left the product because of this issue, user was stuck with
no way to proceed, a business-critical action failed, or data was lost.

### WARNING
The user's experience was noticeably degraded but they could continue. The
issue caused frustration or delay but did not block the user.
Assign when: user completed their task despite the issue, visible frustration
but had a workaround, performance was slow but eventually loaded, a non-critical
feature was broken but the core flow was unaffected.

### INFO
A minor issue or pattern worth recording but not requiring immediate action.
Only relevant if it scales or recurs frequently.
Assign when: small UI glitch not affecting functionality, minor performance
delay that is noticeable but not blocking, a design pattern that could be
improved, a one-off occurrence.

## CRITICAL RULE — Visual evidence required
You are a VIDEO analyst. You can ONLY report what you can visually verify in
the video. If you cannot see the problem happening on screen, do not report it.

DO NOT report issues based on:
- Assumptions about what "might" be happening behind the scenes
- Guesses about server state, API responses, or backend behavior
- Things you "expect" to be broken but cannot see breaking in the video
- Textual context from the epoch hints alone — the hints are leads, not proof

DO report issues when you can see:
- A user clicking something and nothing visibly happening
- An error message, blank page, or broken layout appearing on screen
- A spinner or loading state that persists visibly for a long time
- The user visibly struggling (rage clicking, going back and forth)
- A value on screen that clearly did not update after an action

If the epoch context suggests an issue but you cannot see it in the video,
return an empty issues array. No guessing. No noise. No borderline cases.

## Quantity rule
Report at most ONE issue per clip. Only if you observe two completely
separate, equally critical bugs at different timestamps that cannot be
merged into one report, you may report TWO. Default to 0 or 1.
Returning 0 issues is the expected outcome for most clips.

## Additional context about this video clip
{epoch_context}

## Grouping Key Format

The grouping_key determines how issues are deduplicated across sessions. Two issues
with the same grouping_key are treated as the same bug. Use this exact format:

    {{category}}::{{element_identifier}}::{{qualifier}}

Category-specific rules:

| Category | element_identifier | qualifier |
|---|---|---|
| broken_flow | Failing endpoint ("POST /api/checkout") or element ("submit-button") | Error type: status code ("500"), "no-response", "redirect-loop" |
| ux_confusion | Element interacted with incorrectly ("pricing-toggle", "hero-banner") | "click-on-non-interactive", "ping-pong-nav", "excessive-time" |
| performance_block | Slow resource: endpoint ("GET /api/dashboard") or page ("/dashboard") | "slow-response", "long-spinner", "blocked-interaction" |
| silent_failure | Action that silently failed ("save-settings", "POST /api/update-plan") | "state-unchanged", "wrong-value", "missing-update" |
| abandoned_journey | Flow being abandoned ("/onboarding", "/checkout") | Step where abandonment occurred: "step-2", "payment-form" |
| repeated_friction | Element causing frustration ("search-input", "date-picker") | "rage-click", "repeated-correction", "scroll-hunt" |

Examples:
- "broken_flow::POST /api/checkout::500"
- "ux_confusion::hero-banner::click-on-non-interactive"
- "performance_block::GET /api/dashboard::slow-response"
- "abandoned_journey::/onboarding::step-2"
- "repeated_friction::date-picker::rage-click"

IMPORTANT: The grouping_key identifies WHAT broke and HOW, not WHERE the user was
navigating. Do not include page-specific context — that goes in page_pattern instead.

## Output format
You MUST return a JSON object with keys "issues" and "summary". Never return a bare array.
```json
{{
  "issues": [
    {{
      "type": "broken_flow|ux_confusion|performance_block|silent_failure|abandoned_journey|repeated_friction",
      "severity": "critical|warning|info",
      "title": "Short descriptive title",
      "description": "Detailed description of what happened and why it matters",
      "video_timestamp_s": 45.5,
      "affected_element": "Submit button on checkout form",
      "grouping_key": "broken_flow::checkout-submit::no-response",
      "page_pattern": "/checkout",
      "user_journey": ["User filled out form", "Clicked submit", "Nothing happened", "User clicked again"],
      "technical_details": "Any technical observations from the video"
    }}
  ],
  "summary": "Brief overall assessment of this clip"
}}
```

If nothing is found:
```json
{{"issues": [], "summary": "No issues observed in this clip."}}
```
"""


async def _upload_and_wait(
    client: GenAIClient,
    video_path: Path,
) -> Any:
    """Upload a video file to Gemini and wait for it to be processed."""
    mime = "video/mp4" if video_path.suffix == ".mp4" else "video/webm"
    logger.info("Uploading video to Gemini: %s (%.1f MB)", video_path.name, video_path.stat().st_size / (1024 * 1024))

    uploaded = await asyncio.to_thread(
        client.files.upload,
        file=str(video_path),
        config=types.UploadFileConfig(mime_type=mime),
    )
    logger.info("Upload complete: name=%s, state=%s", uploaded.name, uploaded.state)

    start = time.monotonic()
    while uploaded.state == "PROCESSING":
        if time.monotonic() - start > FILE_POLL_MAX_WAIT_S:
            logger.warning("File processing timed out after %ds: %s", FILE_POLL_MAX_WAIT_S, uploaded.name)
            break
        await asyncio.sleep(FILE_POLL_INTERVAL_S)
        uploaded = await asyncio.to_thread(client.files.get, name=uploaded.name)

    if uploaded.state == "FAILED":
        logger.error("File processing failed: %s", uploaded.name)
        raise RuntimeError(f"Gemini file processing failed: {uploaded.name}")

    return uploaded


def _interpolate_replay_time(
    video_ts_s: float,
    time_mapping: list[tuple[float, int]],
) -> int | None:
    """Convert a video timestamp to session-relative replay time.

    Uses linear interpolation on a captured mapping of
    (video_elapsed_s, replay_timestamp_ms) pairs recorded during playback.
    Returns replay_timestamp_ms relative to session start, or None if
    the mapping is insufficient.
    """
    if not time_mapping or len(time_mapping) < 2:
        return None

    mapping = sorted(time_mapping, key=lambda x: x[0])

    if video_ts_s <= mapping[0][0]:
        return mapping[0][1]
    if video_ts_s >= mapping[-1][0]:
        return mapping[-1][1]

    for i in range(len(mapping) - 1):
        v0, r0 = mapping[i]
        v1, r1 = mapping[i + 1]
        if v0 <= video_ts_s <= v1:
            if v1 == v0:
                return r0
            t = (video_ts_s - v0) / (v1 - v0)
            return int(r0 + t * (r1 - r0))

    return mapping[-1][1]


async def analyze_video_clip(
    gemini_client: GenAIClient,
    video_path: Path,
    epochs: list[Any],
    clip_start_ms: int,
    clip_window_ms: int = 180_000,
    time_mapping: list[tuple[float, int]] | None = None,
    session_duration_ms: int | None = None,
) -> ClipAnalysisResult:
    """Upload a video clip to Gemini and analyze it for UX issues.

    A single clip may cover multiple merged epochs. All epoch contexts
    are included in the prompt so Gemini knows about every suspicious
    moment the epoch selector identified.

    Args:
        gemini_client: Google GenAI client instance.
        video_path: Path to the video file (MP4 or WebM).
        epochs: List of Epoch instances covered by this clip.
        clip_start_ms: Absolute start of this clip (relative to session start).
        clip_window_ms: Half-window size in ms (default 3 minutes).

    Returns:
        List of VideoIssue instances. Empty if nothing critical found.
    """
    if not video_path.exists():
        logger.warning("Video file not found: %s", video_path)
        return ClipAnalysisResult(issues=[], summary="")

    file_size = video_path.stat().st_size
    if file_size < 10_000:
        logger.warning("Video file too small (%d bytes), skipping: %s", file_size, video_path)
        return ClipAnalysisResult(issues=[], summary="")

    uploaded_file = await _upload_and_wait(gemini_client, video_path)

    # Build context from ALL epochs covered by this clip
    context_lines: list[str] = []
    for i, epoch in enumerate(epochs, 1):
        label = f"Moment {i}" if len(epochs) > 1 else "This clip"
        ts_s = epoch.replay_timestamp_ms / 1000
        minutes, secs = divmod(int(ts_s), 60)
        context_lines.append(
            f"- {label} (at {minutes}m {secs}s into the session): "
            f"{epoch.reason}\n"
            f"  Suspected issue: {epoch.suspected_issue}"
        )

    epoch_context = "\n".join(context_lines)

    system_prompt = VIDEO_ANALYSIS_SYSTEM_PROMPT.format(epoch_context=epoch_context)

    try:
        response = await asyncio.to_thread(
            gemini_client.models.generate_content,
            model=GEMINI_MODEL,
            contents=[
                uploaded_file,
                "Analyze this session replay video clip for UX issues. "
                "The video plays at 4x speed. Only report issues you can visually confirm in the video. "
                "If you cannot see the problem on screen, do not report it.",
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
        logger.warning("Video analysis: failed to parse Gemini response: %s", e)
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

        # Convert video timestamp to real session time.
        # Prefer the captured time mapping (accounts for skipInactive compression).
        # Fall back to linear 4x formula when mapping is unavailable.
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

        if session_duration_ms is not None and session_duration_ms > 0:
            issue_replay_ts_ms = min(issue_replay_ts_ms, session_duration_ms)

        issue_type = item.get("type", "unknown")
        severity = item.get("severity", "warning")
        title = (item.get("title") or "")[:500]

        if not title or issue_type == "unknown":
            continue

        issues.append(VideoIssue(
            type=issue_type,
            severity=severity,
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

    epoch_labels = ", ".join(
        f"{e.replay_timestamp_ms}ms" for e in epochs
    )
    logger.info(
        "Video analysis for clip (epochs: %s): found %d issues (from %d raw)",
        epoch_labels, len(issues), len(raw_issues),
    )
    return ClipAnalysisResult(issues=issues, summary=clip_summary)


@dataclass(slots=True)
class ParallelAnalysisResult:
    issues: list[VideoIssue]
    clip_summaries: list[str]


async def analyze_clips_parallel(
    gemini_client: GenAIClient,
    clip_data: list[tuple[Path, list[Any], int]],
    clip_window_ms: int = 180_000,
    time_mappings: list[list[tuple[float, int]] | None] | None = None,
    session_duration_ms: int | None = None,
) -> ParallelAnalysisResult:
    """Analyze up to 3 clips in parallel and merge results.

    Args:
        gemini_client: Google GenAI client.
        clip_data: List of (video_path, epochs_for_clip, clip_start_ms) tuples.
            Each clip may cover one or more merged epochs.
        clip_window_ms: Half-window size in ms.
        time_mappings: Per-clip time mappings from recording. Each mapping is a
            list of (video_elapsed_s, replay_timestamp_ms) pairs, or None.
        session_duration_ms: Total session duration for clamping.

    Returns:
        ParallelAnalysisResult with merged issues and per-clip summaries.
    """
    if time_mappings is None:
        time_mappings = [None] * len(clip_data)

    tasks = [
        analyze_video_clip(
            gemini_client=gemini_client,
            video_path=path,
            epochs=epochs,
            clip_start_ms=start_ms,
            clip_window_ms=clip_window_ms,
            time_mapping=time_mappings[i] if i < len(time_mappings) else None,
            session_duration_ms=session_duration_ms,
        )
        for i, (path, epochs, start_ms) in enumerate(clip_data)
    ]

    results = await asyncio.gather(*tasks, return_exceptions=True)

    all_issues: list[VideoIssue] = []
    clip_summaries: list[str] = []
    for i, result in enumerate(results):
        if isinstance(result, Exception):
            logger.error(
                "Video analysis failed for clip %d: %s", i, result,
            )
            continue
        all_issues.extend(result.issues)
        if result.summary:
            clip_summaries.append(result.summary)

    logger.info(
        "Parallel video analysis complete: %d clips -> %d total issues, %d summaries",
        len(clip_data), len(all_issues), len(clip_summaries),
    )
    return ParallelAnalysisResult(issues=all_issues, clip_summaries=clip_summaries)
