import uuid
from typing import Optional

from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy import select, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db, async_session
from app.models.user import User
from app.models.project import Project
from app.models.analysis_run import AnalysisRun
from app.auth import get_current_user
from app.workers.replay_processor import process_replays

router = APIRouter(prefix="/api/projects/{project_id}/analysis", tags=["analysis"])


class AnalysisRequest(BaseModel):
    session_count: int = 25


class AnalysisRunResponse(BaseModel):
    id: str
    status: str
    sessions_total: int
    sessions_processed: int
    issues_found: int
    started_at: str
    completed_at: Optional[str]


async def _verify_project(project_id: str, user: User, db: AsyncSession) -> Project:
    result = await db.execute(
        select(Project).where(Project.id == uuid.UUID(project_id), Project.user_id == user.id)
    )
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


@router.post("/start", response_model=AnalysisRunResponse)
async def start_analysis(
    project_id: str,
    req: AnalysisRequest,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await _verify_project(project_id, user, db)

    # Check if there's already a running analysis
    result = await db.execute(
        select(AnalysisRun).where(
            AnalysisRun.project_id == project.id,
            AnalysisRun.status == "running"
        )
    )
    running = result.scalar_one_or_none()
    if running:
        raise HTTPException(status_code=400, detail="Analysis already running")

    run = AnalysisRun(
        project_id=project.id,
        sessions_total=req.session_count,
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)

    # Launch background task
    background_tasks.add_task(
        process_replays,
        project_id=str(project.id),
        run_id=str(run.id),
        session_count=req.session_count,
    )

    return AnalysisRunResponse(
        id=str(run.id), status=run.status,
        sessions_total=run.sessions_total, sessions_processed=run.sessions_processed,
        issues_found=run.issues_found, started_at=run.started_at.isoformat(),
        completed_at=None
    )


@router.get("/runs", response_model=list[AnalysisRunResponse])
async def list_analysis_runs(
    project_id: str,
    user: User = Depends(get_current_user),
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
        AnalysisRunResponse(
            id=str(r.id), status=r.status,
            sessions_total=r.sessions_total, sessions_processed=r.sessions_processed,
            issues_found=r.issues_found, started_at=r.started_at.isoformat(),
            completed_at=r.completed_at.isoformat() if r.completed_at else None
        )
        for r in runs
    ]


@router.get("/runs/{run_id}", response_model=AnalysisRunResponse)
async def get_analysis_run(
    project_id: str, run_id: str,
    user: User = Depends(get_current_user),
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

    return AnalysisRunResponse(
        id=str(run.id), status=run.status,
        sessions_total=run.sessions_total, sessions_processed=run.sessions_processed,
        issues_found=run.issues_found, started_at=run.started_at.isoformat(),
        completed_at=run.completed_at.isoformat() if run.completed_at else None
    )
