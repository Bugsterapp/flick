import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.issue import Issue
from app.models.session_processing_log import SessionProcessingLog
from app.auth import AuthUser, get_current_user, get_project_for_user_or_admin, is_admin

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/projects/{project_id}/metrics", tags=["metrics"])


# ---------------------------------------------------------------------------
# Category labels
# ---------------------------------------------------------------------------

CATEGORY_LABELS = {
    "broken_flow": "Broken Flow",
    "ux_confusion": "UX Confusion",
    "performance_block": "Performance Block",
    "silent_failure": "Silent Failure",
    "abandoned_journey": "Abandoned Journey",
    "repeated_friction": "Repeated Friction",
}


# ---------------------------------------------------------------------------
# Response schemas
# ---------------------------------------------------------------------------

class CategoryMetric(BaseModel):
    category: str
    label: str
    count: int
    percentage: float


class DashboardMetrics(BaseModel):
    sessions_processed: int
    issues_per_session: float
    avg_processing_time_minutes: Optional[float]
    categories: list[CategoryMetric]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _verify_project(project_id: str, user: AuthUser, db: AsyncSession):
    return await get_project_for_user_or_admin(db, project_id, user)


def _time_filter(days: Optional[int]):
    if days is None:
        return None
    return datetime.now(timezone.utc) - timedelta(days=days)


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------

@router.get("/dashboard", response_model=DashboardMetrics)
async def get_dashboard_metrics(
    project_id: str,
    days: int = Query(30, ge=1, le=365),
    date: Optional[str] = Query(None, description="Single day filter (YYYY-MM-DD). Overrides days."),
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="Admin access required")
    await _verify_project(project_id, user, db)
    pid = uuid.UUID(project_id)

    # Build time filters — single day overrides days-range
    time_filters = []
    if date:
        try:
            day_start = datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except ValueError:
            raise HTTPException(status_code=400, detail="date must be YYYY-MM-DD")
        day_end = day_start + timedelta(days=1)
        time_filters = [
            lambda col: col >= day_start,
            lambda col: col < day_end,
        ]
    else:
        cutoff = _time_filter(days)
        if cutoff:
            time_filters = [lambda col: col >= cutoff]

    # -- Session stats --
    session_filters = [
        SessionProcessingLog.project_id == pid,
        SessionProcessingLog.status == "success",
    ]
    for tf in time_filters:
        session_filters.append(tf(SessionProcessingLog.created_at))

    row = (await db.execute(
        select(
            func.count().label("total"),
            func.coalesce(func.avg(SessionProcessingLog.issues_found), 0).label("avg_issues"),
            func.avg(SessionProcessingLog.processing_duration_ms).label("avg_ms"),
        ).where(*session_filters)
    )).one()

    sessions_processed = row.total or 0
    issues_per_session = round(float(row.avg_issues), 2)
    avg_minutes = round(float(row.avg_ms) / 60000.0, 1) if row.avg_ms is not None else None

    # -- Category breakdown --
    issue_filters = [Issue.project_id == pid]
    for tf in time_filters:
        issue_filters.append(tf(Issue.created_at))

    cat_rows = (await db.execute(
        select(Issue.type, func.count().label("cnt"))
        .where(*issue_filters)
        .group_by(Issue.type)
        .order_by(func.count().desc())
    )).all()

    total_issues = sum(r.cnt for r in cat_rows)
    categories = [
        CategoryMetric(
            category=r.type,
            label=CATEGORY_LABELS.get(r.type, r.type.replace("_", " ").title()),
            count=r.cnt,
            percentage=round(r.cnt / total_issues * 100, 1) if total_issues > 0 else 0.0,
        )
        for r in cat_rows
    ]

    return DashboardMetrics(
        sessions_processed=sessions_processed,
        issues_per_session=issues_per_session,
        avg_processing_time_minutes=avg_minutes,
        categories=categories,
    )
