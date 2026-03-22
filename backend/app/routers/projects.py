import uuid
from datetime import datetime, timezone
from typing import List, Optional

from pydantic import BaseModel, field_validator
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
import httpx

from app.database import get_db
from app.models.project import Project
from app.models.project_access import ProjectAccess
from app.models.project_credential import ProjectCredential
from app.auth import AuthUser, get_current_user, is_admin, get_project_for_user_or_admin
from app.services.posthog_client import PostHogClient
from src.posthog_pipeline.client.posthog_client import PostHogPermissionError
from app.services.cloud_tasks import is_cloud_tasks_enabled, enqueue_archive_and_delete
from app.routers.integrations import get_valid_posthog_token
from app.services.project_access import (
    count_project_members,
    get_auth_user_id_by_email,
    get_effective_user_email,
    normalize_project_member_email,
)

router = APIRouter(prefix="/api/projects", tags=["projects"])


class ProjectCreate(BaseModel):
    name: str
    posthog_api_key: str
    posthog_host: str = "https://us.posthog.com"
    posthog_project_id: str


class ProjectUpdate(BaseModel):
    review_required: Optional[bool] = None
    analysis_filters: Optional[dict] = None


class ProjectDeleteConfirm(BaseModel):
    confirm_name: str


class ProjectMemberCreate(BaseModel):
    email: str

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        normalized = normalize_project_member_email(value)
        if "@" not in normalized:
            raise ValueError("Enter a valid email address")
        return normalized


class ProjectResponse(BaseModel):
    id: str
    name: str
    posthog_host: str
    posthog_project_id: str
    review_required: bool = False
    analysis_filters: Optional[dict] = None
    posthog_status: str = "ok"
    posthog_status_message: Optional[str] = None
    created_at: str

    class Config:
        from_attributes = True


class ProjectMemberResponse(BaseModel):
    email: str
    user_id: Optional[str] = None
    is_pending: bool
    created_at: str


@router.get("/", response_model=List[ProjectResponse])
async def list_projects(user: AuthUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    query = select(Project).where(Project.deleted_at.is_(None)).order_by(Project.created_at.desc())
    if not is_admin(user):
        query = (
            select(Project)
            .join(ProjectAccess, ProjectAccess.project_id == Project.id)
            .where(
                Project.deleted_at.is_(None),
                ProjectAccess.user_id == user.id,
            )
            .order_by(Project.created_at.desc())
        )
    result = await db.execute(query)
    projects = result.scalars().all()
    return [_project_response(p) for p in projects]


@router.post("/", response_model=ProjectResponse)
async def create_project(req: ProjectCreate, user: AuthUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    client = PostHogClient(
        api_key=req.posthog_api_key,
        host=req.posthog_host.rstrip("/"),
        project_id=req.posthog_project_id,
    )
    try:
        results = await client.test_all_permissions()
    except httpx.RequestError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Could not reach PostHog host. Check the PostHog host URL and your network access.",
        )

    # A 401 on any probe means the key itself is invalid
    for scope, result in results.items():
        if result.get("status") == 401:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="PostHog API key is invalid or expired. Please create a new Personal API Key.",
            )

    missing = [scope for scope, result in results.items() if not result["ok"]]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "message": "Your PostHog API key is missing required permissions.",
                "missing_scopes": missing,
            },
        )

    project = Project(
        user_id=user.id,
        name=req.name,
        posthog_host=req.posthog_host.rstrip("/"),
        posthog_project_id=req.posthog_project_id,
    )
    db.add(project)
    await db.flush()

    owner_email = await get_effective_user_email(db, user)
    db.add(
        ProjectAccess(
            project_id=project.id,
            email=owner_email,
            user_id=user.id,
            added_by=user.id,
        )
    )

    credentials = ProjectCredential(
        project_id=project.id,
        posthog_api_key=req.posthog_api_key,
    )
    db.add(credentials)
    await db.commit()
    await db.refresh(project)

    return _project_response(project)


