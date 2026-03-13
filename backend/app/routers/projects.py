import uuid
from typing import List

from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
import httpx

from app.database import get_db
from app.models.project import Project
from app.models.project_credential import ProjectCredential
from app.auth import AuthUser, get_current_user
from app.services.posthog_client import PostHogClient

router = APIRouter(prefix="/api/projects", tags=["projects"])


class ProjectCreate(BaseModel):
    name: str
    posthog_api_key: str
    posthog_host: str = "https://us.posthog.com"
    posthog_project_id: str


class ProjectResponse(BaseModel):
    id: str
    name: str
    posthog_host: str
    posthog_project_id: str
    created_at: str

    class Config:
        from_attributes = True


@router.get("/", response_model=List[ProjectResponse])
async def list_projects(user: AuthUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Project).where(Project.user_id == user.id).order_by(Project.created_at.desc()))
    projects = result.scalars().all()
    return [
        ProjectResponse(
            id=str(p.id), name=p.name, posthog_host=p.posthog_host,
            posthog_project_id=p.posthog_project_id, created_at=p.created_at.isoformat()
        )
        for p in projects
    ]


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

    return ProjectResponse(
        id=str(project.id), name=project.name,
        posthog_host=project.posthog_host, posthog_project_id=project.posthog_project_id,
        created_at=project.created_at.isoformat()
    )


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project(project_id: str, user: AuthUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Project).where(Project.id == uuid.UUID(project_id), Project.user_id == user.id)
    )
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    return ProjectResponse(
        id=str(project.id), name=project.name,
        posthog_host=project.posthog_host, posthog_project_id=project.posthog_project_id,
        created_at=project.created_at.isoformat()
    )


@router.delete("/{project_id}")
async def delete_project(project_id: str, user: AuthUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Project).where(Project.id == uuid.UUID(project_id), Project.user_id == user.id)
    )
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    await db.delete(project)
    await db.commit()
    return {"ok": True}
