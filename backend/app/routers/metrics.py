import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func, case
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.project import Project
from app.models.issue import Issue
from app.models.session_processing_log import SessionProcessingLog
from app.models.detector_metric import DetectorRunMetric
from app.auth import AuthUser, get_current_user, get_project_for_user_or_admin, is_admin

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/projects/{project_id}/metrics", tags=["metrics"])


# ---------------------------------------------------------------------------
# Response schemas
# ---------------------------------------------------------------------------

class DetectionSourceCount(BaseModel):
    source: str
    count: int


class SeverityDistribution(BaseModel):
    critical: int = 0
    high: int = 0
    medium: int = 0
    low: int = 0


class OverviewMetrics(BaseModel):
    total_sessions_analyzed: int
    avg_issues_per_session: float
    median_issues_per_session: float
    zero_finding_sessions: int
    zero_finding_pct: float
    detection_source_distribution: list[DetectionSourceCount]
    avg_processing_time_ms: Optional[float]
    severity_distribution: SeverityDistribution


class SignalCount(BaseModel):
    signal: str
    count: int


class DetectorMetrics(BaseModel):
    detector_name: str
    total_findings_raw: int
    total_findings_deduped: int
    dedup_ratio: float
    sessions_with_findings: int
    total_sessions: int
    hit_rate_pct: float
    avg_findings_per_session: float
    top_signals: list[SignalCount]
    severity_distribution: SeverityDistribution
    avg_execution_time_ms: float
    error_count: int
    error_rate_pct: float


class DetectorMetricsResponse(BaseModel):
    detectors: list[DetectorMetrics]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _verify_project(project_id: str, user: AuthUser, db: AsyncSession) -> Project:
    return await get_project_for_user_or_admin(db, project_id, user)


def _time_filter(days: Optional[int]):
    if days is None:
        return None
    return datetime.now(timezone.utc) - timedelta(days=days)


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/overview", response_model=OverviewMetrics)
async def get_overview_metrics(
    project_id: str,
    run_id: Optional[str] = Query(None),
    days: int = Query(30, ge=1, le=365),
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="Admin access required")
    await _verify_project(project_id, user, db)
    pid = uuid.UUID(project_id)
    cutoff = _time_filter(days)

    base = select(SessionProcessingLog).where(
        SessionProcessingLog.project_id == pid,
        SessionProcessingLog.status == "success",
    )
    if run_id:
        base = base.where(SessionProcessingLog.run_id == uuid.UUID(run_id))
    if cutoff:
        base = base.where(SessionProcessingLog.created_at >= cutoff)

    total = await db.scalar(
        select(func.count()).select_from(base.subquery())
    )
    total = total or 0

    avg_issues = await db.scalar(
        select(func.avg(SessionProcessingLog.issues_found)).where(
            SessionProcessingLog.project_id == pid,
            SessionProcessingLog.status == "success",
            *([SessionProcessingLog.run_id == uuid.UUID(run_id)] if run_id else []),
            *([SessionProcessingLog.created_at >= cutoff] if cutoff else []),
        )
    )

    median_result = await db.execute(
        select(
            func.percentile_cont(0.5).within_group(SessionProcessingLog.issues_found)
        ).where(
            SessionProcessingLog.project_id == pid,
            SessionProcessingLog.status == "success",
            *([SessionProcessingLog.run_id == uuid.UUID(run_id)] if run_id else []),
            *([SessionProcessingLog.created_at >= cutoff] if cutoff else []),
        )
    )
    median_issues = median_result.scalar() or 0.0

    zero_count = await db.scalar(
        select(func.count()).where(
            SessionProcessingLog.project_id == pid,
            SessionProcessingLog.status == "success",
            SessionProcessingLog.issues_found == 0,
            *([SessionProcessingLog.run_id == uuid.UUID(run_id)] if run_id else []),
            *([SessionProcessingLog.created_at >= cutoff] if cutoff else []),
        )
    )
    zero_count = zero_count or 0

    source_rows = await db.execute(
        select(
            SessionProcessingLog.detection_source,
            func.count(),
        ).where(
            SessionProcessingLog.project_id == pid,
            *([SessionProcessingLog.run_id == uuid.UUID(run_id)] if run_id else []),
            *([SessionProcessingLog.created_at >= cutoff] if cutoff else []),
        ).group_by(SessionProcessingLog.detection_source)
    )
    detection_dist = [
        DetectionSourceCount(source=row[0] or "unknown", count=row[1])
        for row in source_rows
    ]

    avg_time = await db.scalar(
        select(func.avg(SessionProcessingLog.processing_duration_ms)).where(
            SessionProcessingLog.project_id == pid,
            SessionProcessingLog.status == "success",
            *([SessionProcessingLog.run_id == uuid.UUID(run_id)] if run_id else []),
            *([SessionProcessingLog.created_at >= cutoff] if cutoff else []),
        )
    )

    issue_base = select(Issue).where(Issue.project_id == pid)
    if cutoff:
        issue_base = issue_base.where(Issue.created_at >= cutoff)

    sev_rows = await db.execute(
        select(Issue.severity, func.count()).where(
            Issue.project_id == pid,
            *([Issue.created_at >= cutoff] if cutoff else []),
        ).group_by(Issue.severity)
    )
    sev_map = {row[0]: row[1] for row in sev_rows}

    return OverviewMetrics(
        total_sessions_analyzed=total,
        avg_issues_per_session=round(float(avg_issues or 0), 2),
        median_issues_per_session=round(float(median_issues), 2),
        zero_finding_sessions=zero_count,
        zero_finding_pct=round(zero_count / total * 100, 1) if total else 0.0,
        detection_source_distribution=detection_dist,
        avg_processing_time_ms=round(float(avg_time), 1) if avg_time else None,
        severity_distribution=SeverityDistribution(
            critical=sev_map.get("critical", 0),
            high=sev_map.get("high", 0),
            medium=sev_map.get("medium", 0),
            low=sev_map.get("low", 0),
        ),
    )


