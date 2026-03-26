"""API endpoints for the event-based session summary pipeline.

Completely separate from the video-centric analysis endpoints in analysis.py.
"""

import uuid
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import case, desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import AuthUser, get_current_user, get_project_for_user_or_admin, is_admin
from app.config import settings
from app.database import get_db
from app.models.analysis_run import AnalysisRun
from app.models.event_session_summary import EventSessionSummary
from app.models.session_pattern_report import SessionPatternReport
from app.services.analysis_progress import get_run_progress, initialize_run_progress, mark_run_failed

router = APIRouter(
    prefix="/api/projects/{project_id}/event-analysis",
    tags=["event-analysis"],
)


# ---------------------------------------------------------------------------
# Request / Response schemas
# ---------------------------------------------------------------------------

class EventAnalysisFilters(BaseModel):
    person_distinct_id: Optional[str] = None
    visited_url: Optional[str] = None
    min_duration_seconds: Optional[int] = None
    has_console_errors: Optional[bool] = None


class StartEventAnalysisRequest(BaseModel):
    session_count: int = Field(default=25, ge=1)
    force_reprocess: bool = False
    session_ids: Optional[list[str]] = None
    filters: Optional[EventAnalysisFilters] = None
    execution_mode: Literal["event_summary", "embeddings"] = "event_summary"
    reextract_only: bool = False


class EventAnalysisRunResponse(BaseModel):
    id: str
    status: str
    sessions_total: int
    sessions_processed: int
    issues_found: int
    started_at: str
    completed_at: Optional[str] = None
    current_phase: Optional[str] = None
    phase_message: Optional[str] = None


class SessionSummaryResponse(BaseModel):
    id: str
    session_id: str
    summary: dict
    model_used: Optional[str] = None
    video_validated: bool = False
    event_count: int = 0
    replay_url: Optional[str] = None
    replay_embed_token: Optional[str] = None
    session_metadata: Optional[dict] = None
    created_at: str


class PatternReportListItem(BaseModel):
    id: str
    title: str
    sessions_analyzed: int
    sessions_succeeded: int
    model_used: Optional[str] = None
    execution_mode: str
    session_rule_id: Optional[str] = None
    created_at: str


