import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from pydantic import BaseModel, Field
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.analysis_run import AnalysisRun
from app.models.project import Project
from app.models.session_rule import SessionRule
from app.auth import AuthUser, get_current_user, get_project_for_user_or_admin
from app.services.analysis_progress import initialize_run_progress, mark_run_failed
from app.services.cloud_tasks import is_cloud_tasks_enabled, enqueue_discover_and_process

STALE_RUN_THRESHOLD = timedelta(minutes=10)

router = APIRouter(
    prefix="/api/projects/{project_id}/session-rules",
    tags=["session-rules"],
)


class SessionRuleCreateRequest(BaseModel):
    name: str = Field(..., max_length=255)
    posthog_event_name: str = Field(..., max_length=255)
    property_filters: dict = Field(default_factory=dict)
    verification_prompt: str = Field(..., min_length=1)
    window_before_ms: int = Field(default=60000, ge=0)
    window_after_ms: int = Field(default=420000, ge=0)
    output_categories: Optional[list[str]] = None


class SessionRuleUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, max_length=255)
    posthog_event_name: Optional[str] = Field(default=None, max_length=255)
    property_filters: Optional[dict] = None
    verification_prompt: Optional[str] = None
    window_before_ms: Optional[int] = Field(default=None, ge=0)
    window_after_ms: Optional[int] = Field(default=None, ge=0)
    output_categories: Optional[list[str]] = None
    active: Optional[bool] = None


class SessionRuleResponse(BaseModel):
    id: str
    project_id: str
    name: str
    posthog_event_name: str
    property_filters: dict
    verification_prompt: str
    window_before_ms: int
    window_after_ms: int
    output_categories: Optional[list[str]]
    active: bool
    created_at: str
    updated_at: str


async def _verify_project(project_id: str, user: AuthUser, db: AsyncSession) -> Project:
    return await get_project_for_user_or_admin(db, project_id, user)


def _to_response(rule: SessionRule) -> SessionRuleResponse:
    return SessionRuleResponse(
        id=str(rule.id),
        project_id=str(rule.project_id),
        name=rule.name,
        posthog_event_name=rule.posthog_event_name,
        property_filters=rule.property_filters or {},
        verification_prompt=rule.verification_prompt,
        window_before_ms=rule.window_before_ms,
        window_after_ms=rule.window_after_ms,
        output_categories=rule.output_categories,
        active=rule.active,
        created_at=rule.created_at.isoformat(),
        updated_at=rule.updated_at.isoformat(),
    )


@router.get("/", response_model=list[SessionRuleResponse])
async def list_session_rules(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)
    pid = uuid.UUID(project_id)

    result = await db.execute(
        select(SessionRule)
        .where(SessionRule.project_id == pid)
        .order_by(SessionRule.created_at.desc())
    )
    return [_to_response(r) for r in result.scalars().all()]


@router.post("/", response_model=SessionRuleResponse, status_code=201)
async def create_session_rule(
    project_id: str,
    req: SessionRuleCreateRequest,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)
    pid = uuid.UUID(project_id)
    now = datetime.now(timezone.utc)

    rule = SessionRule(
        project_id=pid,
        name=req.name,
        posthog_event_name=req.posthog_event_name,
        property_filters=req.property_filters,
        verification_prompt=req.verification_prompt,
        window_before_ms=req.window_before_ms,
        window_after_ms=req.window_after_ms,
        output_categories=req.output_categories,
        created_at=now,
        updated_at=now,
    )
    db.add(rule)
    await db.commit()
    await db.refresh(rule)
    return _to_response(rule)


@router.get("/{rule_id}", response_model=SessionRuleResponse)
async def get_session_rule(
    project_id: str,
    rule_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)
    pid = uuid.UUID(project_id)

    result = await db.execute(
        select(SessionRule).where(
            SessionRule.id == uuid.UUID(rule_id),
            SessionRule.project_id == pid,
        )
    )
    rule = result.scalar_one_or_none()
    if not rule:
        raise HTTPException(status_code=404, detail="Session rule not found")
    return _to_response(rule)


