import logging
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from typing import Optional

import httpx
import sentry_sdk

logger = logging.getLogger(__name__)

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import AuthUser, get_current_user, get_project_for_user_or_admin, is_admin
from app.database import get_db
from app.models.integration_credential import IntegrationCredential
from app.models.issue import Issue
from app.models.pending_issue import PendingIssue
from app.models.project import Project
from app.models.project_credential import ProjectCredential
from app.services.posthog_client import PostHogClient
from src.posthog_pipeline.client.posthog_client import PostHogPermissionError
from app.services.slack_client import SlackClient
from src.posthog_pipeline.client.types import SessionRecordingMetadata

router = APIRouter(
    prefix="/api/projects/{project_id}/pending-issues",
    tags=["pending-issues"],
)


class PendingIssueResponse(BaseModel):
    id: str
    project_id: str
    session_id: str
    type: str
    severity: str
    title: str
    description: Optional[str] = None
    affected_element: Optional[str] = None
    user_journey: Optional[list | dict] = None
    technical_details: Optional[dict] = None
    replay_url: Optional[str] = None
    replay_embed_token: Optional[str] = None
    session_metadata: Optional[dict] = None
    fingerprint: Optional[str] = None
    source: Optional[str] = None
    braintrust_trace_id: Optional[str] = None
    review_status: str
    reviewed_at: Optional[str] = None
    rejection_reason: Optional[str] = None
    created_at: str

    class Config:
        from_attributes = True


class RejectRequest(BaseModel):
    reason: Optional[str] = None


class BulkActionRequest(BaseModel):
    canonical_pending_ids: list[str]
    action: str  # "approve" | "reject"
    reason: Optional[str] = None


class StatsResponse(BaseModel):
    pending: int
    approved: int
    rejected: int


class PendingGroupSummary(BaseModel):
    """One row per fingerprint (or single pending with no fingerprint)."""

    canonical_pending_id: str
    fingerprint: Optional[str] = None
    title: str
    type: str
    severity: str
    affected_element: Optional[str] = None
    session_count: int
    pending_ids: list[str]
    created_at: str
    replay_url: Optional[str] = None
    session_id: Optional[str] = None
    review_status: str
    technical_details: Optional[dict] = None


class PendingBundleResponse(BaseModel):
    canonical_pending_id: str
    fingerprint: Optional[str] = None
    session_count: int
    sessions: list[PendingIssueResponse]


class ApproveBundleRequest(BaseModel):
    pending_issue_ids: list[str]


async def _get_project_for_user(
    db: AsyncSession, project_id: str, user: AuthUser
) -> Project:
    return await get_project_for_user_or_admin(db, project_id, user)


def _to_response(pi: PendingIssue) -> PendingIssueResponse:
    return PendingIssueResponse(
        id=str(pi.id),
        project_id=str(pi.project_id),
        session_id=pi.session_id,
        type=pi.type,
        severity=pi.severity,
        title=pi.title,
        description=pi.description,
        affected_element=pi.affected_element,
        user_journey=pi.user_journey,
        technical_details=pi.technical_details,
        replay_url=pi.replay_url,
        replay_embed_token=pi.replay_embed_token,
        session_metadata=pi.session_metadata,
        fingerprint=pi.fingerprint,
        source=pi.source,
        braintrust_trace_id=pi.braintrust_trace_id,
        review_status=pi.review_status,
        reviewed_at=pi.reviewed_at.isoformat() if pi.reviewed_at else None,
        rejection_reason=pi.rejection_reason,
        created_at=pi.created_at.isoformat(),
    )


def _group_key(pi: PendingIssue) -> str:
    return pi.fingerprint if pi.fingerprint else str(pi.id)


