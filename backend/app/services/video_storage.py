from __future__ import annotations

import json
import logging
from datetime import timedelta
from pathlib import Path
from typing import Any, Optional

from app.config import settings

logger = logging.getLogger(__name__)


def is_gcs_enabled() -> bool:
    return bool(settings.VIDEO_GCS_BUCKET)


def _gcs_path(project_id: str, session_id: str, filename: str) -> str:
    prefix = settings.VIDEO_GCS_PREFIX.strip("/")
    return f"{prefix}/{project_id}/{session_id}/{filename}"


def _get_bucket():
    from google.cloud import storage

    client = storage.Client(project=settings.GCP_PROJECT_ID or None)
    return client.bucket(settings.VIDEO_GCS_BUCKET)


def upload_file(
    local_path: Path,
    project_id: str,
    session_id: str,
    filename: str,
    content_type: str = "application/octet-stream",
) -> str:
    """Upload a local file to GCS. Returns the gs:// URI."""
    bucket = _get_bucket()
    gcs_path = _gcs_path(project_id, session_id, filename)
    blob = bucket.blob(gcs_path)
    blob.upload_from_filename(str(local_path), content_type=content_type)
    uri = f"gs://{settings.VIDEO_GCS_BUCKET}/{gcs_path}"
    logger.info("Uploaded %s -> %s", local_path.name, uri)
    return uri


def upload_video(local_path: Path, project_id: str, session_id: str) -> str:
    return upload_file(
        local_path, project_id, session_id,
        filename="recording.mp4", content_type="video/mp4",
    )


def upload_thumbnail(local_path: Path, project_id: str, session_id: str) -> str:
    return upload_file(
        local_path, project_id, session_id,
        filename="thumbnail.jpg", content_type="image/jpeg",
    )


def upload_metadata(metadata: dict[str, Any], project_id: str, session_id: str) -> str:
    bucket = _get_bucket()
    gcs_path = _gcs_path(project_id, session_id, "metadata.json")
    blob = bucket.blob(gcs_path)
    blob.upload_from_string(
        json.dumps(metadata, default=str, indent=2),
        content_type="application/json",
    )
    uri = f"gs://{settings.VIDEO_GCS_BUCKET}/{gcs_path}"
    logger.info("Uploaded metadata -> %s", uri)
    return uri


def generate_signed_url(
    project_id: str,
    session_id: str,
    filename: str = "recording.mp4",
    expiry_minutes: Optional[int] = None,
) -> str:
    bucket = _get_bucket()
    gcs_path = _gcs_path(project_id, session_id, filename)
    blob = bucket.blob(gcs_path)
    if not blob.exists():
        raise FileNotFoundError(f"GCS object not found: {gcs_path}")
    minutes = expiry_minutes or settings.VIDEO_SIGNED_URL_EXPIRY_MINUTES
    return blob.generate_signed_url(
        version="v4", expiration=timedelta(minutes=minutes), method="GET",
    )


def video_exists_in_gcs(project_id: str, session_id: str) -> bool:
    try:
        bucket = _get_bucket()
        gcs_path = _gcs_path(project_id, session_id, "recording.mp4")
        return bucket.blob(gcs_path).exists()
    except Exception:
        return False


def _v2_gcs_path(
    project_id: str, session_id: str, clip_filename: str,
) -> str:
    prefix = settings.VIDEO_GCS_PREFIX.strip("/")
    return f"{prefix}/v2-clips/{project_id}/{session_id}/{clip_filename}"


def upload_v2_clip(
    local_path: Path,
    project_id: str,
    session_id: str,
    clip_index: int,
) -> str:
    """Upload a V2 analysis clip to GCS. Returns the gs:// URI."""
    ext = local_path.suffix or ".webm"
    content_type = "video/mp4" if ext == ".mp4" else "video/webm"
    filename = f"clip_{clip_index}{ext}"

    bucket = _get_bucket()
    gcs_path = _v2_gcs_path(project_id, session_id, filename)
    blob = bucket.blob(gcs_path)
    blob.upload_from_filename(str(local_path), content_type=content_type)
    uri = f"gs://{settings.VIDEO_GCS_BUCKET}/{gcs_path}"
    logger.info("Uploaded V2 clip %s -> %s", local_path.name, uri)
    return uri


def generate_v2_clip_signed_url(
    project_id: str,
    session_id: str,
    clip_index: int,
    ext: str = ".mp4",
    expiry_minutes: Optional[int] = None,
) -> str:
    """Generate a signed URL for a V2 analysis clip."""
    filename = f"clip_{clip_index}{ext}"
    bucket = _get_bucket()
    gcs_path = _v2_gcs_path(project_id, session_id, filename)
    blob = bucket.blob(gcs_path)
    if not blob.exists():
        raise FileNotFoundError(f"V2 clip not found: {gcs_path}")
    minutes = expiry_minutes or settings.VIDEO_SIGNED_URL_EXPIRY_MINUTES
    return blob.generate_signed_url(
        version="v4", expiration=timedelta(minutes=minutes), method="GET",
    )


def stream_v2_clip(
    project_id: str,
    session_id: str,
    clip_index: int,
) -> tuple[Any, str] | tuple[None, None]:
    """Find a V2 clip blob and return (blob, content_type) for streaming.

    Used as a fallback when signed URL generation is not possible
    (e.g. local dev with user credentials instead of a service account).
    """
    bucket = _get_bucket()
    for ext in (".webm", ".mp4"):
        content_type = "video/mp4" if ext == ".mp4" else "video/webm"
        filename = f"clip_{clip_index}{ext}"
        gcs_path = _v2_gcs_path(project_id, session_id, filename)
        blob = bucket.blob(gcs_path)
        if blob.exists():
            return blob, content_type
    return None, None


def delete_session_video(project_id: str, session_id: str) -> None:
    bucket = _get_bucket()
    prefix = _gcs_path(project_id, session_id, "")
    blobs = list(bucket.list_blobs(prefix=prefix))
    if blobs:
        bucket.delete_blobs(blobs)
        logger.info("Deleted %d GCS objects under %s", len(blobs), prefix)
