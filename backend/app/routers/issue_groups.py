import logging
import uuid
from typing import List, Optional

from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func, desc, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.project import Project
from app.models.issue import Issue
from app.models.issue_group import IssueGroup
from app.auth import AuthUser, get_current_user

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/projects/{project_id}/issue-groups", tags=["issue-groups"])


class IssueGroupResponse(BaseModel):
    id: str
    fingerprint: str
    type: str
    severity: str
    title: str
    description: Optional[str]
    affected_element: Optional[str]
    first_seen: str
    last_seen: str
    occurrence_count: int
    session_count: int
    affected_users: Optional[list]
    sample_session_ids: Optional[list]
    sample_replay_url: Optional[str]
    status: str
    linear_issue_id: Optional[str]
    source: Optional[str]
    created_at: str


class IssueGroupStatsResponse(BaseModel):
    total: int
    critical: int
    high: int
    medium: int
    low: int
    open: int
    resolved: int


class IssueGroupUpdateRequest(BaseModel):
    status: Optional[str] = None
    linear_issue_id: Optional[str] = None


class OccurrenceResponse(BaseModel):
    id: str
    session_id: str
    severity: str
    title: str
    replay_url: Optional[str]
    replay_embed_token: Optional[str]
    session_metadata: Optional[dict]
    technical_details: Optional[dict]
    source: Optional[str]
    created_at: str


def _group_to_response(g: IssueGroup) -> IssueGroupResponse:
    return IssueGroupResponse(
        id=str(g.id),
        fingerprint=g.fingerprint,
        type=g.type,
        severity=g.severity,
        title=g.title,
        description=g.description,
        affected_element=g.affected_element,
        first_seen=g.first_seen.isoformat(),
        last_seen=g.last_seen.isoformat(),
        occurrence_count=g.occurrence_count,
        session_count=g.session_count,
        affected_users=g.affected_users,
        sample_session_ids=g.sample_session_ids,
        sample_replay_url=g.sample_replay_url,
        status=g.status,
        linear_issue_id=g.linear_issue_id,
        source=g.source,
        created_at=g.created_at.isoformat(),
    )


def _occurrence_to_response(i: Issue) -> OccurrenceResponse:
    return OccurrenceResponse(
        id=str(i.id),
        session_id=i.session_id,
        severity=i.severity,
        title=i.title,
        replay_url=i.replay_url,
        replay_embed_token=i.replay_embed_token,
        session_metadata=i.session_metadata,
        technical_details=i.technical_details,
        source=i.source,
        created_at=i.created_at.isoformat(),
    )


async def _verify_project(project_id: str, user: AuthUser, db: AsyncSession) -> Project:
    result = await db.execute(
        select(Project).where(Project.id == uuid.UUID(project_id), Project.user_id == user.id)
    )
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


@router.get("/", response_model=List[IssueGroupResponse])
async def list_issue_groups(
    project_id: str,
    severity: Optional[str] = Query(None),
    type: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    source: Optional[str] = Query(None),
    affected_user: Optional[str] = Query(None, alias="affected_user"),
    limit: int = Query(50, le=200),
    offset: int = Query(0),
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)
    pid = uuid.UUID(project_id)

    query = select(IssueGroup).where(IssueGroup.project_id == pid)
    if severity:
        query = query.where(IssueGroup.severity == severity)
    if type:
        query = query.where(IssueGroup.type == type)
    if status:
        query = query.where(IssueGroup.status == status)
    if source:
        query = query.where(IssueGroup.source == source)
    if affected_user:
        query = query.where(IssueGroup.affected_users.contains([affected_user]))

    query = query.order_by(desc(IssueGroup.last_seen)).limit(limit).offset(offset)
    result = await db.execute(query)
    groups = result.scalars().all()

    return [_group_to_response(g) for g in groups]


@router.get("/stats", response_model=IssueGroupStatsResponse)
async def get_issue_group_stats(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)
    pid = uuid.UUID(project_id)

    base = select(func.count()).select_from(IssueGroup).where(IssueGroup.project_id == pid)
    total = await db.scalar(base) or 0
    critical = await db.scalar(base.where(IssueGroup.severity == "critical")) or 0
    high = await db.scalar(base.where(IssueGroup.severity == "high")) or 0
    medium = await db.scalar(base.where(IssueGroup.severity == "medium")) or 0
    low = await db.scalar(base.where(IssueGroup.severity == "low")) or 0
    open_count = await db.scalar(base.where(IssueGroup.status == "open")) or 0
    resolved = await db.scalar(base.where(IssueGroup.status == "resolved")) or 0

    return IssueGroupStatsResponse(
        total=total, critical=critical, high=high,
        medium=medium, low=low, open=open_count, resolved=resolved,
    )


@router.get("/{group_id}", response_model=IssueGroupResponse)
async def get_issue_group(
    project_id: str, group_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)

    result = await db.execute(
        select(IssueGroup).where(
            IssueGroup.id == uuid.UUID(group_id),
            IssueGroup.project_id == uuid.UUID(project_id),
        )
    )
    group = result.scalar_one_or_none()
    if not group:
        raise HTTPException(status_code=404, detail="Issue group not found")

    return _group_to_response(group)


@router.get("/{group_id}/occurrences", response_model=List[OccurrenceResponse])
async def list_group_occurrences(
    project_id: str, group_id: str,
    limit: int = Query(50, le=200),
    offset: int = Query(0),
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)
    pid = uuid.UUID(project_id)
    gid = uuid.UUID(group_id)

    grp = await db.execute(
        select(IssueGroup).where(IssueGroup.id == gid, IssueGroup.project_id == pid)
    )
    if not grp.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Issue group not found")

    result = await db.execute(
        select(Issue)
        .where(Issue.group_id == gid, Issue.project_id == pid)
        .order_by(desc(Issue.created_at))
        .limit(limit)
        .offset(offset)
    )
    issues = result.scalars().all()

    return [_occurrence_to_response(i) for i in issues]


@router.patch("/{group_id}", response_model=IssueGroupResponse)
async def update_issue_group(
    project_id: str, group_id: str, req: IssueGroupUpdateRequest,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)
    pid = uuid.UUID(project_id)
    gid = uuid.UUID(group_id)

    result = await db.execute(
        select(IssueGroup).where(IssueGroup.id == gid, IssueGroup.project_id == pid)
    )
    group = result.scalar_one_or_none()
    if not group:
        raise HTTPException(status_code=404, detail="Issue group not found")

    if req.status is not None:
        group.status = req.status
        await db.execute(
            update(Issue)
            .where(Issue.group_id == gid)
            .values(status=req.status)
        )
    if req.linear_issue_id is not None:
        group.linear_issue_id = req.linear_issue_id

    await db.commit()
    await db.refresh(group)

    return _group_to_response(group)


@router.delete("/{group_id}", status_code=204)
async def delete_issue_group(
    project_id: str, group_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)
    pid = uuid.UUID(project_id)
    gid = uuid.UUID(group_id)

    result = await db.execute(
        select(IssueGroup).where(IssueGroup.id == gid, IssueGroup.project_id == pid)
    )
    group = result.scalar_one_or_none()
    if not group:
        raise HTTPException(status_code=404, detail="Issue group not found")

    await db.execute(
        update(Issue).where(Issue.group_id == gid).values(group_id=None)
    )
    await db.delete(group)
    await db.commit()