class PatternReportResponse(BaseModel):
    id: str
    title: str
    session_ids: list[str]
    patterns: dict
    sessions_analyzed: int
    sessions_succeeded: int
    model_used: Optional[str] = None
    execution_mode: str
    session_rule_id: Optional[str] = None
    created_at: str


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("/start", response_model=EventAnalysisRunResponse)
async def start_event_analysis(
    project_id: str,
    req: StartEventAnalysisRequest,
    background_tasks: BackgroundTasks,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Trigger a new event-based session analysis run."""
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="Admin access required")
    project = await get_project_for_user_or_admin(db, project_id, user)

    requested_count = (
        len(req.session_ids) if req.session_ids
        else min(req.session_count, settings.MAX_SESSIONS_PER_ANALYSIS)
    )

    run = AnalysisRun(
        project_id=project.id,
        sessions_total=requested_count,
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)
    initialize_run_progress(str(run.id), requested_count)

    base_filters = dict(project.analysis_filters) if project.analysis_filters else {}
    request_filters = req.filters.model_dump(exclude_none=True) if req.filters else {}
    merged = {**base_filters, **request_filters}
    filters_dict = merged or None

    from app.workers.event_summary_pipeline import run_event_summary_pipeline

    background_tasks.add_task(
        run_event_summary_pipeline,
        project_id=str(project.id),
        run_id=str(run.id),
        session_count=requested_count,
        force_reprocess=req.force_reprocess,
        session_ids=req.session_ids,
        filters=filters_dict,
        execution_mode=req.execution_mode,
        reextract_only=req.reextract_only,
    )

    return _run_response(run)


@router.get("/runs", response_model=list[EventAnalysisRunResponse])
async def list_event_analysis_runs(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await get_project_for_user_or_admin(db, project_id, user)
    result = await db.execute(
        select(AnalysisRun)
        .where(AnalysisRun.project_id == uuid.UUID(project_id))
        .order_by(desc(AnalysisRun.started_at))
        .limit(10)
    )
    return [_run_response(r) for r in result.scalars().all()]


@router.get("/runs/{run_id}", response_model=EventAnalysisRunResponse)
async def get_event_analysis_run(
    project_id: str,
    run_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await get_project_for_user_or_admin(db, project_id, user)
    result = await db.execute(
        select(AnalysisRun).where(
            AnalysisRun.id == uuid.UUID(run_id),
            AnalysisRun.project_id == uuid.UUID(project_id),
        )
    )
    run = result.scalar_one_or_none()
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    return _run_response(run)


@router.get("/summaries", response_model=list[SessionSummaryResponse])
async def list_session_summaries(
    project_id: str,
    limit: int = 50,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List event-based session summaries for a project."""
    await get_project_for_user_or_admin(db, project_id, user)
    result = await db.execute(
        select(EventSessionSummary)
        .where(EventSessionSummary.project_id == uuid.UUID(project_id))
        .order_by(desc(EventSessionSummary.created_at))
        .limit(min(limit, 100))
    )
    return [
        SessionSummaryResponse(
            id=str(s.id),
            session_id=s.session_id,
            summary=s.summary,
            model_used=s.model_used,
            video_validated=s.video_validated,
            event_count=s.event_count,
            replay_url=s.replay_url,
            replay_embed_token=s.replay_embed_token,
            session_metadata=s.session_metadata,
            created_at=s.created_at.isoformat(),
        )
        for s in result.scalars().all()
    ]


@router.get("/summaries/{session_id}", response_model=SessionSummaryResponse)
async def get_session_summary(
    project_id: str,
    session_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get a single session summary by session_id."""
    await get_project_for_user_or_admin(db, project_id, user)
    result = await db.execute(
        select(EventSessionSummary).where(
            EventSessionSummary.project_id == uuid.UUID(project_id),
            EventSessionSummary.session_id == session_id,
        )
    )
    s = result.scalar_one_or_none()
    if not s:
        raise HTTPException(status_code=404, detail="Session summary not found")
    return SessionSummaryResponse(
        id=str(s.id),
        session_id=s.session_id,
        summary=s.summary,
        model_used=s.model_used,
        video_validated=s.video_validated,
        event_count=s.event_count,
        replay_url=s.replay_url,
        replay_embed_token=s.replay_embed_token,
        session_metadata=s.session_metadata,
        created_at=s.created_at.isoformat(),
    )


@router.post("/summaries/{session_id}/enable-replay-embed", response_model=SessionSummaryResponse)
async def enable_replay_embed(
    project_id: str,
    session_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Enable PostHog sharing for a session and store the embed token."""
    project = await get_project_for_user_or_admin(db, project_id, user)

    result = await db.execute(
        select(EventSessionSummary).where(
            EventSessionSummary.project_id == uuid.UUID(project_id),
            EventSessionSummary.session_id == session_id,
        )
    )
    s = result.scalar_one_or_none()
    if not s:
        raise HTTPException(status_code=404, detail="Session summary not found")

    if s.replay_embed_token:
        return _summary_response(s)

    from app.models.project_credential import ProjectCredential
    from app.services.posthog_client import PostHogClient

    cred_result = await db.execute(
        select(ProjectCredential).where(
            ProjectCredential.project_id == uuid.UUID(project_id),
        )
    )
    credentials = cred_result.scalar_one_or_none()
    if not credentials:
        raise HTTPException(status_code=400, detail="Project credentials not configured")

    from app.routers.integrations import get_valid_posthog_token
    oauth_token = await get_valid_posthog_token(uuid.UUID(project_id), db)
    api_key = oauth_token or credentials.posthog_api_key

    posthog = PostHogClient(
        api_key=api_key,
        host=project.posthog_host,
        project_id=project.posthog_project_id,
    )

    import httpx
    import logging
    logger = logging.getLogger(__name__)

    try:
        embed_token = await posthog.enable_sharing(session_id)
    except httpx.HTTPStatusError as e:
        logger.warning("Failed to enable sharing for session %s: %s", session_id, e)
        raise HTTPException(status_code=502, detail="Could not enable PostHog sharing")
    except Exception as e:
        logger.warning("Failed to enable sharing for session %s: %s", session_id, e)
        raise HTTPException(status_code=502, detail="Could not enable PostHog sharing")

    if not embed_token:
        raise HTTPException(status_code=502, detail="PostHog returned empty sharing token")

    s.replay_embed_token = embed_token
    s.replay_url = posthog.get_embed_url(embed_token)
    await db.commit()
    await db.refresh(s)

    return _summary_response(s)


@router.get("/patterns", response_model=list[PatternReportListItem])
async def list_pattern_reports(
    project_id: str,
    execution_mode: Optional[str] = None,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List cross-session pattern reports for a project (lightweight, no patterns JSONB)."""
    await get_project_for_user_or_admin(db, project_id, user)
    
    query = select(
        SessionPatternReport.id,
        SessionPatternReport.title,
        SessionPatternReport.sessions_analyzed,
        SessionPatternReport.sessions_succeeded,
        SessionPatternReport.model_used,
        SessionPatternReport.execution_mode,
        SessionPatternReport.session_rule_id,
        SessionPatternReport.created_at,
    ).where(SessionPatternReport.project_id == uuid.UUID(project_id))

    if execution_mode:
        query = query.where(SessionPatternReport.execution_mode == execution_mode)

    priority = case(
        (SessionPatternReport.execution_mode == "research_agent", 0),
        else_=1,
    )
    result = await db.execute(
        query.order_by(priority, desc(SessionPatternReport.created_at)).limit(20)
    )
    return [
        PatternReportListItem(
            id=str(r.id),
            title=r.title,
            sessions_analyzed=r.sessions_analyzed,
            sessions_succeeded=r.sessions_succeeded,
            model_used=r.model_used,
            execution_mode=r.execution_mode,
            session_rule_id=str(r.session_rule_id) if r.session_rule_id else None,
            created_at=r.created_at.isoformat(),
        )
        for r in result.all()
    ]


@router.get("/patterns/{report_id}", response_model=PatternReportResponse)
async def get_pattern_report(
    project_id: str,
    report_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await get_project_for_user_or_admin(db, project_id, user)
    result = await db.execute(
        select(SessionPatternReport).where(
            SessionPatternReport.id == uuid.UUID(report_id),
            SessionPatternReport.project_id == uuid.UUID(project_id),
        )
    )
    report = result.scalar_one_or_none()
    if not report:
        raise HTTPException(status_code=404, detail="Pattern report not found")
    return PatternReportResponse(
        id=str(report.id),
        title=report.title,
        session_ids=report.session_ids,
        patterns=report.patterns,
        sessions_analyzed=report.sessions_analyzed,
        sessions_succeeded=report.sessions_succeeded,
        model_used=report.model_used,
        execution_mode=report.execution_mode,
        session_rule_id=str(report.session_rule_id) if report.session_rule_id else None,
        created_at=report.created_at.isoformat(),
    )


class DeleteExampleRequest(BaseModel):
    pattern_id: str
    session_id: str


@router.delete("/patterns/{report_id}/examples", status_code=204)
async def delete_pattern_example(
    project_id: str,
    report_id: str,
    req: DeleteExampleRequest,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Remove a single example from a pattern inside a SessionPatternReport."""
    await get_project_for_user_or_admin(db, project_id, user)
    result = await db.execute(
        select(SessionPatternReport).where(
            SessionPatternReport.id == uuid.UUID(report_id),
            SessionPatternReport.project_id == uuid.UUID(project_id),
        )
    )
    report = result.scalar_one_or_none()
    if not report:
        raise HTTPException(status_code=404, detail="Pattern report not found")

    blob = dict(report.patterns)
    patterns_list: list[dict] = blob.get("patterns", [])

    target = next((p for p in patterns_list if p.get("pattern_id") == req.pattern_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="Pattern not found in report")

    original_len = len(target.get("examples", []))
    target["examples"] = [
        ex for ex in target.get("examples", [])
        if ex.get("session_id") != req.session_id
    ]

    if len(target["examples"]) == original_len:
        raise HTTPException(status_code=404, detail="Example not found in pattern")

    if not target["examples"]:
        patterns_list = [p for p in patterns_list if p.get("pattern_id") != req.pattern_id]
    else:
        target["total_example_count"] = len(target["examples"])
        target["affected_session_count"] = len(
            {ex.get("session_id") for ex in target["examples"]}
        )

    all_session_ids = {
        ex.get("session_id")
        for p in patterns_list
        for ex in p.get("examples", [])
    }
    blob["patterns"] = patterns_list
    blob["sessions_analyzed"] = len(all_session_ids)
    blob["sessions_succeeded"] = len(all_session_ids)

    report.patterns = blob
    report.session_ids = list(all_session_ids)
    report.sessions_analyzed = len(all_session_ids)
    report.sessions_succeeded = len(all_session_ids)
    await db.commit()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _summary_response(s: EventSessionSummary) -> SessionSummaryResponse:
    return SessionSummaryResponse(
        id=str(s.id),
        session_id=s.session_id,
        summary=s.summary,
        model_used=s.model_used,
        video_validated=s.video_validated,
        event_count=s.event_count,
        replay_url=s.replay_url,
        replay_embed_token=s.replay_embed_token,
        session_metadata=s.session_metadata,
        created_at=s.created_at.isoformat(),
    )


def _run_response(run: AnalysisRun) -> EventAnalysisRunResponse:
    progress = get_run_progress(str(run.id)) or {}
    return EventAnalysisRunResponse(
        id=str(run.id),
        status=run.status,
        sessions_total=run.sessions_total,
        sessions_processed=run.sessions_processed,
        issues_found=run.issues_found,
        started_at=run.started_at.isoformat(),
        completed_at=run.completed_at.isoformat() if run.completed_at else None,
        current_phase=progress.get("current_phase"),
        phase_message=progress.get("phase_message"),
    )
