import logging
import uuid
from datetime import datetime, timezone
from typing import List, Optional
from urllib.parse import urlparse, urlunparse
import re

from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy import select, func, desc, update, delete, text, or_, and_, case
from sqlalchemy.ext.asyncio import AsyncSession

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


class OccurrenceResponse(BaseModel):
    id: str
    session_id: str
    severity: str
    title: str
    user_journey: Optional[list]
    replay_url: Optional[str]
    replay_embed_token: Optional[str]
    session_metadata: Optional[dict]
    technical_details: Optional[dict]
    source: Optional[str]
    braintrust_trace_id: Optional[str]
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
        feedback=g.feedback,
        feedback_note=g.feedback_note,
        created_at=g.created_at.isoformat(),
    )


def _occurrence_to_response(i: Issue) -> OccurrenceResponse:
    return OccurrenceResponse(
        id=str(i.id),
        session_id=i.session_id,
        severity=i.severity,
        title=i.title,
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

        ilike_count = await db.scalar(
            select(func.count()).select_from(
                base.where(ilike_filter).subquery()
            )
        ) or 0

        if ilike_count > 0:
            base = base.where(ilike_filter)
        else:
            similarity_expr = func.similarity(IssueGroup.title, search_term)
            base = base.where(similarity_expr > 0.15)

    count_query = select(func.count()).select_from(base.subquery())
    total = await db.scalar(count_query) or 0

    # Sorting
    if sort_by == "users":
        users_len = func.jsonb_array_length(
            func.coalesce(IssueGroup.affected_users, text("'[]'::jsonb"))
        )
        query = base.order_by(desc(users_len), desc(IssueGroup.last_seen))
    else:
        query = base.order_by(desc(IssueGroup.last_seen))

    query = query.limit(limit).offset(offset)
    result = await db.execute(query)
    groups = result.scalars().all()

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
        select(IssueGroup.severity, IssueGroup.status, IssueGroup.source)
        .where(IssueGroup.project_id == pid)
    )

    by_severity: dict[str, int] = {}
    by_status: dict[str, int] = {}
    by_source: dict[str, int] = {}
    for sev, st, src in rows:
        by_severity[sev] = by_severity.get(sev, 0) + 1
        by_status[st] = by_status.get(st, 0) + 1
        if src:
            by_source[src] = by_source.get(src, 0) + 1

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


_EXPECTED_BEHAVIOR_MAP = {
    "broken_flow": "The user action should complete successfully without errors or failures.",
    "ux_confusion": "The interface should clearly communicate what actions are available and how to proceed.",
    "performance_block": "The page or action should complete within acceptable time limits without blocking the user.",
    "silent_failure": "The action should produce the correct outcome and the system state should reflect the user's intent.",
    "abandoned_journey": "The user should be able to complete the full flow without dropping off mid-process.",
    "repeated_friction": "The user should be able to complete their task smoothly without repeated attempts or workarounds.",
}


@router.get("/{group_id}/bug-report", response_class=PlainTextResponse)
async def get_bug_report(
    project_id: str, group_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return a formatted markdown bug report (same as the 'Copy for AI' button in the UI)."""
    await _verify_project(project_id, user, db)
    gid = _parse_uuid(group_id, "group ID")
    pid = _parse_uuid(project_id, "project ID")

    result = await db.execute(
        select(IssueGroup).where(IssueGroup.id == gid, IssueGroup.project_id == pid)
    )
    group = result.scalar_one_or_none()
    if not group:
        raise HTTPException(status_code=404, detail="Issue group not found")

    # Fetch most recent occurrence for technical details
    occ_result = await db.execute(
        select(Issue)
        .where(Issue.group_id == gid, Issue.project_id == pid)
        .order_by(desc(Issue.created_at))
        .limit(1)
    )
    occurrence = occ_result.scalar_one_or_none()

    meta = (occurrence.session_metadata or {}) if occurrence else {}
    tech = (occurrence.technical_details or {}) if occurrence else {}

    parts: list[str] = []

    # Direct agent instruction
    parts.append("Fix the following bug:")

    # Bug identity block
    identity = [f"**Bug:** {group.title}"]
    if group.severity:
        identity.append(f"**Severity:** {group.severity}")
    if group.type:
        identity.append(f"**Type:** {group.type}")
    if meta.get("start_url"):
        identity.append(f"**Page URL:** {meta['start_url']}")
    if group.affected_element:
        identity.append(f"**Affected element:** {group.affected_element}")
    parts.append("\n".join(identity))

    # What is broken
    if group.description:
        parts.append(f"## What is broken\n{group.description}")

    # Expected behavior
    bug_type = (group.type or "").lower()
    expected = _EXPECTED_BEHAVIOR_MAP.get(bug_type, "The feature should work without the described issue.")
    parts.append(f"## Expected behavior\n{expected}")

    # Steps to reproduce
    if occurrence and occurrence.user_journey:
        steps = []
        for i, step in enumerate(occurrence.user_journey):
            if isinstance(step, str):
                label = step
            elif isinstance(step, dict):
                label = step.get("action") or step.get("page") or str(step)
            else:
                label = str(step)
            steps.append(f"{i + 1}. {label}")
        parts.append("## Steps to reproduce\n" + "\n".join(steps))

    # Console errors (ERROR level only)
    console_logs = tech.get("console_logs") or []
    errors = [e for e in console_logs if isinstance(e, dict) and (e.get("level") or "").lower() == "error"]
    if errors:
        lines = []
        for e in errors:
            line = f"[ERROR] {e.get('message', '')}"
            if e.get("trace"):
                line += f"\n    {e['trace']}"
            lines.append(line)
        parts.append(f"## Console errors\n```\n" + "\n".join(lines) + "\n```")

    # Failed network requests (4xx/5xx)
    net_requests = tech.get("network_requests") or []
    failed = [r for r in net_requests if isinstance(r, dict) and isinstance(r.get("status"), int) and r["status"] >= 400]
    if failed:
        lines = []
        for r in failed:
            duration = f" ({round(r['duration_ms'])}ms)" if r.get("duration_ms") is not None else ""
            lines.append(f"{r.get('method', 'GET')} {r['status']} {r.get('url', '')}{duration}")
        parts.append(f"## Failed network requests\n```\n" + "\n".join(lines) + "\n```")

    # Environment
    env_items = []
    if meta.get("$browser"):
        env_items.append(f"- Browser: {meta['$browser']}")
    if meta.get("$os"):
        env_items.append(f"- OS: {meta['$os']}")
    if occurrence and occurrence.created_at:
        env_items.append(f"- Time: {occurrence.created_at.isoformat()}")
    if env_items:
        parts.append("## Environment\n" + "\n".join(env_items))

    # Session replay
    replay_url = (occurrence.replay_url if occurrence else None) or group.sample_replay_url
    if replay_url:
        timestamp = tech.get("replay_timestamp")
        suffix = f" (bug at {timestamp})" if timestamp else ""
        parts.append(f"## Session replay\n{replay_url}{suffix}")

    # Verification footer
    parts.append("---\nTo verify: reproduce the steps above and confirm the bug no longer occurs.")

    return "\n\n".join(parts)


@router.get("/{group_id}/occurrences", response_model=List[OccurrenceResponse])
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