@router.get("/detectors", response_model=DetectorMetricsResponse)
async def get_detector_metrics(
    project_id: str,
    run_id: Optional[str] = Query(None),
    days: int = Query(30, ge=1, le=365),
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="Admin access required")
    await _verify_project(project_id, user, db)
    pid = uuid.UUID(project_id)
    cutoff = _time_filter(days)

    filters = [DetectorRunMetric.project_id == pid]
    if run_id:
        filters.append(DetectorRunMetric.run_id == uuid.UUID(run_id))
    if cutoff:
        filters.append(DetectorRunMetric.created_at >= cutoff)

    rows = await db.execute(
        select(
            DetectorRunMetric.detector_name,
            func.sum(DetectorRunMetric.findings_raw_count).label("raw"),
            func.sum(DetectorRunMetric.findings_deduped_count).label("deduped"),
            func.count().label("total_runs"),
            func.sum(
                case((DetectorRunMetric.findings_raw_count > 0, 1), else_=0)
            ).label("runs_with_findings"),
            func.avg(DetectorRunMetric.findings_deduped_count).label("avg_findings"),
            func.avg(DetectorRunMetric.execution_time_ms).label("avg_time"),
            func.sum(
                case((DetectorRunMetric.error.is_not(None), 1), else_=0)
            ).label("error_count"),
        ).where(*filters).group_by(DetectorRunMetric.detector_name)
    )
    agg = list(rows)

    all_detector_names = [r[0] for r in agg]

    signal_rows = await db.execute(
        select(
            DetectorRunMetric.detector_name,
            DetectorRunMetric.signals,
        ).where(*filters).where(DetectorRunMetric.detector_name.in_(all_detector_names))
    )
    signals_by_detector: dict[str, dict[str, int]] = {}
    sev_by_detector: dict[str, dict[str, int]] = {}

    severity_rows = await db.execute(
        select(
            DetectorRunMetric.detector_name,
            DetectorRunMetric.severity_counts,
        ).where(*filters).where(DetectorRunMetric.detector_name.in_(all_detector_names))
    )

    for row in signal_rows:
        name, signals = row[0], row[1]
        if name not in signals_by_detector:
            signals_by_detector[name] = {}
        if signals:
            for sig, cnt in signals.items():
                signals_by_detector[name][sig] = signals_by_detector[name].get(sig, 0) + cnt

    for row in severity_rows:
        name, sevs = row[0], row[1]
        if name not in sev_by_detector:
            sev_by_detector[name] = {}
        if sevs:
            for sev, cnt in sevs.items():
                sev_by_detector[name][sev] = sev_by_detector[name].get(sev, 0) + cnt

    detectors = []
    for r in agg:
        name = r[0]
        raw = r[1] or 0
        deduped = r[2] or 0
        total_runs = r[3] or 0
        runs_with = r[4] or 0
        avg_findings = r[5] or 0
        avg_time = r[6] or 0
        error_count = r[7] or 0

        sig_dict = signals_by_detector.get(name, {})
        top_signals = sorted(sig_dict.items(), key=lambda x: x[1], reverse=True)[:10]

        sev_dict = sev_by_detector.get(name, {})

        detectors.append(DetectorMetrics(
            detector_name=name,
            total_findings_raw=raw,
            total_findings_deduped=deduped,
            dedup_ratio=round(raw / deduped, 2) if deduped > 0 else (0.0 if raw == 0 else float(raw)),
            sessions_with_findings=runs_with,
            total_sessions=total_runs,
            hit_rate_pct=round(runs_with / total_runs * 100, 1) if total_runs else 0.0,
            avg_findings_per_session=round(float(avg_findings), 2),
            top_signals=[SignalCount(signal=s, count=c) for s, c in top_signals],
            severity_distribution=SeverityDistribution(
                critical=sev_dict.get("critical", 0),
                high=sev_dict.get("high", 0),
                medium=sev_dict.get("medium", 0),
                low=sev_dict.get("low", 0),
            ),
            avg_execution_time_ms=round(float(avg_time), 1),
            error_count=error_count,
            error_rate_pct=round(error_count / total_runs * 100, 1) if total_runs else 0.0,
        ))

    detectors.sort(key=lambda d: d.total_findings_deduped, reverse=True)

    return DetectorMetricsResponse(detectors=detectors)
