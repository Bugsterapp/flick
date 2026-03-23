"""Lightweight module for upserting IssueGroup rows.

Extracted from replay_processor to avoid pulling in the heavy LLM / analyzer
import chain when only the DB upsert logic is needed (e.g. from the
pending-issues approve endpoint).
"""

import logging
import re
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

from app.models.issue import Issue
from app.models.issue_group import IssueGroup
from src.posthog_pipeline.client.types import SessionRecordingMetadata

_SEVERITY_RANK = {"info": 0, "warning": 1, "critical": 2}
_RANK_SEVERITY = {v: k for k, v in _SEVERITY_RANK.items()}
_ESCALATION_THRESHOLDS = [(50, "critical"), (10, "warning")]


def _auto_escalate(current_severity: str, session_count: int) -> str:
    current_rank = _SEVERITY_RANK.get(current_severity, 1)
    new_rank = current_rank
    for threshold, sev in _ESCALATION_THRESHOLDS:
        if session_count >= threshold:
            new_rank = max(new_rank, _SEVERITY_RANK[sev])
            break
    return _RANK_SEVERITY.get(new_rank, current_severity)


_SESSION_NUMERIC_RE = re.compile(
    r"\bfor\s+[\d,.]+\s*(?:seconds?|s|milliseconds?|ms|minutes?|min)\b",
    re.IGNORECASE,
)
_TRAILING_NUMERIC_RE = re.compile(
    r"\b[\d,.]+\s*(?:seconds?|s|milliseconds?|ms|minutes?|min|bytes?|KB|MB|GB)\b",
    re.IGNORECASE,
)


def _normalize_group_title(title: str) -> str:
    result = _SESSION_NUMERIC_RE.sub("", title)
    result = _TRAILING_NUMERIC_RE.sub("", result)
    result = re.sub(r"\s{2,}", " ", result).strip(" .,;:-")
    return result or title


_FUZZY_MATCH_THRESHOLD = 0.7

_STOP_WORDS = frozenset({
    "the", "a", "an", "in", "on", "at", "to", "for", "of",
    "and", "or", "is", "are", "was", "were", "with", "by", "from",
})


def _element_similarity(a: str, b: str) -> float:
    """Combined similarity: max of char-level SequenceMatcher and token Jaccard."""
    a_low, b_low = a.lower().strip(), b.lower().strip()
    seq = SequenceMatcher(None, a_low, b_low).ratio()
    ta = set(re.sub(r"[^a-z0-9]+", " ", a_low).split()) - _STOP_WORDS
    tb = set(re.sub(r"[^a-z0-9]+", " ", b_low).split()) - _STOP_WORDS
    jac = len(ta & tb) / len(ta | tb) if ta and tb else 0.0
    return max(seq, jac)


async def _find_fuzzy_group(
    db: AsyncSession,
    project_id,
    issue_type: str,
    affected_element: Optional[str],
) -> Optional["IssueGroup"]:
    """Find an existing IssueGroup whose affected_element is similar enough to merge."""
    if not affected_element:
        return None

    result = await db.execute(
        select(IssueGroup).where(
            IssueGroup.project_id == project_id,
            IssueGroup.type == issue_type,
            IssueGroup.affected_element.isnot(None),
            IssueGroup.pinned != True,
        ).order_by(IssueGroup.last_seen.desc()).limit(100)
    )
    candidates = result.scalars().all()

    best_group = None
    best_score = 0.0

    for group in candidates:
        existing = group.affected_element or ""
        if not existing:
            continue
        score = _element_similarity(affected_element, existing)
        if score > best_score:
            best_score = score
            best_group = group

    if best_score >= _FUZZY_MATCH_THRESHOLD and best_group:
        logger.info(
            "Fuzzy-matched new issue (element=%r) to existing group %s (element=%r, score=%.2f)",
            affected_element, best_group.id, best_group.affected_element, best_score,
        )
        return best_group

    return None


def _person_display(recording: SessionRecordingMetadata) -> Optional[str]:
    person = recording.person
    if person is None:
        return recording.distinct_id if recording.distinct_id else None
    if person.name:
        return person.name
    distinct_ids = person.distinct_ids
    if isinstance(distinct_ids, list) and distinct_ids:
        return str(distinct_ids[0])
    if isinstance(distinct_ids, str):
        return distinct_ids
    return recording.distinct_id if recording.distinct_id else None


async def upsert_issue_group(
    db: AsyncSession,
    issue: Issue,
    issue_dict: dict,
    recording: SessionRecordingMetadata,
) -> None:
    """Create or update an IssueGroup row for the given issue occurrence."""
    fingerprint = issue_dict.get("fingerprint")
    if not fingerprint:
        return

    project_id = issue.project_id
    now = datetime.now(timezone.utc)
    person_label = _person_display(recording)
    occurrence_count = (issue_dict.get("technical_details") or {}).get("occurrence_count", 1)

    result = await db.execute(
        select(IssueGroup).where(
            IssueGroup.project_id == project_id,
            IssueGroup.fingerprint == fingerprint,
        )
    )
    group = result.scalar_one_or_none()

    # Fuzzy fallback: if no exact fingerprint match, try to find a group
    # with a similar affected_element and the same issue type.
    if not group:
        group = await _find_fuzzy_group(
            db, project_id, issue_dict.get("type", "unknown"),
            issue_dict.get("affected_element"),
        )

    if group:
        group.last_seen = now
        group.occurrence_count = (group.occurrence_count or 0) + occurrence_count
        group.session_count = (group.session_count or 0) + 1
        group.sample_replay_url = issue_dict.get("replay_url") or group.sample_replay_url

        users: list = group.affected_users or []
        if person_label and person_label not in users:
            users = users + [person_label]
            group.affected_users = users

        samples: list = group.sample_session_ids or []
        sid = issue_dict.get("session_id")
        if sid and sid not in samples:
            samples = (samples + [sid])[-10:]
            group.sample_session_ids = samples

        group.severity = _auto_escalate(group.severity, group.session_count)
    else:
        group = IssueGroup(
            project_id=project_id,
            fingerprint=fingerprint,
            type=issue_dict.get("type", "unknown"),
            severity=issue_dict.get("severity", "warning"),
            title=_normalize_group_title(issue_dict.get("title", ""))[:500],
            description=issue_dict.get("description"),
            affected_element=issue_dict.get("affected_element"),
            first_seen=now,
            last_seen=now,
            occurrence_count=occurrence_count,
            session_count=1,
            affected_users=[person_label] if person_label else [],
            sample_session_ids=[issue_dict["session_id"]] if issue_dict.get("session_id") else [],
            sample_replay_url=issue_dict.get("replay_url"),
            status="open",
            source=issue_dict.get("source"),
        )
        db.add(group)
        await db.flush()

    issue.group_id = group.id
