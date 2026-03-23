import logging
import uuid
from datetime import datetime, timezone
from typing import List, Optional
from urllib.parse import urlparse, urlunparse
import re

from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func, desc, update, delete, text, or_, and_, case
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from app.database import get_db
from app.models.project import Project
from app.models.issue import Issue
from app.models.issue_group import IssueGroup
from app.models.feedback_rule import FeedbackRule
from app.auth import AuthUser, get_current_user, get_project_for_user_or_admin

logger = logging.getLogger(__name__)

_DYNAMIC_SEGMENT_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
    r"|\d{6,}"
    r"|[0-9a-f]{24,}",
    re.IGNORECASE,
)


def _normalize_url_for_rule(url: Optional[str]) -> Optional[str]:
    if not url:
        return None
    try:
        parsed = urlparse(url)
        path = _DYNAMIC_SEGMENT_RE.sub("*", parsed.path)
        return urlunparse((parsed.scheme, parsed.netloc, path, "", "", ""))
    except Exception:
        return url


async def _extract_feedback_rule(
    db: AsyncSession,
    group: IssueGroup,
    feedback_type: str,
) -> None:
    """Extract a feedback rule from an issue group and its first occurrence."""
    occ_result = await db.execute(
        select(Issue)
        .where(Issue.group_id == group.id, Issue.project_id == group.project_id)
        .order_by(Issue.created_at.asc())
        .limit(1)
    )
    first_occ = occ_result.scalar_one_or_none()
    tech = (first_occ.technical_details or {}) if first_occ else {}

    signal = tech.get("signal") or group.type
    evidence = tech.get("evidence") or {}
    url = evidence.get("url")

    if feedback_type in ("false_positive", "deleted"):
        rule_type = "suppress"
    elif feedback_type == "not_relevant":
        rule_type = "deprioritize"
    else:
        rule_type = "boost"

    existing = await db.execute(
        select(FeedbackRule).where(
            FeedbackRule.project_id == group.project_id,
            FeedbackRule.source_group_id == group.id,
        )
    )
    existing_rule = existing.scalar_one_or_none()
    if existing_rule:
        existing_rule.rule_type = rule_type
        existing_rule.signal = signal
        existing_rule.url_pattern = _normalize_url_for_rule(url)
        existing_rule.element_pattern = group.affected_element
        existing_rule.source_feedback = feedback_type
        existing_rule.feedback_note = group.feedback_note
        existing_rule.updated_at = datetime.now(timezone.utc)
    else:
        rule = FeedbackRule(
            project_id=group.project_id,
            rule_type=rule_type,
            signal=signal,
            url_pattern=_normalize_url_for_rule(url),
            element_pattern=group.affected_element,
            source_feedback=feedback_type,
            source_group_id=group.id,
            feedback_note=group.feedback_note,
        )
        db.add(rule)

router = APIRouter(prefix="/api/projects/{project_id}/issue-groups", tags=["issue-groups"])


class IssueGroupResponse(BaseModel):
    id: str
    fingerprint: str
    type: str
    severity: str
    title: str
    description: Optional[str] = None
    affected_element: Optional[str] = None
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
    feedback: Optional[str]
    feedback_note: Optional[str]
    created_at: str


class IssueGroupListResponse(BaseModel):
    data: List[IssueGroupResponse]
    count: int


class IssueGroupStatsResponse(BaseModel):
    by_severity: dict
    by_status: dict
    by_source: dict


class IssueGroupUpdateRequest(BaseModel):
    status: Optional[str] = None
    linear_issue_id: Optional[str] = None
    feedback: Optional[str] = None
    feedback_note: Optional[str] = None


class MergeRequest(BaseModel):
    group_ids: List[str]


class SplitRequest(BaseModel):
    issue_ids: List[str]
    title: Optional[str] = None


class OccurrenceSummaryResponse(BaseModel):
    """Lightweight occurrence without technical_details (used for list view)."""
    id: str
    session_id: str
    severity: str
    title: str
    description: Optional[str] = None
    affected_element: Optional[str] = None
    user_journey: Optional[list]
    replay_url: Optional[str]
    replay_embed_token: Optional[str]
    session_metadata: Optional[dict]
    source: Optional[str]
    braintrust_trace_id: Optional[str]
    created_at: str


class OccurrenceResponse(OccurrenceSummaryResponse):
    """Full occurrence including technical_details."""
    technical_details: Optional[dict]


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
        feedback=g.feedback,
        feedback_note=g.feedback_note,
        created_at=g.created_at.isoformat(),
    )