async def _load_bundle_rows(
    db: AsyncSession,
    project_id: uuid.UUID,
    anchor_id: uuid.UUID,
    *,
    lock: bool = False,
) -> tuple[PendingIssue, list[PendingIssue]]:
    """All pending rows in the same review group as anchor (fingerprint or singleton).

    When *lock* is True the rows are selected FOR UPDATE so concurrent
    approve/reject requests on the same bundle are serialised.
    """
    anchor_q = select(PendingIssue).where(
        PendingIssue.id == anchor_id,
        PendingIssue.project_id == project_id,
    )
    if lock:
        anchor_q = anchor_q.with_for_update()
    result = await db.execute(anchor_q)
    anchor = result.scalar_one_or_none()
    if not anchor:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pending issue not found")

    if anchor.fingerprint:
        sib_q = (
            select(PendingIssue)
            .where(
                PendingIssue.project_id == project_id,
                PendingIssue.fingerprint == anchor.fingerprint,
                PendingIssue.review_status == anchor.review_status,
            )
            .order_by(PendingIssue.created_at.asc())
        )
        if lock:
            sib_q = sib_q.with_for_update()
        sib = await db.execute(sib_q)
        sessions = list(sib.scalars().all())
    else:
        sessions = [anchor]

    return anchor, sessions


def _reject_single(
    pending: PendingIssue,
    user_id: uuid.UUID,
    reason: Optional[str],
) -> None:
    now = datetime.now(timezone.utc)
    pending.review_status = "rejected"
    pending.reviewed_at = now
    pending.reviewed_by = user_id
    pending.rejection_reason = reason


async def _approve_single(
    db: AsyncSession, pending: PendingIssue, user_id: uuid.UUID
) -> Issue:
    """Promote a PendingIssue into the issues + issue_groups tables."""
    from app.services.issue_group_upsert import upsert_issue_group as _upsert_issue_group

    issue_dict = {
        "project_id": pending.project_id,
        "session_id": pending.session_id,
        "type": pending.type,
        "severity": pending.severity,
        "title": pending.title,
        "description": pending.description,
        "affected_element": pending.affected_element,
        "user_journey": pending.user_journey,
        "technical_details": pending.technical_details,
        "replay_url": pending.replay_url,
        "replay_embed_token": pending.replay_embed_token,
        "session_metadata": pending.session_metadata,
        "fingerprint": pending.fingerprint,
        "source": pending.source,
        "braintrust_trace_id": pending.braintrust_trace_id,
    }

    issue = Issue(**issue_dict)
    db.add(issue)
    await db.flush()

    recording_data = pending.recording_metadata or {}
    if recording_data:
        recording = SessionRecordingMetadata(**recording_data)
        await _upsert_issue_group(db, issue, issue_dict, recording)
    else:
        logger.warning(
            "PendingIssue %s approved without recording_metadata; issue group will not be created",
            pending.id,
        )

    now = datetime.now(timezone.utc)
    pending.review_status = "approved"
    pending.reviewed_at = now
    pending.reviewed_by = user_id

    return issue


async def _notify_slack_for_approved_issues(
    db: AsyncSession, project_id: uuid.UUID, issues: list[Issue]
) -> None:
    """Post each newly-approved issue to Slack (best-effort)."""
    if not issues:
        return

    creds_result = await db.execute(
        select(IntegrationCredential)
        .where(IntegrationCredential.project_id == project_id)
        .where(IntegrationCredential.type == "slack")
    )
    credentials = creds_result.scalar_one_or_none()
    if not credentials:
        return

    config = credentials.config or {}
    bot_token = config.get("bot_token", "")
    channel_id = config.get("channel_id", "")
    if not bot_token or not channel_id:
        return

    client = SlackClient(bot_token, channel_id)
    for issue in issues:
        try:
            await client.send_issue(issue)
        except Exception as exc:
            sentry_sdk.capture_exception(exc)
            logger.error("Slack notification failed for issue %s: %s", issue.id, exc)


