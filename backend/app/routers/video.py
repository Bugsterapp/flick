from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional

_MIN_VALID_VIDEO_BYTES = 50_000  # 50 KB -- anything smaller is a broken recording

from app.auth import AuthUser, get_current_user, get_project_for_user_or_admin, is_admin
from app.database import get_db

router = APIRouter(
    prefix="/api/projects/{project_id}/sessions/{session_id}/video",
    tags=["video"],
)


class VideoJobResponse(BaseModel):
    status: str
    message: str
    session_id: str
    video_url: Optional[str] = None
    error: Optional[str] = None


@router.post("", response_model=VideoJobResponse)
async def start_video_reconstruction(
    project_id: str,
    session_id: str,
    background_tasks: BackgroundTasks,
    force: bool = Query(False),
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
        video_output_path,
    )

    job_key = video_job_key(project_id, session_id)
    existing = get_video_status(job_key)

    if existing and existing["status"] in ("ingesting", "recording"):
        return VideoJobResponse(
            status=existing["status"],
            message=existing["message"],
            session_id=session_id,
        )

    out = video_output_path(session_id)
    if out.exists():
        if force or out.stat().st_size < _MIN_VALID_VIDEO_BYTES:
            out.unlink()
        else:
            return VideoJobResponse(
                status="completed",
                message="Video already available",
                session_id=session_id,
                video_url=f"/api/projects/{project_id}/sessions/{session_id}/video/download",
            )

    background_tasks.add_task(
        reconstruct_session_video,
        project_id=project_id,
        session_id=session_id,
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

    from app.workers.video_processor import (
        get_video_status,
        video_job_key,
        video_output_path,
    )

    out = video_output_path(session_id)
    if out.exists() and out.stat().st_size >= _MIN_VALID_VIDEO_BYTES:
        return VideoJobResponse(
            status="completed",
            message="Video ready",
            session_id=session_id,
            video_url=f"/api/projects/{project_id}/sessions/{session_id}/video/download",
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
            f"/api/projects/{project_id}/sessions/{session_id}/video/download"
            if job["status"] == "completed"
            else None
        ),
        error=job.get("error"),
    )


@router.get("/download")
async def download_video(
    project_id: str,
    session_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Serve the reconstructed WebM video file."""
    await get_project_for_user_or_admin(db, project_id, user)

    from app.workers.video_processor import video_output_path

    out = video_output_path(session_id)
    if not out.exists():
        raise HTTPException(status_code=404, detail="Video not found")

    return FileResponse(
        path=str(out),
        media_type="video/webm",
        filename=f"session_{session_id}.webm",
    )
