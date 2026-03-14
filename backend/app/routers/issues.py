import logging
import uuid
from typing import List, Optional

import httpx
from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.project import Project
from app.models.project_credential import ProjectCredential
from app.models.issue import Issue
from app.auth import AuthUser, get_current_user
from app.services.posthog_client import PostHogClient

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/projects/{project_id}/issues", tags=["issues"])


class IssueResponse(BaseModel):
    id: str
    session_id: str
    type: str
    severity: str
    title: str
    description: Optional[str]
    affected_element: Optional[str]
    user_journey: Optional[list]
    technical_details: Optional[dict]
    replay_url: Optional[str]
    replay_embed_token: Optional[str]
    session_metadata: Optional[dict]
    status: str
    linear_issue_id: Optional[str]
    fingerprint: Optional[str]
    source: Optional[str]
    created_at: str


class SourceCount(BaseModel):
    source: str
    count: int


class IssueStatsResponse(BaseModel):
    total: int
    critical: int
    high: int
    medium: int
    low: int
    open: int
    resolved: int
    by_source: List[SourceCount]


class IssueUpdateRequest(BaseModel):
    status: Optional[str] = None
    linear_issue_id: Optional[str] = None


def _issue_to_response(i: Issue) -> IssueResponse:
    return IssueResponse(
        id=str(i.id), session_id=i.session_id, type=i.type, severity=i.severity,
        title=i.title, description=i.description, affected_element=i.affected_element,
        user_journey=i.user_journey, technical_details=i.technical_details,
        replay_url=i.replay_url, replay_embed_token=i.replay_embed_token,
        session_metadata=i.session_metadata, status=i.status,
        linear_issue_id=i.linear_issue_id, fingerprint=i.fingerprint,
        source=i.source, created_at=i.created_at.isoformat(),
    )


async def _verify_project(project_id: str, user: AuthUser, db: AsyncSession) -> Project:
    result = await db.execute(
        select(Project).where(Project.id == uuid.UUID(project_id), Project.user_id == user.id)
    )
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


@router.get("/", response_model=List[IssueResponse])
async def list_issues(
    project_id: str,
    severity: Optional[str] = Query(None),
    type: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    session_id: Optional[str] = Query(None),
    source: Optional[str] = Query(None),
    limit: int = Query(50, le=200),
    offset: int = Query(0),
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)

    query = select(Issue).where(Issue.project_id == uuid.UUID(project_id))
    if severity:
        query = query.where(Issue.severity == severity)
    if type:
        query = query.where(Issue.type == type)
    if status:
        query = query.where(Issue.status == status)
    if session_id:
        query = query.where(Issue.session_id == session_id)
    if source:
        query = query.where(Issue.source == source)

    query = query.order_by(desc(Issue.created_at)).limit(limit).offset(offset)
    result = await db.execute(query)
    issues = result.scalars().all()

    return [_issue_to_response(i) for i in issues]


@router.get("/stats", response_model=IssueStatsResponse)
async def get_issue_stats(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)
    pid = uuid.UUID(project_id)

    total = await db.scalar(select(func.count()).where(Issue.project_id == pid))
    critical = await db.scalar(select(func.count()).where(Issue.project_id == pid, Issue.severity == "critical"))
    high = await db.scalar(select(func.count()).where(Issue.project_id == pid, Issue.severity == "high"))
    medium = await db.scalar(select(func.count()).where(Issue.project_id == pid, Issue.severity == "medium"))
    low = await db.scalar(select(func.count()).where(Issue.project_id == pid, Issue.severity == "low"))
    open_count = await db.scalar(select(func.count()).where(Issue.project_id == pid, Issue.status == "open"))
    resolved = await db.scalar(select(func.count()).where(Issue.project_id == pid, Issue.status == "resolved"))

    source_rows = await db.execute(
        select(Issue.source, func.count())
        .where(Issue.project_id == pid, Issue.source.is_not(None))
        .group_by(Issue.source)
        .order_by(func.count().desc())
    )
    by_source = [SourceCount(source=row[0], count=row[1]) for row in source_rows]

    return IssueStatsResponse(
        total=total or 0, critical=critical or 0, high=high or 0,
        medium=medium or 0, low=low or 0, open=open_count or 0, resolved=resolved or 0,
        by_source=by_source,
    )