@router.get("/stats", response_model=StatsResponse)
async def get_stats(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not is_admin(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    await _get_project_for_user(db, project_id, user)
    pid = uuid.UUID(project_id)

    result = await db.execute(
        select(PendingIssue.review_status, func.count())
        .where(PendingIssue.project_id == pid)
        .group_by(PendingIssue.review_status)
    )
    counts = {row[0]: row[1] for row in result.all()}
    return StatsResponse(
        pending=counts.get("pending", 0),
        approved=counts.get("approved", 0),
        rejected=counts.get("rejected", 0),
    )


@router.get("/", response_model=list[PendingIssueResponse])
async def list_pending_issues(
    project_id: str,
    review_status: Optional[str] = Query("pending"),
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not is_admin(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    await _get_project_for_user(db, project_id, user)
    pid = uuid.UUID(project_id)

    query = select(PendingIssue).where(PendingIssue.project_id == pid)
    if review_status:
        query = query.where(PendingIssue.review_status == review_status)
    query = query.order_by(PendingIssue.created_at.desc())

    result = await db.execute(query)
    return [_to_response(pi) for pi in result.scalars().all()]


@router.post("/approve-all")
async def approve_all(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    batch_size: int = 100,
):
    if not is_admin(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    await _get_project_for_user(db, project_id, user)
    pid = uuid.UUID(project_id)

    batch_size = min(max(batch_size, 1), 500)

    result = await db.execute(
        select(PendingIssue).where(
            PendingIssue.project_id == pid,
            PendingIssue.review_status == "pending",
        ).limit(batch_size)
    )
    pending_list = list(result.scalars().all())

    approved_issues: list[Issue] = []
    for pending in pending_list:
        issue = await _approve_single(db, pending, user.id)
        approved_issues.append(issue)

    await db.commit()

    await _notify_slack_for_approved_issues(db, pid, approved_issues)

    return {
        "ok": True,
        "approved_count": len(pending_list),
        "has_more": len(pending_list) == batch_size,
    }


@router.post("/bulk-action")
async def bulk_action(
    project_id: str,
    body: BulkActionRequest,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not is_admin(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    await _get_project_for_user(db, project_id, user)
    pid = uuid.UUID(project_id)

    if body.action not in ("approve", "reject"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="action must be 'approve' or 'reject'")
    if not body.canonical_pending_ids:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No issues selected")

    affected = 0
    approved_issues: list[Issue] = []

    for cid in body.canonical_pending_ids:
        try:
            aid = uuid.UUID(cid)
        except ValueError:
            continue

        try:
            anchor, sessions = await _load_bundle_rows(db, pid, aid, lock=True)
        except HTTPException:
            continue  # skip missing bundles

        for p in sessions:
            if body.action == "reject":
                if p.review_status == "rejected":
                    continue
                _reject_single(p, user.id, body.reason)
                affected += 1
            else:  # approve
                if p.review_status == "approved":
                    continue
                issue = await _approve_single(db, p, user.id)
                approved_issues.append(issue)
                affected += 1

    await db.commit()
    await _notify_slack_for_approved_issues(db, pid, approved_issues)

    return {"ok": True, "affected_count": affected}


EXCLUDED_FROM_GROUP_REASON = "Excluded from group approval (session not a bug)"


@router.get("/grouped", response_model=list[PendingGroupSummary])
async def list_pending_issues_grouped(
    project_id: str,
    review_status: Optional[str] = Query("pending"),
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not is_admin(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    await _get_project_for_user(db, project_id, user)
    pid = uuid.UUID(project_id)

    query = select(PendingIssue).where(PendingIssue.project_id == pid)
    if review_status:
        query = query.where(PendingIssue.review_status == review_status)
    query = query.order_by(PendingIssue.created_at.desc()).limit(500)

    result = await db.execute(query)
    rows = list(result.scalars().all())

    buckets: dict[str, list[PendingIssue]] = defaultdict(list)
    for pi in rows:
        buckets[_group_key(pi)].append(pi)

    summaries: list[PendingGroupSummary] = []
    for _key, members in buckets.items():
        ordered = sorted(members, key=lambda p: p.created_at)
        canon = ordered[0]
        latest = ordered[-1]
        summaries.append(
            PendingGroupSummary(
                canonical_pending_id=str(canon.id),
                fingerprint=canon.fingerprint,
                title=canon.title,
                type=canon.type,
                severity=canon.severity,
                affected_element=canon.affected_element,
                session_count=len(ordered),
                pending_ids=[str(p.id) for p in ordered],
                created_at=latest.created_at.isoformat(),
                replay_url=canon.replay_url,
                session_id=canon.session_id,
                review_status=canon.review_status,
                technical_details=canon.technical_details,
            )
        )

    summaries.sort(key=lambda s: s.created_at, reverse=True)
    return summaries


@router.get("/bundle/{pending_issue_id}", response_model=PendingBundleResponse)
async def get_pending_bundle(
    project_id: str,
    pending_issue_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not is_admin(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    await _get_project_for_user(db, project_id, user)
    pid = uuid.UUID(project_id)

    try:
        aid = uuid.UUID(pending_issue_id)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pending issue not found") from e

    anchor, sessions = await _load_bundle_rows(db, pid, aid)
    canon = min(sessions, key=lambda p: p.created_at)

    return PendingBundleResponse(
        canonical_pending_id=str(canon.id),
        fingerprint=anchor.fingerprint,
        session_count=len(sessions),
        sessions=[_to_response(p) for p in sessions],
    )


@router.post("/bundle/{pending_issue_id}/approve")
async def approve_pending_bundle(
    project_id: str,
    pending_issue_id: str,
    body: ApproveBundleRequest,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not is_admin(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    await _get_project_for_user(db, project_id, user)
    pid = uuid.UUID(project_id)

    try:
        aid = uuid.UUID(pending_issue_id)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pending issue not found") from e

    anchor, sessions = await _load_bundle_rows(db, pid, aid, lock=True)
    if anchor.review_status != "pending":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Bundle is not pending (anchor is {anchor.review_status})",
        )

    allowed = {str(p.id) for p in sessions}
    selected = [s for s in body.pending_issue_ids if s in allowed]
    if not selected:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Select at least one session in this group to approve",
        )
    extra = set(body.pending_issue_ids) - allowed
    if extra:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="pending_issue_ids must all belong to this fingerprint group",
        )

    selected_set = set(selected)
    approved_issues: list[Issue] = []

    for p in sessions:
        if str(p.id) in selected_set:
            # Safety guard: rows are locked via SELECT FOR UPDATE, but
            # defend against manual DB changes or unexpected state.
            if p.review_status != "pending":
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Pending row {p.id} is already {p.review_status}",
                )
            issue = await _approve_single(db, p, user.id)
            approved_issues.append(issue)
        else:
            if p.review_status == "pending":
                _reject_single(p, user.id, EXCLUDED_FROM_GROUP_REASON)

    await db.commit()
    await _notify_slack_for_approved_issues(db, pid, approved_issues)

    return {
        "ok": True,
        "approved_count": len(approved_issues),
        "rejected_excluded_count": len(sessions) - len(approved_issues),
    }


@router.post("/bundle/{pending_issue_id}/reject")
async def reject_pending_bundle(
    project_id: str,
    pending_issue_id: str,
    body: RejectRequest = RejectRequest(),
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not is_admin(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    await _get_project_for_user(db, project_id, user)
    pid = uuid.UUID(project_id)

    try:
        aid = uuid.UUID(pending_issue_id)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pending issue not found") from e

    anchor, sessions = await _load_bundle_rows(db, pid, aid, lock=True)
    if anchor.review_status != "pending":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Bundle is not pending (anchor is {anchor.review_status})",
        )

    for p in sessions:
        if p.review_status != "pending":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Pending row {p.id} is already {p.review_status}",
            )
        _reject_single(p, user.id, body.reason)

    await db.commit()
    return {"ok": True, "rejected_count": len(sessions)}


@router.get("/{pending_issue_id}", response_model=PendingIssueResponse)
async def get_pending_issue(
    project_id: str,
    pending_issue_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not is_admin(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    await _get_project_for_user(db, project_id, user)

    result = await db.execute(
        select(PendingIssue).where(
            PendingIssue.id == uuid.UUID(pending_issue_id),
            PendingIssue.project_id == uuid.UUID(project_id),
        )
    )
    pending = result.scalar_one_or_none()
    if not pending:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pending issue not found")

    return _to_response(pending)


@router.post("/{pending_issue_id}/approve")
async def approve_issue(
    project_id: str,
    pending_issue_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not is_admin(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    await _get_project_for_user(db, project_id, user)

    result = await db.execute(
        select(PendingIssue).where(
            PendingIssue.id == uuid.UUID(pending_issue_id),
            PendingIssue.project_id == uuid.UUID(project_id),
        )
    )
    pending = result.scalar_one_or_none()
    if not pending:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pending issue not found")
    if pending.review_status != "pending":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Issue already {pending.review_status}",
        )

    issue = await _approve_single(db, pending, user.id)
    await db.commit()

    await _notify_slack_for_approved_issues(db, uuid.UUID(project_id), [issue])

    return {"ok": True, "review_status": "approved"}


@router.post("/{pending_issue_id}/reject")
async def reject_issue(
    project_id: str,
    pending_issue_id: str,
    body: RejectRequest = RejectRequest(),
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not is_admin(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    await _get_project_for_user(db, project_id, user)

    result = await db.execute(
        select(PendingIssue).where(
            PendingIssue.id == uuid.UUID(pending_issue_id),
            PendingIssue.project_id == uuid.UUID(project_id),
        )
    )
    pending = result.scalar_one_or_none()
    if not pending:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pending issue not found")
    if pending.review_status != "pending":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Issue already {pending.review_status}",
        )

    _reject_single(pending, user.id, body.reason)

    await db.commit()
    return {"ok": True, "review_status": "rejected"}


@router.post("/{pending_issue_id}/enable-replay-embed", response_model=PendingIssueResponse)
async def enable_replay_embed(
    project_id: str,
    pending_issue_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await _get_project_for_user(db, project_id, user)
    pid = uuid.UUID(project_id)

    result = await db.execute(
        select(PendingIssue).where(
            PendingIssue.id == uuid.UUID(pending_issue_id),
            PendingIssue.project_id == pid,
        )
    )
    pending = result.scalar_one_or_none()
    if not pending:
        raise HTTPException(status_code=404, detail="Pending issue not found")

    if pending.replay_embed_token:
        return _to_response(pending)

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
        embed_token = await posthog.enable_sharing(pending.session_id)
    except PostHogPermissionError as e:
        logger.warning("Failed to enable sharing for session %s: %s", pending.session_id, e)
        raise HTTPException(
            status_code=403,
            detail=f"PostHog API key missing '{e.scope_hint}' scope. "
                   "Update your key at PostHog > Settings > Personal API Keys.",
        )
    except httpx.HTTPStatusError as e:
        logger.warning("Failed to enable sharing for session %s: %s", pending.session_id, e)
        raise HTTPException(status_code=502, detail="Could not enable PostHog sharing")
    except Exception as e:
        logger.warning("Failed to enable sharing for session %s: %s", pending.session_id, e)
        raise HTTPException(status_code=502, detail="Could not enable PostHog sharing")

    if not embed_token:
        raise HTTPException(status_code=502, detail="PostHog returned empty sharing token")

    pending.replay_embed_token = embed_token
    pending.replay_url = posthog.get_embed_url(embed_token)
    await db.commit()
    await db.refresh(pending)

    return _to_response(pending)
