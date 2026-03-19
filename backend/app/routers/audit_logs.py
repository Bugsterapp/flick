import uuid
from typing import List, Optional

from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.session_processing_log import SessionProcessingLog
from app.auth import AuthUser, get_current_user, get_project_for_user_or_admin, is_admin

router = APIRouter(prefix="/api/projects/{project_id}/audit-logs", tags=["audit-logs"])


class AuditLogResponse(BaseModel):
    id: str
    session_id: str
    status: str
    issues_found: int
    error_message: Optional[str]
    session_start_time: Optional[str]
    session_duration: Optional[float]
    replay_url: Optional[str]
    processed_at: str
    processing_duration_ms: Optional[int]
    detection_source: Optional[str]
    run_id: Optional[str]


class AuditLogStatsResponse(BaseModel):
    total: int
    success: int
    failed: int
    skipped: int
    skipped_duplicate: int


def _log_to_response(log: SessionProcessingLog) -> AuditLogResponse:
    return AuditLogResponse(
        id=str(log.id),
        session_id=log.session_id,
        status=log.status,
        issues_found=log.issues_found,
        error_message=log.error_message,
        session_start_time=log.session_start_time.isoformat() if log.session_start_time else None,
        session_duration=float(log.session_duration) if log.session_duration is not None else None,
        replay_url=log.replay_url,
        processed_at=log.processed_at.isoformat(),
        processing_duration_ms=log.processing_duration_ms,
        detection_source=log.detection_source,
        run_id=str(log.run_id) if log.run_id else None,
    )


@router.get("/", response_model=List[AuditLogResponse])
async def list_audit_logs(
    project_id: str,
    status: Optional[str] = Query(None),
    run_id: Optional[str] = Query(None),
    session_id: Optional[str] = Query(None),
    limit: int = Query(50, le=200),
    offset: int = Query(0),
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="Admin access required")
    await get_project_for_user_or_admin(db, project_id, user)
    pid = uuid.UUID(project_id)

    query = select(SessionProcessingLog).where(SessionProcessingLog.project_id == pid)
    if status:
        query = query.where(SessionProcessingLog.status == status)
    if run_id:
        query = query.where(SessionProcessingLog.run_id == uuid.UUID(run_id))
    if session_id:
        query = query.where(SessionProcessingLog.session_id.ilike(f"%{session_id}%"))

    query = query.order_by(desc(SessionProcessingLog.processed_at)).limit(limit).offset(offset)
    result = await db.execute(query)
    logs = result.scalars().all()

    return [_log_to_response(log) for log in logs]


@router.get("/stats", response_model=AuditLogStatsResponse)
async def get_audit_log_stats(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="Admin access required")
    await get_project_for_user_or_admin(db, project_id, user)
    pid = uuid.UUID(project_id)

    rows = await db.execute(
        select(SessionProcessingLog.status, func.count())
        .where(SessionProcessingLog.project_id == pid)
        .group_by(SessionProcessingLog.status)
    )

    counts = {"total": 0, "success": 0, "failed": 0, "skipped": 0, "skipped_duplicate": 0}
    for status, cnt in rows:
        counts["total"] += cnt
        if status in counts:
            counts[status] = cnt

    return AuditLogStatsResponse(**counts)
