"""Lightweight module for upserting IssueGroup rows.

Extracted from replay_processor to avoid pulling in the heavy LLM / analyzer
import chain when only the DB upsert logic is needed (e.g. from the
pending-issues approve endpoint).
"""

import re
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.issue import Issue
from app.models.issue_group import IssueGroup
from src.posthog_pipeline.client.types import SessionRecordingMetadata

_SEVERITY_RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}
_RANK_SEVERITY = {v: k for k, v in _SEVERITY_RANK.items()}
_ESCALATION_THRESHOLDS = [(50, "critical"), (15, "high"), (5, "medium")]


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


def _person_display(recording: SessionRecordingMetadata) -> Optional[str]:
    person = recording.person
    if person is None:
        return None
    if person.name:
        return person.name
    distinct_ids = person.distinct_ids
    if isinstance(distinct_ids, list) and distinct_ids:
        return str(distinct_ids[0])
    if isinstance(distinct_ids, str):
        return distinct_ids
    return None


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
            severity=issue_dict.get("severity", "medium"),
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
