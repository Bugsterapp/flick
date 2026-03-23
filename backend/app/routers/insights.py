"""Insights endpoints — pre-computed weekly/daily reports from session summaries."""
from __future__ import annotations

import logging
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import AuthUser, get_current_user, get_project_for_user_or_admin, is_admin
from app.database import get_db
from app.models.insight_report import InsightReport
from app.models.session_summary import SessionSummary

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/projects/{project_id}/insights", tags=["insights"])


class InsightReportResponse(BaseModel):
    id: str
    period_type: str
    period_start: str
    period_end: str
    headline_narrative: str
    top_friction_points: list
    drop_off_highlights: list
    critical_issues: list
    session_stats: dict
    sessions_analyzed: int
    issues_found: int
    created_at: str


class InsightSessionResponse(BaseModel):
    session_id: str
    summary_text: str
    replay_url: Optional[str]
    distinct_id: Optional[str]
    user_sentiment: Optional[str]
    session_outcome: Optional[str]
    drop_off_page: Optional[str]
    issues_found: int
    session_date: str


class InsightStatsResponse(BaseModel):
    total_summaries: int
    earliest_date: Optional[str]
    latest_date: Optional[str]


@router.get("/report", response_model=Optional[InsightReportResponse])
async def get_insight_report(
    project_id: str,
    period: str = Query("weekly", regex="^(daily|weekly)$"),
    date_str: Optional[str] = Query(None, alias="date"),
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="Admin access required")
    await get_project_for_user_or_admin(db, project_id, user)
    pid = uuid.UUID(project_id)

    if date_str:
        try:
            target = date.fromisoformat(date_str)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid date format, use YYYY-MM-DD")
    else:
        target = datetime.now(timezone.utc).date()

    from app.services.insights_generator import get_weekly_period, get_daily_period
    if period == "weekly":
        period_start, _ = get_weekly_period(target)
    else:
        period_start, _ = get_daily_period(target)

    result = await db.execute(
        select(InsightReport).where(
            InsightReport.project_id == pid,
            InsightReport.period_type == period,
            InsightReport.period_start == period_start,
        )
    )
    report = result.scalar_one_or_none()

    if not report:
        return None

    return InsightReportResponse(
        id=str(report.id),
        period_type=report.period_type,
        period_start=report.period_start.isoformat(),
        period_end=report.period_end.isoformat(),
        headline_narrative=report.headline_narrative,
        top_friction_points=report.top_friction_points,
        drop_off_highlights=report.drop_off_highlights,
        critical_issues=report.critical_issues,
        session_stats=report.session_stats,
        sessions_analyzed=report.sessions_analyzed,
        issues_found=report.issues_found,
        created_at=report.created_at.isoformat(),
    )


@router.get("/sessions", response_model=list[InsightSessionResponse])
async def get_insight_sessions(
    project_id: str,
    drop_off_page: Optional[str] = Query(None),
    sentiment: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    session_ids: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get session summaries behind an insight — the traceability endpoint."""
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="Admin access required")
    await get_project_for_user_or_admin(db, project_id, user)
    pid = uuid.UUID(project_id)

    query = (
        select(SessionSummary)
        .where(SessionSummary.project_id == pid)
        .order_by(SessionSummary.session_date.desc())
    )

    if session_ids:
        ids_list = [s.strip() for s in session_ids.split(",") if s.strip()]
        if ids_list:
            query = query.where(SessionSummary.session_id.in_(ids_list))

    if drop_off_page:
        escaped = drop_off_page.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        query = query.where(SessionSummary.drop_off_page.ilike(f"%{escaped}%", escape="\\"))

    if sentiment:
        query = query.where(SessionSummary.user_sentiment == sentiment)

    if date_from:
        try:
            query = query.where(SessionSummary.session_date >= date.fromisoformat(date_from))
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid date_from format, use YYYY-MM-DD")

    if date_to:
        try:
            query = query.where(SessionSummary.session_date <= date.fromisoformat(date_to))
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid date_to format, use YYYY-MM-DD")

    query = query.limit(limit)
    result = await db.execute(query)
    summaries = list(result.scalars().all())

    return [
        InsightSessionResponse(
            session_id=s.session_id,
            summary_text=s.summary_text,
            replay_url=s.replay_url,
            distinct_id=s.distinct_id,
            user_sentiment=s.user_sentiment,
            session_outcome=s.session_outcome,
            drop_off_page=s.drop_off_page,
            issues_found=s.issues_found,
            session_date=s.session_date.isoformat(),
        )
        for s in summaries
    ]


@router.post("/generate")
async def generate_insights(
    project_id: str,
    period: str = Query("weekly", regex="^(daily|weekly)$"),
    date_str: Optional[str] = Query(None, alias="date"),
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Admin trigger to force (re)generation of an insight report."""
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="Admin access required")
    await get_project_for_user_or_admin(db, project_id, user)
    pid = uuid.UUID(project_id)

    if date_str:
        try:
            target = date.fromisoformat(date_str)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid date format")
    else:
        target = datetime.now(timezone.utc).date()

    from app.services.insights_generator import (
        generate_insight_report,
        get_daily_period,
        get_previous_period,
        get_weekly_period,
    )

    if period == "weekly":
        period_start, period_end = get_weekly_period(target)
    else:
        period_start, period_end = get_daily_period(target)

    prev_start, prev_end = get_previous_period(period, period_start, period_end)

    report = await generate_insight_report(
        db=db,
        project_id=pid,
        period_type=period,
        period_start=period_start,
        period_end=period_end,
        previous_period_start=prev_start,
        previous_period_end=prev_end,
    )
    await db.commit()

    if not report:
        return {"status": "skipped", "reason": "Not enough sessions for insights"}

    return {
        "status": "ok",
        "report_id": str(report.id),
        "period": f"{period_start} to {period_end}",
    }


@router.get("/stats", response_model=InsightStatsResponse)
async def get_insight_stats(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="Admin access required")
    await get_project_for_user_or_admin(db, project_id, user)
    pid = uuid.UUID(project_id)

    result = await db.execute(
        select(
            func.count(SessionSummary.id),
            func.min(SessionSummary.session_date),
            func.max(SessionSummary.session_date),
        ).where(SessionSummary.project_id == pid)
    )
    row = result.one()
    return InsightStatsResponse(
        total_summaries=row[0] or 0,
        earliest_date=row[1].isoformat() if row[1] else None,
        latest_date=row[2].isoformat() if row[2] else None,
    )
