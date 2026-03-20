import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy import select, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db, async_session
from app.models.project import Project
from app.models.analysis_run import AnalysisRun
from app.auth import AuthUser, get_current_user, get_project_for_user_or_admin, is_admin
from app.services.analysis_progress import (
    get_run_progress,
    initialize_run_progress,
    mark_run_failed,
)
from app.services.cloud_tasks import is_cloud_tasks_enabled, enqueue_discover_and_process, enqueue_process_session

STALE_RUN_THRESHOLD = timedelta(minutes=10)

router = APIRouter(prefix="/api/projects/{project_id}/analysis", tags=["analysis"])


class AnalysisFilters(BaseModel):
    person_distinct_id: Optional[str] = None
    visited_url: Optional[str] = None
    min_duration_seconds: Optional[int] = None
    has_console_errors: Optional[bool] = None


class AnalysisRequest(BaseModel):
    session_count: int = Field(default=10, ge=1)
    force_reprocess: bool = False
    session_ids: Optional[list[str]] = None
    detection_mode: str = "unified"
    filters: Optional[AnalysisFilters] = None
    custom_event: Optional[str] = None
    investigation_context: Optional[str] = None


class AnalysisRunResponse(BaseModel):
    id: str
    status: str
    sessions_total: int
    sessions_processed: int
    issues_found: int
    started_at: str
    completed_at: Optional[str]
    current_phase: Optional[str] = None
    phase_message: Optional[str] = None
    current_session_id: Optional[str] = None
    current_session_index: Optional[int] = None
    current_session_total: Optional[int] = None
    phase_updated_at: Optional[str] = None


async def _verify_project(project_id: str, user: AuthUser, db: AsyncSession) -> Project:
    return await get_project_for_user_or_admin(db, project_id, user)


@router.get("/runs", response_model=list[AnalysisRunResponse])
async def list_runs(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)
    pid = uuid.UUID(project_id)

    result = await db.execute(
        select(AnalysisRun)
        .where(AnalysisRun.project_id == pid)
        .order_by(desc(AnalysisRun.started_at))
        .limit(10)
    )
    runs = result.scalars().all()

    responses = []
    for run in runs:
        progress = get_run_progress(str(run.id))
        responses.append(AnalysisRunResponse(
            id=str(run.id),
            status=run.status,
            sessions_total=run.sessions_total,
            sessions_processed=run.sessions_processed,
            issues_found=run.issues_found,
            started_at=run.started_at.isoformat(),
            completed_at=run.completed_at.isoformat() if run.completed_at else None,
            current_phase=progress.get("current_phase") if progress else None,
            phase_message=progress.get("phase_message") if progress else None,
            current_session_id=progress.get("current_session_id") if progress else None,
        ))
    return responses


@router.post("/start", response_model=AnalysisRunResponse)
async def start_analysis(
    project_id: str,
    req: AnalysisRequest,
    background_tasks: BackgroundTasks,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="Admin access required")
    project = await _verify_project(project_id, user, db)

    session_ids = req.session_ids or None
    if session_ids:
        requested_count = len(session_ids)
    else:
        requested_count = min(req.session_count, settings.MAX_SESSIONS_PER_ANALYSIS)

    result = await db.execute(
        select(AnalysisRun).where(
            AnalysisRun.project_id == project.id,
            AnalysisRun.status == "running"
        )
    )
    running = result.scalar_one_or_none()
    if running:
        age = datetime.now(timezone.utc) - running.started_at
        if age > STALE_RUN_THRESHOLD:
            await mark_run_failed(
                str(running.id),
                error_message="Run exceeded stale timeout before a new analysis started",
            )
        else:
            remaining = STALE_RUN_THRESHOLD - age
            remaining_secs = max(int(remaining.total_seconds()), 0)
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "Analysis already running",
                    "remaining_seconds": remaining_secs,
                },
            )

    run = AnalysisRun(
        project_id=project.id,
        sessions_total=requested_count,
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)
    initialize_run_progress(str(run.id), requested_count)

    detection_mode = req.detection_mode
    custom_event = req.custom_event
    investigation_context = req.investigation_context

    if custom_event:
        detection_mode = "event_centric"

    filters_dict = req.filters.model_dump(exclude_none=True) if req.filters else None
    if custom_event:
        filters_dict = filters_dict or {}
        filters_dict["custom_event"] = custom_event

    try:
        if is_cloud_tasks_enabled():
            enqueue_discover_and_process(
                project_id=str(project.id),
                run_id=str(run.id),
                session_count=requested_count,
                force_reprocess=req.force_reprocess,
                session_ids=session_ids,
                detection_mode=detection_mode,
                filters=filters_dict,
                custom_event=custom_event,
                investigation_context=investigation_context,
            )
        else:
            from app.workers.replay_processor import process_replays
            background_tasks.add_task(
                process_replays,
                project_id=str(project.id),
                run_id=str(run.id),
                session_count=requested_count,
                force_reprocess=req.force_reprocess,
                session_ids=session_ids,
                detection_mode=detection_mode,
                filters=filters_dict,
                custom_event=custom_event,
                investigation_context=investigation_context,
            )
    except Exception as exc:
        await mark_run_failed(str(run.id), error_message=repr(exc))
        raise HTTPException(status_code=500, detail="Failed to start analysis") from exc

    return _to_run_response(run)


@router.get("/config")
async def get_analysis_config(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)
    return {"max_session_count": settings.MAX_SESSIONS_PER_ANALYSIS}


@router.get("/runs", response_model=list[AnalysisRunResponse])
async def list_analysis_runs(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)

    result = await db.execute(
        select(AnalysisRun)
        .where(AnalysisRun.project_id == uuid.UUID(project_id))
        .order_by(desc(AnalysisRun.started_at))
        .limit(10)
    )
    runs = result.scalars().all()

    return [
        _to_run_response(r)
        for r in runs
    ]


@router.get("/runs/{run_id}", response_model=AnalysisRunResponse)
async def get_analysis_run(
    project_id: str, run_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)

    result = await db.execute(
        select(AnalysisRun).where(
            AnalysisRun.id == uuid.UUID(run_id),
            AnalysisRun.project_id == uuid.UUID(project_id)
        )
    )
    run = result.scalar_one_or_none()
    if not run:
        raise HTTPException(status_code=404, detail="Analysis run not found")

    return _to_run_response(run)


def _to_run_response(run: AnalysisRun) -> AnalysisRunResponse:
    progress = get_run_progress(str(run.id)) or {}
    return AnalysisRunResponse(
        id=str(run.id),
        status=run.status,
        sessions_total=run.sessions_total,
        sessions_processed=run.sessions_processed,
        issues_found=run.issues_found,
        started_at=run.started_at.isoformat(),
        completed_at=run.completed_at.isoformat() if run.completed_at else None,
        current_phase=progress.get("current_phase"),
        phase_message=progress.get("phase_message"),
        current_session_id=progress.get("current_session_id"),
        current_session_index=progress.get("current_session_index"),
        current_session_total=progress.get("current_session_total"),
        phase_updated_at=progress.get("phase_updated_at"),
    )