@router.patch("/{rule_id}", response_model=SessionRuleResponse)
async def update_session_rule(
    project_id: str,
    rule_id: str,
    req: SessionRuleUpdateRequest,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)
    pid = uuid.UUID(project_id)

    result = await db.execute(
        select(SessionRule).where(
            SessionRule.id == uuid.UUID(rule_id),
            SessionRule.project_id == pid,
        )
    )
    rule = result.scalar_one_or_none()
    if not rule:
        raise HTTPException(status_code=404, detail="Session rule not found")

    update_fields = req.model_dump(exclude_unset=True)
    for field, value in update_fields.items():
        setattr(rule, field, value)
    rule.updated_at = datetime.now(timezone.utc)

    await db.commit()
    await db.refresh(rule)
    return _to_response(rule)


@router.delete("/{rule_id}", status_code=204)
async def delete_session_rule(
    project_id: str,
    rule_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)
    pid = uuid.UUID(project_id)

    result = await db.execute(
        select(SessionRule).where(
            SessionRule.id == uuid.UUID(rule_id),
            SessionRule.project_id == pid,
        )
    )
    rule = result.scalar_one_or_none()
    if not rule:
        raise HTTPException(status_code=404, detail="Session rule not found")

    await db.delete(rule)
    await db.commit()


class TriggerRuleRequest(BaseModel):
    session_count: int = Field(default=10, ge=1, le=100)


class TriggerRuleResponse(BaseModel):
    run_id: str
    status: str
    sessions_total: int


@router.post("/{rule_id}/trigger", response_model=TriggerRuleResponse, status_code=201)
async def trigger_session_rule(
    project_id: str,
    rule_id: str,
    req: TriggerRuleRequest,
    background_tasks: BackgroundTasks,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Manually trigger a session rule against N sessions containing its target event."""
    project = await _verify_project(project_id, user, db)
    pid = uuid.UUID(project_id)

    result = await db.execute(
        select(SessionRule).where(
            SessionRule.id == uuid.UUID(rule_id),
            SessionRule.project_id == pid,
        )
    )
    rule = result.scalar_one_or_none()
    if not rule:
        raise HTTPException(status_code=404, detail="Session rule not found")

    # Check for existing running analysis
    running_result = await db.execute(
        select(AnalysisRun).where(
            AnalysisRun.project_id == project.id,
            AnalysisRun.status == "running",
        )
    )
    running = running_result.scalar_one_or_none()
    if running:
        age = datetime.now(timezone.utc) - running.started_at
        if age > STALE_RUN_THRESHOLD:
            await mark_run_failed(
                str(running.id),
                error_message="Run exceeded stale timeout before a new rule trigger",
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

    requested_count = min(req.session_count, settings.MAX_SESSIONS_PER_ANALYSIS)

    run = AnalysisRun(
        project_id=project.id,
        sessions_total=requested_count,
        triggered_rule_id=rule.id,
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)
    initialize_run_progress(str(run.id), requested_count)

    custom_event = rule.posthog_event_name
    forced_rule_id = str(rule.id)
    filters_dict = {"custom_event": custom_event}

    try:
        if is_cloud_tasks_enabled():
            enqueue_discover_and_process(
                project_id=str(project.id),
                run_id=str(run.id),
                session_count=requested_count,
                force_reprocess=True,
                filters=filters_dict,
                custom_event=custom_event,
                forced_rule_id=forced_rule_id,
            )
        else:
            from app.workers.replay_processor import process_replays
            background_tasks.add_task(
                process_replays,
                project_id=str(project.id),
                run_id=str(run.id),
                session_count=requested_count,
                force_reprocess=True,
                filters=filters_dict,
                custom_event=custom_event,
                forced_rule_id=forced_rule_id,
            )
    except Exception as exc:
        await mark_run_failed(str(run.id), error_message=repr(exc))
        raise HTTPException(status_code=500, detail="Failed to start rule trigger") from exc

    return TriggerRuleResponse(
        run_id=str(run.id),
        status=run.status,
        sessions_total=requested_count,
    )
