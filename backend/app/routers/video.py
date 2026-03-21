from __future__ import annotations

import logging
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional

_MIN_VALID_VIDEO_BYTES = 50_000  # 50 KB -- anything smaller is a broken recording

from app.auth import AuthUser, get_current_user, get_project_for_user_or_admin, is_admin
from app.database import get_db

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/projects/{project_id}/sessions/{session_id}/video",
    tags=["video"],
)


class VideoJobResponse(BaseModel):
    status: str
    message: str
    session_id: str
    video_url: Optional[str] = None
    thumbnail_url: Optional[str] = None
    error: Optional[str] = None


def _download_url(project_id: str, session_id: str) -> str:
    return f"/api/projects/{project_id}/sessions/{session_id}/video/download"


def _local_video_path(session_id: str) -> Path | None:
    from app.workers.video_processor import video_output_path

    for ext in (".mp4", ".webm"):
        p = video_output_path(session_id, ext=ext)
        if p.exists() and p.stat().st_size >= _MIN_VALID_VIDEO_BYTES:
            return p
    return None


@router.post("", response_model=VideoJobResponse)
async def start_video_reconstruction(
    project_id: str,
    session_id: str,
    background_tasks: BackgroundTasks,
    force: bool = Query(False),
    speed: int = Query(None, ge=1, le=8, description="Replay speed multiplier (1-8)"),
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Trigger session replay video reconstruction as a background task."""
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="Admin access required")
    await get_project_for_user_or_admin(db, project_id, user)

    from app.workers.video_processor import (
        get_video_status,
        reconstruct_session_video,
        video_job_key,
    )
    from app.services.video_storage import is_gcs_enabled, video_exists_in_gcs

    job_key = video_job_key(project_id, session_id)
    existing = get_video_status(job_key)

    if existing and existing["status"] in ("ingesting", "recording", "converting", "uploading"):
        return VideoJobResponse(
            status=existing["status"],
            message=existing["message"],
            session_id=session_id,
        )

    if not force:
        if is_gcs_enabled() and video_exists_in_gcs(project_id, session_id):
            return VideoJobResponse(
                status="completed",
                message="Video already available in cloud storage",
                session_id=session_id,
                video_url=_download_url(project_id, session_id),
            )

        local = _local_video_path(session_id)
        if local:
            return VideoJobResponse(
                status="completed",
                message="Video already available",
                session_id=session_id,
                video_url=_download_url(project_id, session_id),
            )

    if force:
        from app.workers.video_processor import video_output_path
        for ext in (".mp4", ".webm", ".jpg"):
            p = video_output_path(session_id, ext=ext)
            p.unlink(missing_ok=True)

    from app.services.cloud_tasks import is_cloud_tasks_enabled, enqueue_reconstruct_video

    if is_cloud_tasks_enabled():
        enqueue_reconstruct_video(
            project_id=project_id, session_id=session_id, speed=speed,
        )
    else:
        background_tasks.add_task(
            reconstruct_session_video,
            project_id=project_id,
            session_id=session_id,
            speed=speed,
        )

    return VideoJobResponse(
        status="queued",
        message="Video reconstruction started",
        session_id=session_id,
    )


@router.get("/status", response_model=VideoJobResponse)
async def get_video_status_endpoint(
    project_id: str,
    session_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Poll video reconstruction progress."""
    await get_project_for_user_or_admin(db, project_id, user)

    from app.workers.video_processor import get_video_status, video_job_key
    from app.services.video_storage import is_gcs_enabled, video_exists_in_gcs

    local = _local_video_path(session_id)
    if local:
        return VideoJobResponse(
            status="completed",
            message="Video ready",
            session_id=session_id,
            video_url=_download_url(project_id, session_id),
        )

    if is_gcs_enabled() and video_exists_in_gcs(project_id, session_id):
        return VideoJobResponse(
            status="completed",
            message="Video ready (cloud storage)",
            session_id=session_id,
            video_url=_download_url(project_id, session_id),
        )

    job_key = video_job_key(project_id, session_id)
    job = get_video_status(job_key)

    if not job:
        return VideoJobResponse(
            status="not_found",
            message="No video job found for this session",
            session_id=session_id,
        )

    return VideoJobResponse(
        status=job["status"],
        message=job["message"],
        session_id=session_id,
        video_url=(
            _download_url(project_id, session_id)
            if job["status"] == "completed"
            else None
        ),
        thumbnail_url=job.get("thumbnail_url"),
        error=job.get("error"),
    )


@router.get("/download")
async def download_video(
    project_id: str,
    session_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Serve the reconstructed video file or redirect to a GCS signed URL."""
    await get_project_for_user_or_admin(db, project_id, user)

    local = _local_video_path(session_id)
    if local:
        media_type = "video/mp4" if local.suffix == ".mp4" else "video/webm"
        return FileResponse(
            path=str(local),
            media_type=media_type,
            filename=f"session_{session_id}{local.suffix}",
        )

    from app.services.video_storage import is_gcs_enabled, generate_signed_url

    if is_gcs_enabled():
        try:
            signed_url = generate_signed_url(project_id, session_id)
            return RedirectResponse(url=signed_url, status_code=302)
        except FileNotFoundError:
            pass

    raise HTTPException(status_code=404, detail="Video not found")


@router.get("/thumbnail")
async def get_thumbnail(
    project_id: str,
    session_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Serve the session video thumbnail."""
    await get_project_for_user_or_admin(db, project_id, user)

    from app.workers.video_processor import video_output_path

    thumb = video_output_path(session_id, ext=".jpg")
    if thumb.exists():
        return FileResponse(
            path=str(thumb),
            media_type="image/jpeg",
            filename=f"session_{session_id}_thumb.jpg",
        )

    from app.services.video_storage import is_gcs_enabled, generate_signed_url

    if is_gcs_enabled():
        try:
            signed_url = generate_signed_url(
                project_id, session_id, filename="thumbnail.jpg",
            )
            return RedirectResponse(url=signed_url, status_code=302)
        except FileNotFoundError:
            pass

    raise HTTPException(status_code=404, detail="Thumbnail not found")
