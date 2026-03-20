from __future__ import annotations

import logging
import time
import uuid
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
    error: Optional[str] = None,
) -> None:
    with _LOCK:
        _VIDEO_JOBS[job_key] = {
            "status": status,
            "message": message,
            "video_path": video_path,
            "error": error,
            "updated_at": time.monotonic(),
        }


def get_video_status(job_key: str) -> Optional[dict[str, Any]]:
    with _LOCK:
        return _VIDEO_JOBS.get(job_key)


def video_job_key(project_id: str, session_id: str) -> str:
    return f"{project_id}:{session_id}"


def video_output_path(session_id: str) -> Path:
    base = Path(app_settings.VIDEO_OUTPUT_DIR)
    base.mkdir(parents=True, exist_ok=True)
    return base / f"{session_id}.webm"


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

async def reconstruct_session_video(
    project_id: str,
    session_id: str,
) -> None:
    """Ingest a session from PostHog and record the replay as a WebM video."""
    from src.posthog_pipeline.rendering.video_capture import record_session_video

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

        cap_note = f", capped to {max_duration}s" if capped else ""
        _set_video_status(
            job_key, "recording",
            f"Recording replay ({duration_s:.0f}s session{cap_note}, skipInactive enabled)",
        )

        out = video_output_path(session_id)

        await record_session_video(
            blob_events=ingestion_result.blob_events,
            output_path=out,
            max_duration_s=max_duration,
        )

        _set_video_status(
            job_key, "completed", "Video ready",
            video_path=str(out),
        )
        logger.info(
            "Video reconstruction completed: session=%s, path=%s",
            session_id, out,
        )

    except Exception as e:
        sentry_sdk.capture_exception(e)
        logger.exception("Video reconstruction failed for session %s", session_id)
        _set_video_status(
            job_key, "failed", f"Reconstruction failed: {e}",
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
