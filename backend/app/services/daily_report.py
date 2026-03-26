"""Daily report computation for Slack-style project summaries.

Computes a concise delta report per project: a semaphore line (sessions,
friction rate, delta vs 7-day avg) plus up to 3 pattern change lines
(new / growing / resolved).
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Optional
import uuid

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.event_session_summary import EventSessionSummary
from app.models.session_pattern_report import SessionPatternReport

logger = logging.getLogger(__name__)

MAX_DELTA_LINES = 3
FRICTION_THRESHOLD_GREEN = 10.0
FRICTION_THRESHOLD_YELLOW = 20.0
SEMAPHORE_NOISE_PCT = 2.0


class Signal(str, Enum):
    GREEN = "green"
    YELLOW = "yellow"
    RED = "red"


class DeltaType(str, Enum):
    NEW = "new"
    GROWING = "growing"
    RESOLVED = "resolved"


class SemaphoreData(BaseModel):
    project_name: str
    date: str
    sessions_analyzed: int
    sessions_with_friction: int
    friction_rate_pct: float
    delta_vs_7d_avg_pct: Optional[float] = None
    signal: Signal


class PatternDelta(BaseModel):
    type: DeltaType
    pattern_name: str
    severity: str = "warning"
    affected_users: Optional[int] = None
    previous_users: Optional[int] = None


class DailyReportResult(BaseModel):
    should_send: bool
    semaphore: SemaphoreData
    deltas: list[PatternDelta] = Field(default_factory=list)
    formatted_message: str = ""
    slack_blocks: list[dict] = Field(default_factory=list)


def _normalize_name(name: str) -> str:
    return name.strip().lower()


def _distinct_users_from_pattern(pattern: dict) -> set[str]:
    users: set[str] = set()
    for ex in pattern.get("examples", []):
        did = ex.get("distinct_id")
        if did:
            users.add(did)
    return users


def _signal_for_rate(rate: float) -> Signal:
    if rate < FRICTION_THRESHOLD_GREEN:
        return Signal.GREEN
    if rate < FRICTION_THRESHOLD_YELLOW:
        return Signal.YELLOW
    return Signal.RED


def _signal_emoji(signal: Signal) -> str:
    return {"green": "\U0001f7e2", "yellow": "\U0001f7e1", "red": "\U0001f534"}[signal.value]


def _delta_emoji(dt: DeltaType) -> str:
    return {
        DeltaType.NEW: "\U0001f195",
        DeltaType.GROWING: "\U0001f4c8",
        DeltaType.RESOLVED: "\u2705",
    }[dt]


def _delta_priority(d: PatternDelta) -> tuple[int, int]:
    """Lower tuple = higher priority."""
    type_order = {DeltaType.NEW: 0, DeltaType.GROWING: 1, DeltaType.RESOLVED: 2}
    sev_order = {"critical": 0, "warning": 1, "info": 2}
    return (type_order.get(d.type, 9), sev_order.get(d.severity, 9))


# ---------------------------------------------------------------------------
# Semaphore helpers
# ---------------------------------------------------------------------------

async def _count_sessions_in_window(
    db: AsyncSession,
    project_id: uuid.UUID,
    start_iso: str,
    end_iso: str,
) -> int:
    ph_start = EventSessionSummary.session_metadata["start_time"].as_string()
    q = (
        select(func.count(func.distinct(EventSessionSummary.session_id)))
        .where(
            EventSessionSummary.project_id == project_id,
            ph_start >= start_iso,
            ph_start < end_iso,
        )
    )
    return (await db.execute(q)).scalar() or 0


async def _friction_session_ids_in_window(
    db: AsyncSession,
    project_id: uuid.UUID,
    start_iso: str,
    end_iso: str,
) -> set[str]:
    """Session IDs that appear in any pattern report AND fall in the time window."""
    all_report_rows = (
        await db.execute(
            select(SessionPatternReport.session_ids).where(
                SessionPatternReport.project_id == project_id,
            )
        )
    ).scalars().all()

    all_friction_ids: set[str] = set()
    for sids in all_report_rows:
        if isinstance(sids, list):
            all_friction_ids.update(sids)

    if not all_friction_ids:
        return set()

    ph_start = EventSessionSummary.session_metadata["start_time"].as_string()
    q = (
        select(EventSessionSummary.session_id)
        .where(
            EventSessionSummary.project_id == project_id,
            EventSessionSummary.session_id.in_(all_friction_ids),
            ph_start >= start_iso,
            ph_start < end_iso,
        )
    )
    return set((await db.execute(q)).scalars().all())


async def _compute_semaphore(
    db: AsyncSession,
    project_id: uuid.UUID,
    project_name: str,
    now: datetime,
) -> SemaphoreData:
    today_start = now - timedelta(days=1)
    today_start_iso = today_start.isoformat()
    now_iso = now.isoformat()

    sessions_analyzed = await _count_sessions_in_window(db, project_id, today_start_iso, now_iso)
    friction_ids = await _friction_session_ids_in_window(db, project_id, today_start_iso, now_iso)
    sessions_with_friction = len(friction_ids)

    friction_rate = (
        round(sessions_with_friction / sessions_analyzed * 100, 1)
        if sessions_analyzed > 0
        else 0.0
    )

    daily_rates: list[float] = []
    for day_offset in range(1, 8):
        day_end = now - timedelta(days=day_offset)
        day_start = day_end - timedelta(days=1)
        s = await _count_sessions_in_window(db, project_id, day_start.isoformat(), day_end.isoformat())
        if s == 0:
            daily_rates.append(0.0)
            continue
        f = await _friction_session_ids_in_window(db, project_id, day_start.isoformat(), day_end.isoformat())
        daily_rates.append(round(len(f) / s * 100, 1))

    avg_7d = round(sum(daily_rates) / len(daily_rates), 1) if daily_rates else 0.0
    delta = round(friction_rate - avg_7d, 1)

    return SemaphoreData(
        project_name=project_name,
        date=now.strftime("%b %d").replace(" 0", " "),
        sessions_analyzed=sessions_analyzed,
        sessions_with_friction=sessions_with_friction,
        friction_rate_pct=friction_rate,
        delta_vs_7d_avg_pct=delta,
        signal=_signal_for_rate(friction_rate),
    )


# ---------------------------------------------------------------------------
# Pattern delta helpers
# ---------------------------------------------------------------------------

def _extract_patterns_from_report(report_row: SessionPatternReport) -> list[dict]:
    blob = report_row.patterns
    if isinstance(blob, dict):
        return blob.get("patterns", [])
    return []


def _build_pattern_map(reports: list[SessionPatternReport]) -> dict[str, list[dict]]:
    """Map normalized pattern name -> list of pattern dicts across all reports."""
    result: dict[str, list[dict]] = {}
    for report in reports:
        for p in _extract_patterns_from_report(report):
            key = _normalize_name(p.get("name", ""))
            if key:
                result.setdefault(key, []).append(p)
    return result


async def _compute_deltas(
    db: AsyncSession,
    project_id: uuid.UUID,
    now: datetime,
) -> list[PatternDelta]:
    cutoff_24h = now - timedelta(hours=24)
    cutoff_48h = now - timedelta(hours=48)
    cutoff_7d = now - timedelta(days=7)

    recent_rows = (
        await db.execute(
            select(SessionPatternReport)
            .where(
                SessionPatternReport.project_id == project_id,
                SessionPatternReport.created_at >= cutoff_24h,
            )
            .order_by(SessionPatternReport.created_at.desc())
        )
    ).scalars().all()

    historical_rows = (
        await db.execute(
            select(SessionPatternReport)
            .where(
                SessionPatternReport.project_id == project_id,
                SessionPatternReport.created_at < cutoff_24h,
                SessionPatternReport.created_at >= cutoff_7d,
            )
            .order_by(SessionPatternReport.created_at.desc())
        )
    ).scalars().all()

    last_48h_rows = (
        await db.execute(
            select(SessionPatternReport)
            .where(
                SessionPatternReport.project_id == project_id,
                SessionPatternReport.created_at >= cutoff_48h,
            )
        )
    ).scalars().all()

    if not recent_rows:
        return []

    current_map = _build_pattern_map(recent_rows)
    historical_map = _build_pattern_map(historical_rows)
    last_48h_map = _build_pattern_map(last_48h_rows)

    deltas: list[PatternDelta] = []

    # New: in current but not in historical
    for name_key, instances in current_map.items():
        if name_key not in historical_map:
            best = instances[0]
            users = _distinct_users_from_pattern(best)
            deltas.append(PatternDelta(
                type=DeltaType.NEW,
                pattern_name=best.get("name", name_key),
                severity=best.get("severity", "warning"),
                affected_users=len(users) if users else best.get("affected_session_count", 0),
            ))

    # Growing: in both, current users >= 2x historical daily avg
    for name_key, current_instances in current_map.items():
        if name_key not in historical_map:
            continue

        current_users = set()
        for p in current_instances:
            current_users |= _distinct_users_from_pattern(p)
        current_count = len(current_users) if current_users else max(
            (p.get("affected_session_count", 0) for p in current_instances), default=0,
        )

        hist_daily_counts: list[int] = []
        for p in historical_map[name_key]:
            u = _distinct_users_from_pattern(p)
            hist_daily_counts.append(len(u) if u else p.get("affected_session_count", 0))

        avg_hist = sum(hist_daily_counts) / len(hist_daily_counts) if hist_daily_counts else 0
        if avg_hist > 0 and current_count >= 2 * avg_hist:
            best = current_instances[0]
            deltas.append(PatternDelta(
                type=DeltaType.GROWING,
                pattern_name=best.get("name", name_key),
                severity=best.get("severity", "warning"),
                affected_users=current_count,
                previous_users=round(avg_hist),
            ))

    # Resolved: in historical (>48h old) but not in last 48h
    older_rows = (
        await db.execute(
            select(SessionPatternReport)
            .where(
                SessionPatternReport.project_id == project_id,
                SessionPatternReport.created_at < cutoff_48h,
                SessionPatternReport.created_at >= cutoff_7d,
            )
        )
    ).scalars().all()

    older_map = _build_pattern_map(older_rows)
    for name_key, instances in older_map.items():
        if name_key not in last_48h_map:
            best = instances[0]
            deltas.append(PatternDelta(
                type=DeltaType.RESOLVED,
                pattern_name=best.get("name", name_key),
                severity=best.get("severity", "warning"),
            ))

    deltas.sort(key=_delta_priority)
    return deltas[:MAX_DELTA_LINES]


# ---------------------------------------------------------------------------
# Message formatting
# ---------------------------------------------------------------------------

def _format_message(semaphore: SemaphoreData, deltas: list[PatternDelta]) -> str:
    emoji = _signal_emoji(semaphore.signal)
    delta_str = ""
    if semaphore.delta_vs_7d_avg_pct is not None:
        sign = "\u2191" if semaphore.delta_vs_7d_avg_pct > 0 else "\u2193"
        delta_str = f" \u00b7 {sign}{abs(semaphore.delta_vs_7d_avg_pct)}% vs 7d avg"

    rate_str = f"{semaphore.friction_rate_pct}%"
    header = (
        f"{emoji} {semaphore.project_name} \u2014 {semaphore.date}\n"
        f"{semaphore.sessions_analyzed} sessions \u00b7 "
        f"{semaphore.sessions_with_friction} with friction ({rate_str})"
        f"{delta_str}"
    )

    lines = [header]
    for d in deltas:
        e = _delta_emoji(d.type)
        if d.type == DeltaType.NEW:
            users = f" ({d.affected_users} users)" if d.affected_users else ""
            lines.append(f"{e} New: \"{d.pattern_name}\"{users}")
        elif d.type == DeltaType.GROWING:
            prev = d.previous_users or "?"
            curr = d.affected_users or "?"
            lines.append(f"{e} Growing: \"{d.pattern_name}\" {prev}\u2192{curr} users")
        elif d.type == DeltaType.RESOLVED:
            lines.append(f"{e} Resolved: \"{d.pattern_name}\" (0 hits in 48h)")

    return "\n".join(lines)


def _build_slack_blocks(semaphore: SemaphoreData, deltas: list[PatternDelta]) -> list[dict]:
    emoji = _signal_emoji(semaphore.signal)
    delta_str = ""
    if semaphore.delta_vs_7d_avg_pct is not None:
        sign = "\u2191" if semaphore.delta_vs_7d_avg_pct > 0 else "\u2193"
        delta_str = f" \u00b7 {sign}{abs(semaphore.delta_vs_7d_avg_pct)}% vs 7d avg"

    rate_str = f"{semaphore.friction_rate_pct}%"
    header_text = (
        f"*{semaphore.sessions_analyzed}* sessions \u00b7 "
        f"*{semaphore.sessions_with_friction}* with friction ({rate_str})"
        f"{delta_str}"
    )

    blocks: list[dict] = [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": f"{emoji} {semaphore.project_name} \u2014 {semaphore.date}",
            },
        },
        {
            "type": "section",
            "text": {"type": "mrkdwn", "text": header_text},
        },
    ]

    if deltas:
        delta_lines: list[str] = []
        for d in deltas:
            e = _delta_emoji(d.type)
            if d.type == DeltaType.NEW:
                users = f" ({d.affected_users} users)" if d.affected_users else ""
                delta_lines.append(f"{e} New: *{d.pattern_name}*{users}")
            elif d.type == DeltaType.GROWING:
                prev = d.previous_users or "?"
                curr = d.affected_users or "?"
                delta_lines.append(f"{e} Growing: *{d.pattern_name}* {prev}\u2192{curr} users")
            elif d.type == DeltaType.RESOLVED:
                delta_lines.append(f"{e} Resolved: *{d.pattern_name}* (0 hits in 48h)")

        blocks.append({
            "type": "section",
            "text": {"type": "mrkdwn", "text": "\n".join(delta_lines)},
        })

    return blocks


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

async def compute_daily_report(
    db: AsyncSession,
    project_id: uuid.UUID,
    project_name: str,
) -> DailyReportResult:
    now = datetime.now(timezone.utc)

    semaphore = await _compute_semaphore(db, project_id, project_name, now)
    deltas = await _compute_deltas(db, project_id, now)

    formatted = _format_message(semaphore, deltas)
    blocks = _build_slack_blocks(semaphore, deltas)

    yesterday_start = (now - timedelta(days=2)).isoformat()
    yesterday_end = (now - timedelta(days=1)).isoformat()
    yesterday_sessions = await _count_sessions_in_window(db, project_id, yesterday_start, yesterday_end)
    if yesterday_sessions > 0:
        yesterday_friction = await _friction_session_ids_in_window(db, project_id, yesterday_start, yesterday_end)
        yesterday_rate = round(len(yesterday_friction) / yesterday_sessions * 100, 1)
    else:
        yesterday_rate = 0.0

    rate_stable = abs(semaphore.friction_rate_pct - yesterday_rate) < SEMAPHORE_NOISE_PCT
    should_send = not (len(deltas) == 0 and rate_stable)

    return DailyReportResult(
        should_send=should_send,
        semaphore=semaphore,
        deltas=deltas,
        formatted_message=formatted,
        slack_blocks=blocks,
    )
