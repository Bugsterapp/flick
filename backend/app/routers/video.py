from __future__ import annotations

import io
import logging
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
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


# ---------------------------------------------------------------------------
# V2 analysis clip endpoint
# ---------------------------------------------------------------------------

@router.get("/v2-clip/download")
async def download_v2_clip(
    project_id: str,
    session_id: str,
    clip_index: int = Query(0, ge=0),
    redirect: bool = Query(True),
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Redirect to a signed GCS URL for a V2 analysis clip."""
    await get_project_for_user_or_admin(db, project_id, user)

    from app.services.video_storage import is_gcs_enabled, generate_v2_clip_signed_url, stream_v2_clip

    if not is_gcs_enabled():
        raise HTTPException(status_code=404, detail="Cloud storage not configured")

    for ext in (".webm", ".mp4"):
        try:
            signed_url = generate_v2_clip_signed_url(
                project_id, session_id, clip_index, ext=ext,
            )
            if not redirect:
                return {"url": signed_url}
            return RedirectResponse(url=signed_url, status_code=302)
        except FileNotFoundError:
            continue
        except Exception:
            # Signed URLs require a service account private key. With user
            # credentials (local dev via gcloud ADC) signing is impossible,
            # so fall back to proxying the blob content through the backend.
            logger.info("Signed URL generation failed, falling back to streaming proxy")
            blob, content_type = stream_v2_clip(project_id, session_id, clip_index)
            if blob is None:
                raise HTTPException(status_code=404, detail="V2 clip not found")
            if not redirect:
                # Return a proxy URL the frontend can open in a new tab
                proxy_url = f"/api/projects/{project_id}/sessions/{session_id}/video/v2-clip/download?clip_index={clip_index}&redirect=true"
                return {"url": proxy_url, "proxy": True}
            # Stream the blob content directly
            buf = io.BytesIO()
            blob.download_to_file(buf)
            buf.seek(0)
            return StreamingResponse(
                buf,
                media_type=content_type,
                headers={"Content-Disposition": f"inline; filename=clip_{clip_index}{ext}"},
            )

    raise HTTPException(status_code=404, detail="V2 clip not found")


# ---------------------------------------------------------------------------
# Clip endpoints
# ---------------------------------------------------------------------------

class ClipRequest(BaseModel):
    timestamps_ms: list[int]
    speed: Optional[int] = None
    window_ms: int = 180_000


class ClipJobResponse(BaseModel):
    status: str
    message: str
    session_id: str
    clip_count: int = 0
    clips: list[str] = []
    error: Optional[str] = None


@router.post("/clips", response_model=ClipJobResponse)
async def start_clip_reconstruction(
    project_id: str,
    session_id: str,
    req: ClipRequest,
    background_tasks: BackgroundTasks,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Record short clips around specific timestamps in a session."""
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="Admin access required")
    await get_project_for_user_or_admin(db, project_id, user)

    if not req.timestamps_ms:
        raise HTTPException(status_code=400, detail="timestamps_ms is required")
    if len(req.timestamps_ms) > 3:
        raise HTTPException(status_code=400, detail="Maximum 3 timestamps allowed")

    from app.workers.video_processor import (
        get_video_status,
        reconstruct_session_clips,
        video_job_key,
    )

    job_key = video_job_key(project_id, session_id) + ":clips"
    existing = get_video_status(job_key)

    if existing and existing["status"] in ("ingesting", "recording", "converting"):
        return ClipJobResponse(
            status=existing["status"],
            message=existing["message"],
            session_id=session_id,
        )

    from app.services.cloud_tasks import is_cloud_tasks_enabled, enqueue_reconstruct_clips

    if is_cloud_tasks_enabled():
        enqueue_reconstruct_clips(
            project_id=project_id,
            session_id=session_id,
            timestamps_ms=req.timestamps_ms,
            speed=req.speed,
            window_ms=req.window_ms,
        )
    else:
        background_tasks.add_task(
            reconstruct_session_clips,
            project_id=project_id,
            session_id=session_id,
            timestamps_ms=req.timestamps_ms,
            speed=req.speed,
            window_ms=req.window_ms,
        )

    return ClipJobResponse(
        status="queued",
        message="Clip reconstruction started",
        session_id=session_id,
    )


@router.get("/clips/status", response_model=ClipJobResponse)
async def get_clip_status(
    project_id: str,
    session_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Poll clip reconstruction progress."""
    await get_project_for_user_or_admin(db, project_id, user)

    from app.workers.video_processor import clip_output_dir, get_video_status, video_job_key

    out_dir = clip_output_dir(session_id)
    existing_clips = sorted(out_dir.glob(f"{session_id}_clip_*.mp4")) if out_dir.exists() else []
    if not existing_clips:
        existing_clips = sorted(out_dir.glob(f"{session_id}_clip_*.webm")) if out_dir.exists() else []

    job_key = video_job_key(project_id, session_id) + ":clips"
    job = get_video_status(job_key)

    if existing_clips and (not job or job["status"] == "completed"):
        clip_urls = [
            f"/api/projects/{project_id}/sessions/{session_id}/video/clips/{i}/download"
            for i in range(len(existing_clips))
        ]
        return ClipJobResponse(
            status="completed",
            message=f"{len(existing_clips)} clips ready",
            session_id=session_id,
            clip_count=len(existing_clips),
            clips=clip_urls,
        )

    if not job:
        return ClipJobResponse(
            status="not_found",
            message="No clip job found for this session",
            session_id=session_id,
        )

    return ClipJobResponse(
        status=job["status"],
        message=job["message"],
        session_id=session_id,
        error=job.get("error"),
    )


@router.get("/clips/{clip_index}/download")
async def download_clip(
    project_id: str,
    session_id: str,
    clip_index: int,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Download a specific clip by index."""
    await get_project_for_user_or_admin(db, project_id, user)

    from app.workers.video_processor import clip_output_dir

    out_dir = clip_output_dir(session_id)
    clips = sorted(out_dir.glob(f"{session_id}_clip_*.mp4")) if out_dir.exists() else []
    if not clips:
        clips = sorted(out_dir.glob(f"{session_id}_clip_*.webm")) if out_dir.exists() else []

    if clip_index < 0 or clip_index >= len(clips):
        raise HTTPException(status_code=404, detail=f"Clip {clip_index} not found")

    clip_path = clips[clip_index]
    media_type = "video/mp4" if clip_path.suffix == ".mp4" else "video/webm"
    return FileResponse(
        path=str(clip_path),
        media_type=media_type,
        filename=clip_path.name,
    )