def _occurrence_to_summary(i: Issue) -> OccurrenceSummaryResponse:
    return OccurrenceSummaryResponse(
        id=str(i.id),
        session_id=i.session_id,
        severity=i.severity,
        title=i.title,
        description=i.description,
        affected_element=i.affected_element,
        user_journey=i.user_journey,
        replay_url=i.replay_url,
        replay_embed_token=i.replay_embed_token,
        session_metadata=i.session_metadata,
        source=i.source,
        braintrust_trace_id=i.braintrust_trace_id,
        created_at=i.created_at.isoformat(),
    )


def _occurrence_to_response(i: Issue) -> OccurrenceResponse:
    return OccurrenceResponse(
        id=str(i.id),
        session_id=i.session_id,
        severity=i.severity,
        title=i.title,
        description=i.description,
        affected_element=i.affected_element,
        user_journey=i.user_journey,
        replay_url=i.replay_url,
        replay_embed_token=i.replay_embed_token,
        session_metadata=i.session_metadata,
        technical_details=i.technical_details,
        source=i.source,
        braintrust_trace_id=i.braintrust_trace_id,
        created_at=i.created_at.isoformat(),
    )


async def _verify_project(project_id: str, user: AuthUser, db: AsyncSession) -> Project:
    return await get_project_for_user_or_admin(db, project_id, user)


def _parse_uuid(value: str, label: str = "ID") -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except (ValueError, AttributeError):
        raise HTTPException(status_code=404, detail=f"Invalid {label}")


_DISMISSED_FEEDBACK = ("false_positive", "not_relevant")


@router.get("/", response_model=IssueGroupListResponse)
async def list_issue_groups(
    project_id: str,
    severity: Optional[str] = Query(None),
    type: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    source: Optional[str] = Query(None),
    feedback: Optional[str] = Query(None),
    affected_user: Optional[str] = Query(None, alias="affected_user"),
    view: Optional[str] = Query(None),
    sort_by: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    limit: int = Query(50, le=200),
    offset: int = Query(0),
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)
    pid = uuid.UUID(project_id)

    base = select(IssueGroup).where(IssueGroup.project_id == pid)

    # High-level view filter (open / resolved)
    if view == "open":
        base = base.where(
            IssueGroup.status != "resolved",
            or_(
                IssueGroup.feedback.is_(None),
                IssueGroup.feedback.notin_(_DISMISSED_FEEDBACK),
            ),
        )
    elif view == "resolved":
        base = base.where(
            or_(
                IssueGroup.status == "resolved",
                IssueGroup.feedback.in_(_DISMISSED_FEEDBACK),
            )
        )

    if severity:
        base = base.where(IssueGroup.severity == severity)
    if type:
        base = base.where(IssueGroup.type == type)
    if status:
        base = base.where(IssueGroup.status == status)
    if source:
        base = base.where(IssueGroup.source == source)
    if feedback == "none":
        base = base.where(IssueGroup.feedback.is_(None))
    elif feedback:
        base = base.where(IssueGroup.feedback == feedback)
    if affected_user:
        base = base.where(IssueGroup.affected_users.contains([affected_user]))

    # Text search with ILIKE; falls back to pg_trgm similarity
    if search:
        search_term = search.strip()
        ilike_pattern = f"%{search_term}%"
        ilike_filter = or_(
            IssueGroup.title.ilike(ilike_pattern),
            IssueGroup.description.ilike(ilike_pattern),
        )
        base_with_ilike = base.where(ilike_filter)

        # Try ILIKE first — only fall back to similarity if no results
        probe = await db.scalar(
            select(func.count()).select_from(
                base_with_ilike.limit(1).subquery()
            )
        ) or 0

        if probe > 0:
            base = base_with_ilike
        else:
            similarity_expr = func.similarity(IssueGroup.title, search_term)
            base = base.where(similarity_expr > 0.15)

    # Sorting
    if sort_by == "users":
        users_len = func.jsonb_array_length(
            func.coalesce(IssueGroup.affected_users, text("'[]'::jsonb"))
        )
        query = base.order_by(desc(users_len), desc(IssueGroup.last_seen))
    else:
        query = base.order_by(desc(IssueGroup.last_seen))

    # Use window function to get total count in the same query as data
    total_count_col = func.count().over().label("total_count")
    query = query.add_columns(total_count_col).limit(limit).offset(offset)
    result = await db.execute(query)
    rows = result.all()

    if rows:
        groups = [row[0] for row in rows]
        total = rows[0][1]
    else:
        groups = []
        total = 0

    return IssueGroupListResponse(
        data=[_group_to_response(g) for g in groups],
        count=total,
    )


