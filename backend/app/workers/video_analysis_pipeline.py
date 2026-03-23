"""UX Issues Detection Engine v2 — Video Analysis Pipeline.

Orchestrates the full pipeline:
  1. Data Ingestion (reuses existing PostHog ingestion)
  2. LLM Epoch Selection (identifies moments worth analyzing)
  3. Clip Selection & Recording (records video clips around epochs)
  4. Gemini Video Analysis (visual analysis, up to 3 in parallel)
  5. LLM Judge (placeholder passthrough)
  6. Issue Creation (produces issue dicts compatible with existing flow)
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import sentry_sdk

from app.config import settings as app_settings
from app.services.llm_client import create_gemini_genai_client
from src.posthog_pipeline.extraction.models import SessionStreams
from src.posthog_pipeline.extraction.pipeline import extract_all_streams
from src.posthog_pipeline.ingestion.orchestrator import SessionIngestionResult
from src.posthog_pipeline.verification.epoch_selector import Epoch, select_epochs
from src.posthog_pipeline.verification.llm_judge import evaluate_issues
from src.posthog_pipeline.verification.video_analyzer import (
    VideoIssue,
    analyze_clips_parallel,
    ParallelAnalysisResult,
)

logger = logging.getLogger(__name__)

CLIP_WINDOW_MS = 180_000  # 3 minutes each side
CLIP_SPEED = 4
# Sessions shorter than 2 * CLIP_WINDOW fit entirely in one clip
SHORT_SESSION_THRESHOLD_S = (2 * CLIP_WINDOW_MS) / 1000  # 360s = 6 min


@dataclass
class V2PipelineResult:
    issues: list[dict[str, Any]]
    clip_summaries: list[str]


async def run_video_v2_pipeline(
    ingestion_result: SessionIngestionResult,
    events: list[dict[str, Any]] | None,
    session_duration: float,
    session_start_ms: int | None,
    session_id: str,
    project_id: str,
    llm_client: Any,
    *,
    streams: SessionStreams | None = None,
    product_context: str | None = None,
) -> V2PipelineResult:
    """Run the full V2 video analysis pipeline for a single session.

    Returns a V2PipelineResult with LLM issue dicts and clip summaries.
    """
    # ------------------------------------------------------------------
    # Step 1: Data Ingestion (already done — reuse ingestion_result)
    # ------------------------------------------------------------------
    logger.info("V2 Pipeline [%s]: Step 1 — ingestion data available", session_id)

    # ------------------------------------------------------------------
    # Step 2: Extract streams + LLM Epoch Selection
    # ------------------------------------------------------------------
    logger.info("V2 Pipeline [%s]: Step 2 — extracting streams + epoch selection", session_id)
    if streams is None:
        streams = await asyncio.to_thread(
            extract_all_streams,
            ingestion_result.blob_events,
            query_events=events,
        )

    epochs = await select_epochs(
        events=events,
        streams=streams,
        session_duration=session_duration,
        session_start_ms=session_start_ms,
        llm_client=llm_client,
    )

    if not epochs:
        logger.info("V2 Pipeline [%s]: no epochs selected — exiting cleanly", session_id)
        return V2PipelineResult(issues=[], clip_summaries=[])

    # ------------------------------------------------------------------
    # Step 3: Clip Selection & Recording
    # ------------------------------------------------------------------
    is_short = session_duration < SHORT_SESSION_THRESHOLD_S

    if is_short:
        logger.info(
            "V2 Pipeline [%s]: Step 3 — short session (%.0fs < %.0fs), "
            "recording full session as single clip with all %d epoch contexts",
            session_id, session_duration, SHORT_SESSION_THRESHOLD_S, len(epochs),
        )
        clip_data, time_mappings = await _record_full_session_clip(
            blob_events=ingestion_result.blob_events,
            epochs=epochs,
            session_id=session_id,
            session_start_ms=session_start_ms,
        )
    else:
        logger.info(
            "V2 Pipeline [%s]: Step 3 — recording clips for %d epochs",
            session_id, len(epochs),
        )
        clip_data, time_mappings = await _record_and_match_epoch_clips(
            blob_events=ingestion_result.blob_events,
            epochs=epochs,
            session_id=session_id,
            session_start_ms=session_start_ms,
        )

    if not clip_data:
        logger.warning("V2 Pipeline [%s]: no clips produced — exiting", session_id)
        return V2PipelineResult(issues=[], clip_summaries=[])

    # ------------------------------------------------------------------
    # Step 4: Gemini Video Analysis (parallel)
    # ------------------------------------------------------------------
    session_duration_ms = int(session_duration * 1000) if session_duration else None

    logger.info(
        "V2 Pipeline [%s]: Step 4 — Gemini video analysis (%d clips, %d total epochs)",
        session_id,
        len(clip_data),
        sum(len(epochs_group) for _, epochs_group, _ in clip_data),
    )

    gemini_client = create_gemini_genai_client(app_settings.GEMINI_API_KEY)

    analysis_result = await analyze_clips_parallel(
        gemini_client=gemini_client,
        clip_data=clip_data,
        clip_window_ms=CLIP_WINDOW_MS,
        time_mappings=time_mappings,
        session_duration_ms=session_duration_ms,
    )
    video_issues = analysis_result.issues
    clip_summaries = analysis_result.clip_summaries

    if not video_issues:
        logger.info("V2 Pipeline [%s]: Gemini found no issues — exiting", session_id)
        _cleanup_clips(session_id)
        return V2PipelineResult(issues=[], clip_summaries=clip_summaries)

    # ------------------------------------------------------------------
    # Step 5: LLM Judge (placeholder — passthrough)
    # ------------------------------------------------------------------
    logger.info(
        "V2 Pipeline [%s]: Step 5 — LLM Judge (%d issues)", session_id, len(video_issues),
    )
    issue_dicts = [_video_issue_to_llm_dict(vi) for vi in video_issues]
    judged_issues = await evaluate_issues(issue_dicts)

    if not judged_issues:
        logger.info("V2 Pipeline [%s]: judge filtered all issues — exiting", session_id)
        _cleanup_clips(session_id)
        return V2PipelineResult(issues=[], clip_summaries=clip_summaries)

    # ------------------------------------------------------------------
    # Step 6: Upload clips to GCS + return issue dicts
    # ------------------------------------------------------------------
    clip_gcs_paths = await _upload_clips_to_gcs(
        clip_data=clip_data,
        project_id=project_id,
        session_id=session_id,
    )

    # Attach clip GCS paths to each issue based on which clip produced it
    for issue in judged_issues:
        replay_ts = issue.get("replay_timestamp_ms", 0)
        clip_idx = _find_clip_for_timestamp(clip_data, replay_ts)
        if clip_idx is not None and clip_idx in clip_gcs_paths:
            issue["video_clip_gcs_path"] = clip_gcs_paths[clip_idx]

    logger.info(
        "V2 Pipeline [%s]: Step 6 — returning %d issues for creation "
        "(%d clips uploaded to GCS)",
        session_id, len(judged_issues), len(clip_gcs_paths),
    )

    _cleanup_clips(session_id)
    return V2PipelineResult(issues=judged_issues, clip_summaries=clip_summaries)


# ------------------------------------------------------------------
# Clip data type: (video_path, epochs_for_this_clip, clip_start_ms)
# ------------------------------------------------------------------
ClipData = tuple[Path, list[Epoch], int]


async def _record_full_session_clip(
    blob_events: list,
    epochs: list[Epoch],
    session_id: str,
    session_start_ms: int | None = None,
) -> tuple[list[ClipData], list[list[tuple[float, int]] | None]]:
    """Fast path for short sessions: record the entire session as one clip.

    Skips per-epoch timestamp planning since the whole session fits in a
    single clip window. All epoch contexts are bundled together.

    Returns (clip_data, time_mappings) where time_mappings are session-relative.
    """
    from src.posthog_pipeline.rendering.video_capture import (
        convert_webm_to_mp4,
        record_session_video,
    )

    output_dir = Path(app_settings.VIDEO_OUTPUT_DIR) / f"{session_id}_v2_clips"
    output_dir.mkdir(parents=True, exist_ok=True)
    webm_path = output_dir / f"{session_id}_full.webm"

    try:
        recording_result = await record_session_video(
            blob_events=blob_events,
            output_path=webm_path,
            speed=CLIP_SPEED,
        )
    except Exception as e:
        sentry_sdk.capture_exception(e)
        logger.exception("V2 Pipeline [%s]: full session recording failed", session_id)
        return [], []

    video_path = recording_result.path
    raw_time_mapping = recording_result.time_mapping

    if not video_path.exists() or video_path.stat().st_size < 1000:
        logger.warning("V2 Pipeline [%s]: full session video too small or missing", session_id)
        return [], []

    if video_path.suffix == ".webm":
        try:
            video_path = await convert_webm_to_mp4(video_path, remove_webm=True)
        except RuntimeError:
            logger.warning("ffmpeg not available, using WebM: %s", video_path.name)

    # Convert time mapping from absolute to session-relative
    session_rel_mapping: list[tuple[float, int]] | None = None
    if raw_time_mapping and session_start_ms is not None:
        session_rel_mapping = [
            (video_s, max(0, abs_ts - session_start_ms))
            for video_s, abs_ts in raw_time_mapping
        ]

    return [(video_path, epochs, 0)], [session_rel_mapping]


async def _record_and_match_epoch_clips(
    blob_events: list,
    epochs: list[Epoch],
    session_id: str,
    session_start_ms: int | None,
) -> tuple[list[ClipData], list[list[tuple[float, int]] | None]]:
    """Record clips around epoch timestamps and match them correctly.

    When ``record_session_clips`` merges overlapping clips, this function
    uses the merged clip labels (e.g. "clip_1+clip_2") to figure out
    which epochs belong to each clip, so all epoch contexts are passed
    to Gemini together.

    Returns (clip_data, time_mappings) where time_mappings are session-relative.
    """
    from src.posthog_pipeline.rendering.video_capture import (
        _plan_clips,
        _prepare_events,
        convert_webm_to_mp4,
        record_session_clips,
    )

    absolute_timestamps = []
    for epoch in epochs:
        if session_start_ms is not None:
            abs_ts = session_start_ms + epoch.replay_timestamp_ms
        else:
            abs_ts = epoch.replay_timestamp_ms
        absolute_timestamps.append(abs_ts)

    output_dir = Path(app_settings.VIDEO_OUTPUT_DIR) / f"{session_id}_v2_clips"
    output_dir.mkdir(parents=True, exist_ok=True)

    # Pre-compute the clip plan to know which epochs get merged
    prepared = _prepare_events(blob_events)
    if prepared is None:
        logger.warning("V2 Pipeline [%s]: no replayable events", session_id)
        return [], []
    _, first_ts, last_ts = prepared
    planned_clips = _plan_clips(absolute_timestamps, first_ts, last_ts, CLIP_WINDOW_MS)

    if not planned_clips:
        logger.warning("V2 Pipeline [%s]: clip planning produced no clips", session_id)
        return [], []

    # Build a mapping: planned_clip_index -> list of epoch indices
    # _plan_clips merges clips with labels like "clip_1+clip_2"
    clip_epoch_map: list[list[int]] = []
    for clip in planned_clips:
        # Parse which original clip indices are in this merged clip
        # Labels follow the pattern "clip_N" or "clip_N+clip_M+..."
        indices: list[int] = []
        for part in clip.label.split("+"):
            part = part.strip()
            if part.startswith("clip_"):
                try:
                    idx = int(part.split("_")[1]) - 1  # clip_1 -> index 0
                    if 0 <= idx < len(epochs):
                        indices.append(idx)
                except (ValueError, IndexError):
                    pass
        if not indices:
            # Fallback: assign to first unassigned epoch
            assigned = {i for group in clip_epoch_map for i in group}
            for i in range(len(epochs)):
                if i not in assigned:
                    indices.append(i)
                    break
        clip_epoch_map.append(indices)

    logger.info(
        "V2 Pipeline [%s]: %d epochs planned into %d clips: %s",
        session_id, len(epochs), len(planned_clips),
        [f"{c.label} -> epochs {idxs}" for c, idxs in zip(planned_clips, clip_epoch_map)],
    )

    # Record the clips
    try:
        recording_results = await record_session_clips(
            blob_events=blob_events,
            timestamps_ms=absolute_timestamps,
            output_dir=output_dir,
            session_id=session_id,
            window_ms=CLIP_WINDOW_MS,
            speed=CLIP_SPEED,
        )
    except Exception as e:
        sentry_sdk.capture_exception(e)
        logger.exception("V2 Pipeline [%s]: clip recording failed", session_id)
        return [], []

    if not recording_results:
        return [], []

    # Convert to MP4 and extract time mappings
    video_paths: list[Path] = []
    raw_time_mappings: list[list[tuple[float, int]]] = []
    for rec in recording_results:
        try:
            mp4_path = await convert_webm_to_mp4(rec.path, remove_webm=True)
            video_paths.append(mp4_path)
        except RuntimeError:
            logger.warning("ffmpeg not available, using WebM: %s", rec.path.name)
            video_paths.append(rec.path)
        raw_time_mappings.append(rec.time_mapping)

    # Build clip_data with correct epoch groupings
    clip_data: list[ClipData] = []
    time_mappings: list[list[tuple[float, int]] | None] = []
    for i, video_path in enumerate(video_paths):
        if i < len(planned_clips) and i < len(clip_epoch_map):
            clip = planned_clips[i]
            epoch_indices = clip_epoch_map[i]
            clip_epochs = [epochs[idx] for idx in epoch_indices]
            # clip_start_ms relative to session start
            clip_start_rel = clip.start_ms - (session_start_ms or 0)
            clip_data.append((video_path, clip_epochs, clip_start_rel))

            # Convert time mapping from absolute to session-relative
            raw_mapping = raw_time_mappings[i] if i < len(raw_time_mappings) else []
            if raw_mapping and session_start_ms is not None:
                session_rel_mapping: list[tuple[float, int]] | None = [
                    (video_s, max(0, abs_ts - session_start_ms))
                    for video_s, abs_ts in raw_mapping
                ]
            else:
                session_rel_mapping = None
            time_mappings.append(session_rel_mapping)
        else:
            logger.warning(
                "V2 Pipeline [%s]: extra clip %d has no planned mapping",
                session_id, i,
            )

    return clip_data, time_mappings


def _video_issue_to_llm_dict(vi: VideoIssue) -> dict[str, Any]:
    """Convert a VideoIssue to the dict format expected by
    ``_llm_issues_to_issue_dicts`` in replay_processor.
    """
    return {
        "type": vi.type,
        "severity": vi.severity,
        "title": vi.title,
        "description": vi.description,
        "affected_element": vi.affected_element,
        "replay_timestamp_ms": vi.replay_timestamp_ms,
        "grouping_key": vi.grouping_key,
        "page_pattern": vi.page_pattern,
        "user_journey": vi.user_journey or [],
        "technical_details": vi.technical_details or "",
    }


async def _upload_clips_to_gcs(
    clip_data: list[ClipData],
    project_id: str,
    session_id: str,
) -> dict[int, str]:
    """Upload V2 clips to GCS if configured. Returns {clip_index: gcs_uri}."""
    from app.services.video_storage import is_gcs_enabled, upload_v2_clip

    if not is_gcs_enabled():
        logger.debug("V2 Pipeline [%s]: GCS not configured, skipping clip upload", session_id)
        return {}

    result: dict[int, str] = {}
    for i, (video_path, _epochs, _start_ms) in enumerate(clip_data):
        if not video_path.exists():
            continue
        try:
            uri = await asyncio.to_thread(
                upload_v2_clip, video_path, project_id, session_id, i,
            )
            result[i] = uri
        except Exception as e:
            sentry_sdk.capture_exception(e)
            logger.warning(
                "V2 Pipeline [%s]: failed to upload clip %d to GCS: %s",
                session_id, i, e,
            )
    return result


def _find_clip_for_timestamp(
    clip_data: list[ClipData],
    replay_timestamp_ms: int,
) -> int | None:
    """Find which clip index covers a given replay timestamp."""
    if not clip_data:
        return None
    best_idx = 0
    best_diff = float("inf")
    for i, (_path, epochs, _clip_start_ms) in enumerate(clip_data):
        for epoch in epochs:
            diff = abs(epoch.replay_timestamp_ms - replay_timestamp_ms)
            if diff < best_diff:
                best_diff = diff
                best_idx = i
    return best_idx


def _cleanup_clips(session_id: str) -> None:
    """Remove temporary clip directory after pipeline completes."""
    clip_dir = Path(app_settings.VIDEO_OUTPUT_DIR) / f"{session_id}_v2_clips"
    if not clip_dir.exists():
        return

    _archive_clips_for_debug(session_id=session_id, clip_dir=clip_dir)

    try:
        shutil.rmtree(clip_dir)
        logger.debug("Cleaned up clip directory: %s", clip_dir)
    except Exception as e:
        logger.warning("Failed to clean up clips for %s: %s", session_id, e)


def _archive_clips_for_debug(session_id: str, clip_dir: Path) -> None:
    """Copy temporary clips into a debug archive before cleanup."""
    if not app_settings.VIDEO_DEBUG_ARCHIVE_ENABLED:
        return

    archive_root = Path(app_settings.VIDEO_DEBUG_ARCHIVE_DIR)
    timestamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    archive_dir = archive_root / session_id / timestamp

    try:
        archive_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(clip_dir, archive_dir)
        logger.info(
            "Archived V2 execution clips for debugging: %s",
            archive_dir,
        )
    except Exception as e:
        logger.warning(
            "Failed to archive clips for %s into %s: %s",
            session_id,
            archive_dir,
            e,
        )
