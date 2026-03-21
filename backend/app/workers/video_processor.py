from __future__ import annotations

import asyncio
import logging
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any, Optional

import sentry_sdk
from sqlalchemy import select

from app.config import settings as app_settings
from app.database import async_session
from app.models.project import Project
from app.models.project_credential import ProjectCredential
from app.routers.integrations import get_valid_posthog_token
from src.posthog_pipeline.client.posthog_client import PipelinePostHogClient
from src.posthog_pipeline.ingestion.orchestrator import ingest_session_for_analysis

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# In-memory progress tracking for video jobs
# ---------------------------------------------------------------------------
_LOCK = Lock()
_VIDEO_JOBS: dict[str, dict[str, Any]] = {}


def _set_video_status(
    job_key: str,
    status: str,
    message: str,
    *,
    video_path: Optional[str] = None,
    video_url: Optional[str] = None,
    thumbnail_url: Optional[str] = None,
    error: Optional[str] = None,
) -> None:
    with _LOCK:
        _VIDEO_JOBS[job_key] = {
            "status": status,
            "message": message,
            "video_path": video_path,
            "video_url": video_url,
            "thumbnail_url": thumbnail_url,
            "error": error,
            "updated_at": time.monotonic(),
        }


def get_video_status(job_key: str) -> Optional[dict[str, Any]]:
    with _LOCK:
        return _VIDEO_JOBS.get(job_key)


def video_job_key(project_id: str, session_id: str) -> str:
    return f"{project_id}:{session_id}"


def video_output_path(session_id: str, ext: str = ".mp4") -> Path:
    base = Path(app_settings.VIDEO_OUTPUT_DIR)
    base.mkdir(parents=True, exist_ok=True)
    return base / f"{session_id}{ext}"


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

async def reconstruct_session_video(
    project_id: str,
    session_id: str,
    speed: int | None = None,
) -> None:
    """Ingest a session from PostHog, record the replay, convert to MP4,
    extract thumbnail, and optionally upload to GCS."""
    from src.posthog_pipeline.rendering.video_capture import (
        convert_webm_to_mp4,
        extract_thumbnail,
        record_session_video,
    )

    job_key = video_job_key(project_id, session_id)
    _set_video_status(job_key, "ingesting", "Fetching session data from PostHog")

    try:
        async with async_session() as db:
            project, retrieval_client = await _load_project_client(project_id, db)

        recording_meta = await retrieval_client.get_recording(session_id)
        if not recording_meta:
            _set_video_status(
                job_key, "failed", "Recording not found in PostHog",
                error="Recording not found",
            )
            return

        duration_s = recording_meta.recording_duration or 0
        max_duration = app_settings.VIDEO_MAX_SESSION_DURATION_S
        capped = duration_s > max_duration

        ingestion_result = await ingest_session_for_analysis(
            client=retrieval_client,
            recording=recording_meta,
        )

        if not ingestion_result.blob_events:
            _set_video_status(
                job_key, "failed", "No replay data available for this session",
                error="Empty blob events",
            )
            return

        parity = ingestion_result.parity_diagnostics
        if parity and not parity.is_replayable:
            _set_video_status(
                job_key, "failed",
                "Session snapshot stream is not replayable",
                error="Non-replayable parity diagnostics",
            )
            return

        # Phase 1: Record WebM
        replay_speed = speed or app_settings.VIDEO_REPLAY_SPEED
        cap_note = f", capped to {max_duration}s" if capped else ""
        _set_video_status(
            job_key, "recording",
            f"Recording replay ({duration_s:.0f}s session{cap_note}, {replay_speed}x speed)",
        )

        webm_path = video_output_path(session_id, ext=".webm")
        await record_session_video(
            blob_events=ingestion_result.blob_events,
            output_path=webm_path,
            max_duration_s=max_duration,
            speed=replay_speed,
        )

        # Phase 2: Convert WebM -> MP4
        _set_video_status(job_key, "converting", "Converting to MP4")
        mp4_path = video_output_path(session_id, ext=".mp4")
        try:
            await convert_webm_to_mp4(webm_path, mp4_path, remove_webm=True)
        except RuntimeError:
            logger.warning(
                "ffmpeg not available, serving WebM directly for session %s",
                session_id,
            )
            mp4_path = webm_path

        # Phase 3: Extract thumbnail
        thumb_path = video_output_path(session_id, ext=".jpg")
        try:
            await extract_thumbnail(mp4_path, thumb_path)
        except Exception as exc:
            logger.warning("Thumbnail extraction failed for %s: %s", session_id, exc)
            thumb_path = None

        # Phase 4: Upload to GCS (if configured)
        video_url: str | None = None
        thumbnail_url: str | None = None

        from app.services.video_storage import is_gcs_enabled

        if is_gcs_enabled():
            _set_video_status(job_key, "uploading", "Uploading to cloud storage")
            try:
                video_url, thumbnail_url = await asyncio.to_thread(
                    _upload_to_gcs,
                    project_id=project_id,
                    session_id=session_id,
                    mp4_path=mp4_path,
                    thumb_path=thumb_path,
                    recording_meta=recording_meta,
                    duration_s=duration_s,
                )
            except Exception as exc:
                sentry_sdk.capture_exception(exc)
                logger.exception("GCS upload failed for session %s", session_id)

        _set_video_status(
            job_key, "completed", "Video ready",
            video_path=str(mp4_path),
            video_url=video_url,
            thumbnail_url=thumbnail_url,
        )
        logger.info(
            "Video reconstruction completed: session=%s, path=%s, gcs=%s",
            session_id, mp4_path, bool(video_url),
        )

    except Exception as e:
        sentry_sdk.capture_exception(e)
        logger.exception("Video reconstruction failed for session %s", session_id)
        _set_video_status(
            job_key, "failed", f"Reconstruction failed: {e}",
            error=str(e),
        )