def _project_response(p: Project) -> ProjectResponse:
    return ProjectResponse(
        id=str(p.id),
        name=p.name,
        posthog_host=p.posthog_host,
        posthog_project_id=p.posthog_project_id,
        review_required=p.review_required,
        analysis_filters=p.analysis_filters,
        posthog_status=p.posthog_status or "ok",
        posthog_status_message=p.posthog_status_message,
        created_at=p.created_at.isoformat(),
    )


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project(project_id: str, user: AuthUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    project = await get_project_for_user_or_admin(db, project_id, user)
    return _project_response(project)


def _project_member_response(member: ProjectAccess) -> ProjectMemberResponse:
    return ProjectMemberResponse(
        email=member.email,
        user_id=str(member.user_id) if member.user_id else None,
        is_pending=member.user_id is None,
        created_at=member.created_at.isoformat(),
    )


@router.get("/{project_id}/members", response_model=List[ProjectMemberResponse])
async def list_project_members(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await get_project_for_user_or_admin(db, project_id, user)
    result = await db.execute(
        select(ProjectAccess)
        .where(ProjectAccess.project_id == project.id)
        .order_by(ProjectAccess.created_at.asc(), ProjectAccess.email.asc())
    )
    return [_project_member_response(member) for member in result.scalars().all()]


@router.post("/{project_id}/members", response_model=ProjectMemberResponse)
async def add_project_member(
    project_id: str,
    body: ProjectMemberCreate,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await get_project_for_user_or_admin(db, project_id, user)
    normalized_email = body.email
    resolved_user_id = await get_auth_user_id_by_email(db, normalized_email)

    existing = await db.execute(
        select(ProjectAccess).where(
            ProjectAccess.project_id == project.id,
            ProjectAccess.email == normalized_email,
        )
    )
    member = existing.scalar_one_or_none()
    if member:
        if member.user_id is None and resolved_user_id is not None:
            member.user_id = resolved_user_id
            await db.commit()
            await db.refresh(member)
        return _project_member_response(member)

    if resolved_user_id is not None:
        existing_for_user = await db.execute(
            select(ProjectAccess).where(
                ProjectAccess.project_id == project.id,
                ProjectAccess.user_id == resolved_user_id,
            )
        )
        duplicate_user = existing_for_user.scalar_one_or_none()
        if duplicate_user:
            return _project_member_response(duplicate_user)

    member = ProjectAccess(
        project_id=project.id,
        email=normalized_email,
        user_id=resolved_user_id,
        added_by=user.id,
    )
    db.add(member)
    await db.commit()
    await db.refresh(member)
    return _project_member_response(member)


@router.delete("/{project_id}/members/{member_email:path}", status_code=204)
async def remove_project_member(
    project_id: str,
    member_email: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await get_project_for_user_or_admin(db, project_id, user)
    normalized_email = normalize_project_member_email(member_email)
    member_result = await db.execute(
        select(ProjectAccess).where(
            ProjectAccess.project_id == project.id,
            ProjectAccess.email == normalized_email,
        )
    )
    member = member_result.scalar_one_or_none()
    if not member:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found")

    member_count = await count_project_members(db, project.id)
    if member_count <= 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Projects must keep at least one member",
        )

    await db.delete(member)
    await db.commit()


@router.patch("/{project_id}", response_model=ProjectResponse)
async def update_project(
    project_id: str,
    body: ProjectUpdate,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await get_project_for_user_or_admin(db, project_id, user)

    if body.review_required is not None:
        project.review_required = body.review_required
    if body.analysis_filters is not None:
        project.analysis_filters = body.analysis_filters if body.analysis_filters else None

    await db.commit()
    await db.refresh(project)
    return _project_response(project)


@router.delete("/{project_id}", status_code=202)
async def delete_project(
    project_id: str,
    body: ProjectDeleteConfirm,
    background_tasks: BackgroundTasks,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await get_project_for_user_or_admin(db, project_id, user)

    if body.confirm_name != project.name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Project name does not match",
        )

    project.deleted_at = datetime.now(timezone.utc)
    await db.commit()

    if is_cloud_tasks_enabled():
        enqueue_archive_and_delete(
            project_id=str(project.id),
            deleted_by=str(user.id),
        )
    else:
        from app.workers.project_deleter import archive_and_delete_project
        background_tasks.add_task(
            archive_and_delete_project,
            str(project.id),
            str(user.id),
        )

    return {"ok": True, "status": "deleting"}


@router.get("/{project_id}/posthog/event-definitions")
async def list_posthog_event_definitions(
    project_id: str,
    search: Optional[str] = None,
    limit: int = Query(default=50, ge=1, le=200),
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return the top N most recently seen custom events from PostHog."""
    project = await get_project_for_user_or_admin(db, project_id, user)

    cred_result = await db.execute(
        select(ProjectCredential).where(
            ProjectCredential.project_id == project.id
        )
    )
    credentials = cred_result.scalar_one_or_none()
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="PostHog credentials not found for this project",
        )

    oauth_token = await get_valid_posthog_token(project.id, db)
    api_key = oauth_token or credentials.posthog_api_key

    client = PostHogClient(
        api_key=api_key,
        host=project.posthog_host,
        project_id=project.posthog_project_id,
    )

    try:
        events = await client.get_event_definitions(search=search, limit=limit)
    except PostHogPermissionError as e:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"PostHog rejected the request — check API key permissions ({e.scope_hint} scope required).",
        )
    except httpx.HTTPStatusError as e:
        code = e.response.status_code
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"PostHog API error (HTTP {code})",
        )
    except httpx.RequestError:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not reach PostHog — check the host URL.",
        )

    return {"events": events}


@router.post("/{project_id}/posthog/clear-error")
async def clear_posthog_error(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Re-validate PostHog permissions and clear the error status if all pass."""
    project = await get_project_for_user_or_admin(db, project_id, user)

    cred_result = await db.execute(
        select(ProjectCredential).where(
            ProjectCredential.project_id == project.id
        )
    )
    credentials = cred_result.scalar_one_or_none()
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="PostHog credentials not found for this project",
        )

    oauth_token = await get_valid_posthog_token(project.id, db)
    api_key = oauth_token or credentials.posthog_api_key

    client = PostHogClient(
        api_key=api_key,
        host=project.posthog_host,
        project_id=project.posthog_project_id,
    )

    try:
        results = await client.test_all_permissions()
    except httpx.RequestError:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not reach PostHog host.",
        )

    missing = [scope for scope, result in results.items() if not result["ok"]]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "message": "PostHog API key is still missing required permissions.",
                "missing_scopes": missing,
            },
        )

    project.posthog_status = "ok"
    project.posthog_status_message = None
    await db.commit()

    return {"ok": True}