@router.get("/{issue_id}", response_model=IssueResponse)
async def get_issue(
    project_id: str, issue_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)

    result = await db.execute(
        select(Issue).where(Issue.id == uuid.UUID(issue_id), Issue.project_id == uuid.UUID(project_id))
    )
    issue = result.scalar_one_or_none()
    if not issue:
        raise HTTPException(status_code=404, detail="Issue not found")

    return _issue_to_response(issue)


@router.delete("/{issue_id}", status_code=204)
async def delete_issue(
    project_id: str, issue_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)

    result = await db.execute(
        select(Issue).where(Issue.id == uuid.UUID(issue_id), Issue.project_id == uuid.UUID(project_id))
    )
    issue = result.scalar_one_or_none()
    if not issue:
        raise HTTPException(status_code=404, detail="Issue not found")

    await db.delete(issue)
    await db.commit()


@router.get("/{issue_id}/related", response_model=List[IssueResponse])
async def get_related_issues(
    project_id: str, issue_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return other issues with the same fingerprint (same bug in other sessions)."""
    await _verify_project(project_id, user, db)
    pid = uuid.UUID(project_id)

    result = await db.execute(
        select(Issue).where(Issue.id == uuid.UUID(issue_id), Issue.project_id == pid)
    )
    issue = result.scalar_one_or_none()
    if not issue:
        raise HTTPException(status_code=404, detail="Issue not found")

    if not issue.fingerprint:
        return []

    result = await db.execute(
        select(Issue)
        .where(Issue.project_id == pid, Issue.fingerprint == issue.fingerprint, Issue.id != issue.id)
        .order_by(desc(Issue.created_at))
        .limit(50)
    )
    related = result.scalars().all()
    return [_issue_to_response(i) for i in related]


@router.patch("/{issue_id}", response_model=IssueResponse)
async def update_issue(
    project_id: str, issue_id: str, req: IssueUpdateRequest,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)

    result = await db.execute(
        select(Issue).where(Issue.id == uuid.UUID(issue_id), Issue.project_id == uuid.UUID(project_id))
    )
    issue = result.scalar_one_or_none()
    if not issue:
        raise HTTPException(status_code=404, detail="Issue not found")

    if req.status is not None:
        issue.status = req.status
    if req.linear_issue_id is not None:
        issue.linear_issue_id = req.linear_issue_id

    await db.commit()
    await db.refresh(issue)

    return _issue_to_response(issue)


@router.post("/{issue_id}/enable-replay-embed", response_model=IssueResponse)
async def enable_replay_embed(
    project_id: str, issue_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Enable PostHog sharing for this issue's session and update the embed URL."""
    project = await _verify_project(project_id, user, db)
    pid = uuid.UUID(project_id)

    result = await db.execute(
        select(Issue).where(Issue.id == uuid.UUID(issue_id), Issue.project_id == pid)
    )
    issue = result.scalar_one_or_none()
    if not issue:
        raise HTTPException(status_code=404, detail="Issue not found")

    if issue.replay_embed_token:
        return _issue_to_response(issue)

    creds_result = await db.execute(
        select(ProjectCredential).where(ProjectCredential.project_id == project.id)
    )
    credentials = creds_result.scalar_one_or_none()
    if not credentials:
        raise HTTPException(status_code=400, detail="Project credentials not configured")

    posthog = PostHogClient(
        api_key=credentials.posthog_api_key,
        host=project.posthog_host,
        project_id=project.posthog_project_id,
    )

    try:
        embed_token = await posthog.enable_sharing(issue.session_id)
    except httpx.HTTPStatusError as e:
        logger.warning("Failed to enable sharing for session %s: %s", issue.session_id, e)
        if e.response.status_code == 403:
            raise HTTPException(
                status_code=403,
                detail="PostHog API key missing 'sharing_configuration:write' scope. "
                       "Update your key at PostHog > Settings > Personal API Keys.",
            )
        raise HTTPException(status_code=502, detail="Could not enable PostHog sharing")
    except Exception as e:
        logger.warning("Failed to enable sharing for session %s: %s", issue.session_id, e)
        raise HTTPException(status_code=502, detail="Could not enable PostHog sharing")

    if not embed_token:
        raise HTTPException(status_code=502, detail="PostHog returned empty sharing token")

    issue.replay_embed_token = embed_token
    issue.replay_url = posthog.get_embed_url(embed_token)
    await db.commit()
    await db.refresh(issue)

    return _issue_to_response(issue)
