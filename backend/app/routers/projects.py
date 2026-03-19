import uuid
from datetime import datetime, timezone
from typing import List, Optional

from pydantic import BaseModel
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
import httpx

from app.database import get_db
from app.models.project import Project
from app.models.project_credential import ProjectCredential
from app.auth import AuthUser, get_current_user, is_admin, get_project_for_user_or_admin
from app.services.posthog_client import PostHogClient
from app.services.cloud_tasks import is_cloud_tasks_enabled, enqueue_archive_and_delete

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


class ProjectResponse(BaseModel):
    id: str
    name: str
    posthog_host: str
    posthog_project_id: str
    review_required: bool = False
    analysis_filters: Optional[dict] = None
    created_at: str

    class Config:
        from_attributes = True


@router.get("/", response_model=List[ProjectResponse])
async def list_projects(user: AuthUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    query = select(Project).where(Project.deleted_at.is_(None)).order_by(Project.created_at.desc())
    if not is_admin(user):
        query = query.where(Project.user_id == user.id)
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
        await client.test_connection()
    except httpx.HTTPStatusError as e:
        status_code = e.response.status_code
        if status_code in (401, 403):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "PostHog credentials were rejected. Use a Personal API Key with access to "
                    "Session Recordings for this project, and verify the Project ID."
                ),
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Could not validate PostHog connection (HTTP {status_code}).",
        )
    except httpx.RequestError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Could not reach PostHog host. Check the PostHog host URL and your network access.",
        )

    project = Project(
        user_id=user.id,
        name=req.name,
        posthog_host=req.posthog_host.rstrip("/"),
        posthog_project_id=req.posthog_project_id,
    )
    db.add(project)
    await db.flush()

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
        created_at=p.created_at.isoformat(),
    )


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project(project_id: str, user: AuthUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    project = await get_project_for_user_or_admin(db, project_id, user)
    return _project_response(project)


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
