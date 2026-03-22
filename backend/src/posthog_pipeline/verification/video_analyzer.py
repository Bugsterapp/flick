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

## Your task
Watch the video carefully and identify CRITICAL user experience issues.
Focus on moments where the user had a genuinely bad or blocking experience.

## What qualifies as a reportable issue
- User is visibly blocked or confused (clicking repeatedly with no response)
- Error states shown to the user (error messages, broken pages, 404s)
- Forms that fail to submit or lose user input
- Pages that fail to load or show broken layouts
- Infinite loading states or spinners that never resolve
- Navigation that leads to unexpected places
- Data that appears incorrect or missing when it should be there
- Interactions that produce no visible feedback

## What does NOT qualify
- Minor cosmetic issues (slightly off alignment, font variations)
- Brief loading states that resolve normally (< 3 seconds)
- Normal authentication flows (login redirects)
- Expected empty states
- Standard form validation messages
- Momentary visual flickers during page transitions

## CRITICAL RULE
You analyze hundreds of sessions daily. Only report issues where the team
would genuinely want to invest time to fix. If you see nothing critical,
return an empty issues array. No noise. No borderline cases.

## Quantity rule
Report at most ONE issue per clip. Only if you observe two completely
separate, equally critical bugs at different timestamps that cannot be
merged into one report, you may report TWO. Default to 0 or 1.
Returning 0 issues is the expected outcome for most clips.

## Additional context about this video clip
{epoch_context}

## Output format
You MUST return a JSON object with keys "issues" and "summary". Never return a bare array.
```json
{{
  "issues": [
    {{
      "type": "error_state|dead_click|rage_click|slow_page|form_abandonment|navigation_confusion|broken_element|api_failure|visual_glitch|silent_failure",
      "severity": "critical|high|medium|low",
      "title": "Short descriptive title",
      "description": "Detailed description of what happened and why it matters",
      "video_timestamp_s": 45.5,
      "affected_element": "Submit button on checkout form",
      "grouping_key": "checkout_submit_failure",
      "page_pattern": "/checkout",
      "user_journey": ["User filled out form", "Clicked submit", "Nothing happened", "User clicked again"],
      "technical_details": "Any technical observations from the video"
    }}
  ],
  "summary": "Brief overall assessment of this clip"
}}
```

If nothing critical is found:
```json
{{"issues": [], "summary": "No critical UX issues observed in this clip."}}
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


async def analyze_video_clip(
    gemini_client: GenAIClient,
    video_path: Path,
    epochs: list[Any],
    clip_start_ms: int,
    clip_window_ms: int = 180_000,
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
                "Analyze this session replay video clip for critical UX issues. "
                "Remember: the video plays at 4x speed. Only report genuinely critical issues.",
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

        # Convert video timestamp (at 4x speed) back to real session time.
        # video_timestamp_s at 4x -> real seconds = video_ts * 4
        # Then add to clip start to get replay_timestamp_ms
        real_offset_ms = int(video_ts_s * 4 * 1000)
        issue_replay_ts_ms = max(0, clip_start_ms + real_offset_ms)

        issue_type = item.get("type", "unknown")
        severity = item.get("severity", "medium")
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
) -> ParallelAnalysisResult:
    """Analyze up to 3 clips in parallel and merge results.

    Args:
        gemini_client: Google GenAI client.
        clip_data: List of (video_path, epochs_for_clip, clip_start_ms) tuples.
            Each clip may cover one or more merged epochs.
        clip_window_ms: Half-window size in ms.

    Returns:
        ParallelAnalysisResult with merged issues and per-clip summaries.
    """
    tasks = [
        analyze_video_clip(
            gemini_client=gemini_client,
            video_path=path,
            epochs=epochs,
            clip_start_ms=start_ms,
            clip_window_ms=clip_window_ms,
        )
        for path, epochs, start_ms in clip_data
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