def _upload_to_gcs(
    project_id: str,
    session_id: str,
    mp4_path: Path,
    thumb_path: Path | None,
    recording_meta: Any,
    duration_s: float,
) -> tuple[str | None, str | None]:
    from app.services.video_storage import (
        generate_signed_url,
        upload_metadata,
        upload_thumbnail,
        upload_video,
    )

    upload_video(mp4_path, project_id, session_id)

    thumb_url: str | None = None
    if thumb_path and thumb_path.exists():
        upload_thumbnail(thumb_path, project_id, session_id)
        try:
            thumb_url = generate_signed_url(
                project_id, session_id, filename="thumbnail.jpg",
            )
        except Exception:
            pass

    metadata = {
        "session_id": session_id,
        "project_id": project_id,
        "duration_s": duration_s,
        "start_time": recording_meta.start_time,
        "end_time": recording_meta.end_time,
        "start_url": recording_meta.start_url,
        "distinct_id": recording_meta.distinct_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    upload_metadata(metadata, project_id, session_id)

    video_url = generate_signed_url(project_id, session_id)
    return video_url, thumb_url


def clip_output_dir(session_id: str) -> Path:
    base = Path(app_settings.VIDEO_OUTPUT_DIR) / f"{session_id}_clips"
    base.mkdir(parents=True, exist_ok=True)
    return base


async def reconstruct_session_clips(
    project_id: str,
    session_id: str,
    timestamps_ms: list[int],
    speed: int | None = None,
    window_ms: int = 180_000,
) -> None:
    """Record short clips around specific timestamps in a session."""
    from src.posthog_pipeline.rendering.video_capture import (
        convert_webm_to_mp4,
        extract_thumbnail,
        record_session_clips,
    )

    job_key = video_job_key(project_id, session_id) + ":clips"
    _set_video_status(job_key, "ingesting", "Fetching session data from PostHog")

    try:
        async with async_session() as db:
            project, retrieval_client = await _load_project_client(project_id, db)

        recording_meta = await retrieval_client.get_recording(session_id)
        if not recording_meta:
            _set_video_status(
                job_key, "failed", "Recording not found in PostHog",
                error="Recording not found",
            )
            return

        ingestion_result = await ingest_session_for_analysis(
            client=retrieval_client,
            recording=recording_meta,
        )

        if not ingestion_result.blob_events:
            _set_video_status(
                job_key, "failed", "No replay data available for this session",
                error="Empty blob events",
            )
            return

        parity = ingestion_result.parity_diagnostics
        if parity and not parity.is_replayable:
            _set_video_status(
                job_key, "failed",
                "Session snapshot stream is not replayable",
                error="Non-replayable parity diagnostics",
            )
            return

        replay_speed = speed or app_settings.VIDEO_REPLAY_SPEED
        _set_video_status(
            job_key, "recording",
            f"Recording {len(timestamps_ms)} clips at {replay_speed}x speed",
        )

        out_dir = clip_output_dir(session_id)
        webm_paths = await record_session_clips(
            blob_events=ingestion_result.blob_events,
            timestamps_ms=timestamps_ms,
            output_dir=out_dir,
            session_id=session_id,
            window_ms=window_ms,
            speed=replay_speed,
        )

        if not webm_paths:
            _set_video_status(
                job_key, "failed", "No clips were produced",
                error="All clip ranges were empty or failed",
            )
            return

        # Convert each clip to MP4
        _set_video_status(job_key, "converting", f"Converting {len(webm_paths)} clips to MP4")
        mp4_paths: list[Path] = []
        for webm_path in webm_paths:
            try:
                mp4_path = await convert_webm_to_mp4(webm_path, remove_webm=True)
                mp4_paths.append(mp4_path)
            except RuntimeError:
                logger.warning("ffmpeg not available, keeping WebM for %s", webm_path.name)
                mp4_paths.append(webm_path)

        # Extract thumbnails
        for mp4_path in mp4_paths:
            try:
                await extract_thumbnail(mp4_path)
            except Exception as exc:
                logger.warning("Thumbnail failed for %s: %s", mp4_path.name, exc)

        _set_video_status(
            job_key, "completed",
            f"{len(mp4_paths)} clips ready",
            video_path=str(out_dir),
        )
        logger.info(
            "Clip reconstruction completed: session=%s, clips=%d, dir=%s",
            session_id, len(mp4_paths), out_dir,
        )

    except Exception as e:
        sentry_sdk.capture_exception(e)
        logger.exception("Clip reconstruction failed for session %s", session_id)
        _set_video_status(
            job_key, "failed", f"Clip reconstruction failed: {e}",
            error=str(e),
        )


async def _load_project_client(
    project_id: str, db,
) -> tuple[Project, PipelinePostHogClient]:
    """Load project credentials and build the pipeline API client."""
    result = await db.execute(
        select(Project).where(Project.id == uuid.UUID(project_id))
    )
    project = result.scalar_one_or_none()
    if not project:
        raise ValueError(f"Project {project_id} not found")

    creds_result = await db.execute(
        select(ProjectCredential).where(
            ProjectCredential.project_id == project.id
        )
    )
    credentials = creds_result.scalar_one_or_none()
    if not credentials:
        raise ValueError(f"Project credentials missing for {project_id}")

    oauth_token = await get_valid_posthog_token(project.id, db)
    api_key = oauth_token or credentials.posthog_api_key

    retrieval_client = PipelinePostHogClient(
        api_key=api_key,
        host=project.posthog_host,
        project_id=project.posthog_project_id,
        timeout_seconds=60.0,
    )
    return project, retrieval_client