@router.get("/stats", response_model=IssueGroupStatsResponse)
async def get_issue_group_stats(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)
    pid = uuid.UUID(project_id)

    rows = await db.execute(
        select(
            IssueGroup.severity,
            IssueGroup.status,
            IssueGroup.source,
            func.count().label("cnt"),
        )
        .where(IssueGroup.project_id == pid)
        .group_by(IssueGroup.severity, IssueGroup.status, IssueGroup.source)
    )

    by_severity: dict[str, int] = {}
    by_status: dict[str, int] = {}
    by_source: dict[str, int] = {}
    for sev, st, src, cnt in rows:
        by_severity[sev] = by_severity.get(sev, 0) + cnt
        by_status[st] = by_status.get(st, 0) + cnt
        if src:
            by_source[src] = by_source.get(src, 0) + cnt

    return IssueGroupStatsResponse(
        by_severity=by_severity,
        by_status=by_status,
        by_source=by_source,
    )


@router.get("/affected-users", response_model=List[str])
async def get_affected_users(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)
    pid = uuid.UUID(project_id)

    result = await db.execute(
        text(
            "SELECT DISTINCT u FROM issue_groups, "
            "jsonb_array_elements_text(affected_users) AS u "
            "WHERE project_id = :pid ORDER BY u"
        ),
        {"pid": str(pid)},
    )
    return [row[0] for row in result]


@router.get("/feedback-export")
async def export_feedback(
    project_id: str,
    feedback: Optional[str] = Query(None),
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Export issue groups that have feedback, enriched with detection context from the first occurrence."""
    await _verify_project(project_id, user, db)
    pid = uuid.UUID(project_id)

    query = select(IssueGroup).where(
        IssueGroup.project_id == pid,
        IssueGroup.feedback.isnot(None),
    )
    if feedback:
        query = query.where(IssueGroup.feedback == feedback)
    query = query.order_by(desc(IssueGroup.last_seen))

    result = await db.execute(query)
    groups = result.scalars().all()

    export_items = []
    for g in groups:
        occ_result = await db.execute(
            select(Issue)
            .where(Issue.group_id == g.id, Issue.project_id == pid)
            .order_by(desc(Issue.created_at))
            .limit(1)
        )
        first_occ = occ_result.scalar_one_or_none()
        tech = (first_occ.technical_details or {}) if first_occ else {}

        detection_context = {
            "signal": tech.get("signal"),
            "confidence": tech.get("confidence"),
            "confidence_tier": tech.get("confidence_tier"),
            "verification_status": tech.get("verification_status"),
            "verification_explanation": tech.get("verification_explanation"),
            "prompt_template": tech.get("signal"),
            "evidence": tech.get("evidence"),
        }

        export_items.append({
            "group_id": str(g.id),
            "fingerprint": g.fingerprint,
            "type": g.type,
            "severity": g.severity,
            "title": g.title,
            "description": g.description,
            "feedback": g.feedback,
            "feedback_note": g.feedback_note,
            "source": g.source,
            "occurrence_count": g.occurrence_count,
            "session_count": g.session_count,
            "detection_context": detection_context,
        })

    return export_items


@router.get("/{group_id}", response_model=IssueGroupResponse)
async def get_issue_group(
    project_id: str, group_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)
    gid = _parse_uuid(group_id, "group ID")
    pid = _parse_uuid(project_id, "project ID")

    result = await db.execute(
        select(IssueGroup).where(
            IssueGroup.id == gid,
            IssueGroup.project_id == pid,
        )
    )
    group = result.scalar_one_or_none()
    if not group:
        raise HTTPException(status_code=404, detail="Issue group not found")

    return _group_to_response(group)


@router.get("/{group_id}/occurrences", response_model=List[OccurrenceSummaryResponse])
async def list_group_occurrences(
    project_id: str, group_id: str,
    limit: int = Query(50, le=200),
    offset: int = Query(0),
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)
    pid = _parse_uuid(project_id, "project ID")
    gid = _parse_uuid(group_id, "group ID")

    grp = await db.execute(
        select(IssueGroup).where(IssueGroup.id == gid, IssueGroup.project_id == pid)
    )
    if not grp.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Issue group not found")

    # Exclude technical_details from list — fetch via dedicated endpoint per occurrence
    result = await db.execute(
        select(Issue)
        .where(Issue.group_id == gid, Issue.project_id == pid)
        .options(defer(Issue.technical_details))
        .order_by(desc(Issue.created_at))
        .limit(limit)
        .offset(offset)
    )
    issues = result.scalars().all()

    return [_occurrence_to_summary(i) for i in issues]


@router.get("/{group_id}/occurrences/{occurrence_id}", response_model=OccurrenceResponse)
async def get_occurrence_detail(
    project_id: str, group_id: str, occurrence_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get full occurrence details including technical_details."""
    await _verify_project(project_id, user, db)
    pid = _parse_uuid(project_id, "project ID")
    gid = _parse_uuid(group_id, "group ID")
    oid = _parse_uuid(occurrence_id, "occurrence ID")

    result = await db.execute(
        select(Issue).where(
            Issue.id == oid,
            Issue.group_id == gid,
            Issue.project_id == pid,
        )
    )
    issue = result.scalar_one_or_none()
    if not issue:
        raise HTTPException(status_code=404, detail="Occurrence not found")

    return _occurrence_to_response(issue)


@router.patch("/{group_id}", response_model=IssueGroupResponse)
async def update_issue_group(
    project_id: str, group_id: str, req: IssueGroupUpdateRequest,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)
    pid = _parse_uuid(project_id, "project ID")
    gid = _parse_uuid(group_id, "group ID")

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
    if req.feedback is not None:
        group.feedback = req.feedback if req.feedback != "" else None
        if req.feedback == "":
            group.feedback_note = None
    if req.feedback_note is not None and req.feedback != "":
        group.feedback_note = req.feedback_note

    await db.flush()

    # Extract feedback rules from user actions
    if req.feedback and req.feedback in ("false_positive", "not_relevant"):
        await _extract_feedback_rule(db, group, req.feedback)
    elif req.feedback == "":
        # Feedback cleared — remove any existing rule for this group
        await db.execute(
            delete(FeedbackRule).where(FeedbackRule.source_group_id == gid)
        )
    if req.status == "resolved":
        await _extract_feedback_rule(db, group, "resolved")

    await db.commit()
    await db.refresh(group)

    return _group_to_response(group)


async def _recalculate_group_stats(db: AsyncSession, group: IssueGroup) -> None:
    """Recalculate aggregated fields from the group's current issues."""
    issues_result = await db.execute(
        select(Issue).where(Issue.group_id == group.id)
    )
    issues = list(issues_result.scalars().all())
    group.occurrence_count = len(issues)
    session_ids = list({i.session_id for i in issues})
    group.session_count = len(session_ids)
    group.sample_session_ids = session_ids[-10:]
    if issues:
        sorted_issues = sorted(issues, key=lambda x: x.created_at, reverse=True)
        group.sample_replay_url = next(
            (i.replay_url for i in sorted_issues if i.replay_url),
            group.sample_replay_url,
        )
        users: list[str] = []
        for i in issues:
            meta = i.session_metadata or {}
            person = meta.get("person")
            name = None
            if isinstance(person, str) and person:
                name = person
            elif isinstance(person, dict):
                name = person.get("name")
                if not name:
                    dids = person.get("distinct_ids")
                    if isinstance(dids, list) and dids:
                        name = str(dids[0])
            if not name:
                name = meta.get("distinct_id")
            if name and name not in users:
                users.append(name)
        group.affected_users = users


@router.post("/repair-stats")
async def repair_all_group_stats(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)
    pid = _parse_uuid(project_id, "project ID")
    result = await db.execute(
        select(IssueGroup).where(IssueGroup.project_id == pid)
    )
    groups = result.scalars().all()
    for group in groups:
        await _recalculate_group_stats(db, group)
    await db.commit()
    return {"repaired": len(groups)}


@router.post("/merge", response_model=IssueGroupResponse)
async def merge_groups(
    project_id: str,
    body: MergeRequest,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)
    pid = _parse_uuid(project_id, "project ID")

    if len(body.group_ids) < 2:
        raise HTTPException(status_code=400, detail="Must select at least 2 groups to merge")

    gids = [_parse_uuid(gid, "group ID") for gid in body.group_ids]
    result = await db.execute(
        select(IssueGroup).where(IssueGroup.id.in_(gids), IssueGroup.project_id == pid)
    )
    groups = list(result.scalars().all())
    if len(groups) != len(gids):
        raise HTTPException(status_code=404, detail="One or more groups not found")

    # Surviving group = earliest first_seen
    surviving = min(groups, key=lambda g: g.first_seen)
    to_remove = [g for g in groups if g.id != surviving.id]

    for g in to_remove:
        # Move issues to surviving group
        await db.execute(
            update(Issue).where(Issue.group_id == g.id).values(group_id=surviving.id)
        )
        # Detach feedback rules
        await db.execute(
            update(FeedbackRule).where(FeedbackRule.source_group_id == g.id).values(source_group_id=None)
        )
        await db.delete(g)

    surviving_id = surviving.id
    first_seen = min(g.first_seen for g in groups)
    last_seen = max(g.last_seen for g in groups)

    await db.flush()
    db.expire_all()
    # Re-fetch surviving group after expiring identity map
    surviving = (await db.execute(
        select(IssueGroup).where(IssueGroup.id == surviving_id)
    )).scalar_one()
    await _recalculate_group_stats(db, surviving)
    surviving.pinned = True
    surviving.first_seen = first_seen
    surviving.last_seen = last_seen
    await db.commit()
    await db.refresh(surviving)

    return _group_to_response(surviving)


@router.post("/{group_id}/split")
async def split_group(
    project_id: str,
    group_id: str,
    body: SplitRequest,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)
    pid = _parse_uuid(project_id, "project ID")
    gid = _parse_uuid(group_id, "group ID")

    result = await db.execute(
        select(IssueGroup).where(IssueGroup.id == gid, IssueGroup.project_id == pid)
    )
    original = result.scalar_one_or_none()
    if not original:
        raise HTTPException(status_code=404, detail="Issue group not found")

    if not body.issue_ids:
        raise HTTPException(status_code=400, detail="No issues selected")

    issue_uuids = [_parse_uuid(iid, "issue ID") for iid in body.issue_ids]

    # Load all issues in the group
    all_issues_result = await db.execute(
        select(Issue).where(Issue.group_id == gid)
    )
    all_issues = list(all_issues_result.scalars().all())
    all_ids = {i.id for i in all_issues}
    split_ids = set(issue_uuids)

    if not split_ids.issubset(all_ids):
        raise HTTPException(status_code=400, detail="Some issues don't belong to this group")
    if split_ids == all_ids:
        raise HTTPException(status_code=400, detail="Cannot split all issues — at least one must remain")

    # Pick representative issue for the new group
    representative = next(i for i in all_issues if i.id in split_ids)
    split_issues = [i for i in all_issues if i.id in split_ids]
    remaining_issues = [i for i in all_issues if i.id not in split_ids]

    new_group = IssueGroup(
        project_id=pid,
        fingerprint=f"manual::{uuid.uuid4().hex}",
        type=representative.type,
        severity=representative.severity,
        title=body.title or representative.title,
        description=representative.description,
        affected_element=representative.affected_element,
        first_seen=min(i.created_at for i in split_issues),
        last_seen=max(i.created_at for i in split_issues),
        occurrence_count=0,
        session_count=0,
        status=original.status,
        source=original.source,
        pinned=True,
    )
    db.add(new_group)
    await db.flush()

    # Move issues to new group
    await db.execute(
        update(Issue).where(Issue.id.in_(issue_uuids)).values(group_id=new_group.id)
    )

    await _recalculate_group_stats(db, new_group)
    await _recalculate_group_stats(db, original)
    if remaining_issues:
        original.first_seen = min(i.created_at for i in remaining_issues)
        original.last_seen = max(i.created_at for i in remaining_issues)
    original.pinned = True
    await db.commit()
    await db.refresh(original)
    await db.refresh(new_group)

    return {
        "original_group": _group_to_response(original),
        "new_group": _group_to_response(new_group),
    }


@router.delete("/{group_id}", status_code=204)
async def delete_issue_group(
    project_id: str, group_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)
    pid = _parse_uuid(project_id, "project ID")
    gid = _parse_uuid(group_id, "group ID")

    result = await db.execute(
        select(IssueGroup).where(IssueGroup.id == gid, IssueGroup.project_id == pid)
    )
    group = result.scalar_one_or_none()
    if not group:
        raise HTTPException(status_code=404, detail="Issue group not found")

    await _extract_feedback_rule(db, group, "deleted")
    await db.flush()

    await db.execute(
        update(Issue).where(Issue.group_id == gid).values(group_id=None)
    )
    # Detach rule FK before deleting the group
    await db.execute(
        update(FeedbackRule)
        .where(FeedbackRule.source_group_id == gid)
        .values(source_group_id=None)
    )
    await db.delete(group)
    await db.commit()
