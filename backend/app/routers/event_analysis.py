"""API endpoints for the event-based session summary pipeline.

Completely separate from the video-centric analysis endpoints in analysis.py.
"""

import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import case, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import AuthUser, get_current_user, get_project_for_user_or_admin, is_admin
from app.config import settings
from app.database import get_db
from app.models.analysis_run import AnalysisRun
from app.models.event_session_summary import EventSessionSummary
from app.models.posthog_cache import PostHogCache
from app.models.session_pattern_report import SessionPatternReport
from app.models.integration_credential import IntegrationCredential
from app.services.analysis_progress import get_run_progress, initialize_run_progress, mark_run_failed
from app.services.daily_report import DailyReportResult, compute_daily_report
from app.services.slack_client import SlackClient

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/projects/{project_id}/event-analysis",
    tags=["event-analysis"],
)


# ---------------------------------------------------------------------------
# Request / Response schemas
# ---------------------------------------------------------------------------

class PersonPropertyFilterItem(BaseModel):
    key: str
    value: str


class EventAnalysisFilters(BaseModel):
    person_distinct_id: Optional[str] = None
    visited_url: Optional[str] = None
    min_duration_seconds: Optional[int] = None
    has_console_errors: Optional[bool] = None
    person_property_filters: Optional[list[PersonPropertyFilterItem]] = None


class StartEventAnalysisRequest(BaseModel):
    session_count: int = Field(default=25, ge=1)
    force_reprocess: bool = False
    session_ids: Optional[list[str]] = None
    filters: Optional[EventAnalysisFilters] = None
    execution_mode: Literal["event_summary", "embeddings"] = "event_summary"
    reextract_only: bool = False


class EventAnalysisRunResponse(BaseModel):
    id: str
    status: str
    sessions_total: int
    sessions_processed: int
    issues_found: int
    started_at: str
    completed_at: Optional[str] = None
    current_phase: Optional[str] = None
    phase_message: Optional[str] = None


class SessionSummaryResponse(BaseModel):
    id: str
    session_id: str
    summary: dict
    model_used: Optional[str] = None
    video_validated: bool = False
    event_count: int = 0
    replay_url: Optional[str] = None
    replay_embed_token: Optional[str] = None
    session_metadata: Optional[dict] = None
    created_at: str


class PatternReportListItem(BaseModel):
    id: str
    title: str
    sessions_analyzed: int
    sessions_succeeded: int
    model_used: Optional[str] = None
    execution_mode: str
    session_rule_id: Optional[str] = None
    created_at: str


class PatternReportResponse(BaseModel):
    id: str
    title: str
    session_ids: list[str]
    patterns: dict
    sessions_analyzed: int
    sessions_succeeded: int
    model_used: Optional[str] = None
    execution_mode: str
    session_rule_id: Optional[str] = None
    created_at: str


class DashboardStatsResponse(BaseModel):
    sessions_analyzed: int
    sessions_with_friction: int
    friction_rate_pct: float
    delta_vs_previous_pct: Optional[float] = None
    total_distinct_users: int = 0
    users_with_friction: int = 0
    posthog_total_sessions: Optional[int] = None
    posthog_count_fetched_at: Optional[str] = None


class BatchReviewResponse(BaseModel):
    id: str
    status: str
    sessions_analyzed: int
    sessions_with_issues: int
    sessions_without_issues: int
    groups_created: int
    started_at: str
    completed_at: Optional[str] = None


# ---------------------------------------------------------------------------
# Period helpers
# ---------------------------------------------------------------------------

_PERIOD_MAP = {
    "24h": (timedelta(days=1), "-1d"),
    "7d": (timedelta(days=7), "-7d"),
    "30d": (timedelta(days=30), "-30d"),
}

_PERIOD_LABELS = {
    "24h": "vs previous 24h",
    "7d": "vs last week",
    "30d": "vs last month",
}

_POSTHOG_CACHE_TTL = timedelta(hours=6)


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/stats", response_model=DashboardStatsResponse)
async def get_dashboard_stats(
    project_id: str,
    period: str = Query("7d", regex="^(24h|7d|30d|all)$"),
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Dashboard summary: sessions analyzed, friction rate, delta, PostHog total."""
    project = await get_project_for_user_or_admin(db, project_id, user)
    pid = uuid.UUID(project_id)
    now = datetime.now(timezone.utc)

    # Resolve time boundaries
    if period == "all":
        cutoff = None
        prev_cutoff = None
        prev_end = None
    else:
        td, _ = _PERIOD_MAP[period]
        cutoff = now - td
        prev_end = cutoff
        prev_cutoff = cutoff - td

    # Expression for the real PostHog session start time (ISO 8601 text, sorts lexicographically)
    ph_start = EventSessionSummary.session_metadata["start_time"].as_string()
    cutoff_iso = cutoff.isoformat() if cutoff else None

    # --- Sessions analyzed (current period) ---
    q_analyzed = select(func.count(func.distinct(EventSessionSummary.session_id))).where(
        EventSessionSummary.project_id == pid,
    )
    if cutoff_iso:
        q_analyzed = q_analyzed.where(ph_start >= cutoff_iso)
    sessions_analyzed = (await db.execute(q_analyzed)).scalar() or 0

    # --- Total distinct users analyzed ---
    q_users = select(func.count(func.distinct(
        EventSessionSummary.session_metadata["distinct_id"].as_string()
    ))).where(
        EventSessionSummary.project_id == pid,
        EventSessionSummary.session_metadata["distinct_id"].as_string().isnot(None),
    )
    if cutoff_iso:
        q_users = q_users.where(ph_start >= cutoff_iso)
    total_distinct_users = (await db.execute(q_users)).scalar() or 0

    # --- Sessions with friction (filter by PostHog session time) ---
    q_all_reports = select(SessionPatternReport.session_ids).where(
        SessionPatternReport.project_id == pid,
    )
    all_report_rows = (await db.execute(q_all_reports)).scalars().all()
    all_friction_ids: set[str] = set()
    for sids in all_report_rows:
        if isinstance(sids, list):
            all_friction_ids.update(sids)

    # Filter friction sessions by PostHog start_time
    if cutoff_iso and all_friction_ids:
        q_friction = select(EventSessionSummary.session_id).where(
            EventSessionSummary.project_id == pid,
            EventSessionSummary.session_id.in_(all_friction_ids),
            ph_start >= cutoff_iso,
        )
        friction_session_ids = set((await db.execute(q_friction)).scalars().all())
    else:
        friction_session_ids = all_friction_ids

    sessions_with_friction = len(friction_session_ids)

    # Count distinct users with friction
    if friction_session_ids:
        q_friction_users = select(func.count(func.distinct(
            EventSessionSummary.session_metadata["distinct_id"].as_string()
        ))).where(
            EventSessionSummary.project_id == pid,
            EventSessionSummary.session_id.in_(friction_session_ids),
        )
        users_with_friction = (await db.execute(q_friction_users)).scalar() or 0
    else:
        users_with_friction = 0

    friction_rate = (
        round(sessions_with_friction / sessions_analyzed * 100, 1)
        if sessions_analyzed > 0 else 0.0
    )

    # --- Delta vs previous period ---
    delta: Optional[float] = None
    if prev_cutoff is not None and prev_end is not None:
        prev_cutoff_iso = prev_cutoff.isoformat()
        prev_end_iso = prev_end.isoformat()
        q_prev_analyzed = select(func.count(func.distinct(EventSessionSummary.session_id))).where(
            EventSessionSummary.project_id == pid,
            ph_start >= prev_cutoff_iso,
            ph_start < prev_end_iso,
        )
        prev_analyzed = (await db.execute(q_prev_analyzed)).scalar() or 0

        # Filter same all_friction_ids by previous period PostHog time
        if all_friction_ids:
            q_prev_friction = select(EventSessionSummary.session_id).where(
                EventSessionSummary.project_id == pid,
                EventSessionSummary.session_id.in_(all_friction_ids),
                ph_start >= prev_cutoff_iso,
                ph_start < prev_end_iso,
            )
            prev_friction_ids = set((await db.execute(q_prev_friction)).scalars().all())
        else:
            prev_friction_ids = set()

        prev_rate = (
            round(len(prev_friction_ids) / prev_analyzed * 100, 1)
            if prev_analyzed > 0 else 0.0
        )
        delta = round(friction_rate - prev_rate, 1)

    # --- PostHog total sessions (cached) ---
    posthog_total: Optional[int] = None
    posthog_fetched_at: Optional[str] = None

    if period != "all":
        _, ph_date_from = _PERIOD_MAP[period]
        cache_key = f"session_count_{period}"

        cache_result = await db.execute(
            select(PostHogCache).where(
                PostHogCache.project_id == pid,
                PostHogCache.cache_key == cache_key,
            )
        )
        cache_row = cache_result.scalar_one_or_none()

        if cache_row and (now - cache_row.fetched_at) < _POSTHOG_CACHE_TTL:
            posthog_total = cache_row.value_json.get("count")
            posthog_fetched_at = cache_row.fetched_at.isoformat()
        else:
            # Refresh from PostHog
            try:
                posthog_client = await _get_posthog_client(project, pid, db)
                count = await posthog_client.get_session_count(date_from=ph_date_from)
                posthog_total = count
                fetched_now = datetime.now(timezone.utc)
                posthog_fetched_at = fetched_now.isoformat()

                if cache_row:
                    cache_row.value_json = {"count": count}
                    cache_row.fetched_at = fetched_now
                else:
                    db.add(PostHogCache(
                        project_id=pid,
                        cache_key=cache_key,
                        value_json={"count": count},
                        fetched_at=fetched_now,
                    ))
                await db.commit()
            except Exception as e:
                logger.warning("Failed to fetch PostHog session count: %s", e)
                if cache_row:
                    posthog_total = cache_row.value_json.get("count")
                    posthog_fetched_at = cache_row.fetched_at.isoformat()

    return DashboardStatsResponse(
        sessions_analyzed=sessions_analyzed,
        sessions_with_friction=sessions_with_friction,
        friction_rate_pct=friction_rate,
        delta_vs_previous_pct=delta,
        total_distinct_users=total_distinct_users,
        users_with_friction=users_with_friction,
        posthog_total_sessions=posthog_total,
        posthog_count_fetched_at=posthog_fetched_at,
    )


@router.get("/daily-report", response_model=DailyReportResult)
async def get_daily_report(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Compute a concise daily delta report for Slack delivery."""
    project = await get_project_for_user_or_admin(db, project_id, user)
    return await compute_daily_report(
        db=db,
        project_id=uuid.UUID(project_id),
        project_name=project.name,
    )


@router.post("/daily-report/send")
async def send_daily_report_to_slack(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Compute the daily report and send it to Slack (if configured)."""
    project = await get_project_for_user_or_admin(db, project_id, user)
    pid = uuid.UUID(project_id)

    report = await compute_daily_report(db=db, project_id=pid, project_name=project.name)

    if not report.should_send:
        return {"sent": False, "reason": "No significant changes to report"}

    creds_result = await db.execute(
        select(IntegrationCredential)
        .where(IntegrationCredential.project_id == pid)
        .where(IntegrationCredential.type == "slack")
    )
    credentials = creds_result.scalar_one_or_none()
    if not credentials:
        raise HTTPException(status_code=404, detail="Slack integration not configured")

    config = credentials.config or {}
    bot_token = config.get("bot_token", "")
    channel_id = config.get("channel_id", "")
    if not bot_token or not channel_id:
        raise HTTPException(status_code=400, detail="Slack bot token or channel not set")

    client = SlackClient(bot_token, channel_id)
    await client.send_daily_report(report.slack_blocks, fallback_text=report.formatted_message)
    return {"sent": True, "message": report.formatted_message}


@router.get("/batch-reviews", response_model=list[BatchReviewResponse])
async def list_batch_reviews(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Admin-only: list completed pipeline runs with batch review stats."""
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="Admin access required")
    await get_project_for_user_or_admin(db, project_id, user)

    result = await db.execute(
        select(AnalysisRun)
        .where(AnalysisRun.project_id == uuid.UUID(project_id))
        .order_by(desc(AnalysisRun.started_at))
        .limit(50)
    )
    return [
        BatchReviewResponse(
            id=str(run.id),
            status=run.status,
            sessions_analyzed=run.sessions_processed,
            sessions_with_issues=run.sessions_with_issues,
            sessions_without_issues=run.sessions_without_issues,
            groups_created=run.groups_created,
            started_at=run.started_at.isoformat(),
            completed_at=run.completed_at.isoformat() if run.completed_at else None,
        )
        for run in result.scalars().all()
    ]


@router.post("/start", response_model=EventAnalysisRunResponse)
async def start_event_analysis(
    project_id: str,
    req: StartEventAnalysisRequest,
    background_tasks: BackgroundTasks,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Trigger a new event-based session analysis run."""
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="Admin access required")
    project = await get_project_for_user_or_admin(db, project_id, user)

    requested_count = (
        len(req.session_ids) if req.session_ids
        else min(req.session_count, settings.MAX_SESSIONS_PER_ANALYSIS)
    )

    run = AnalysisRun(
        project_id=project.id,
        sessions_total=requested_count,
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)
    initialize_run_progress(str(run.id), requested_count)

    base_filters = dict(project.analysis_filters) if project.analysis_filters else {}
    request_filters = req.filters.model_dump(exclude_none=True) if req.filters else {}
    merged = {**base_filters, **request_filters}
    filters_dict = merged or None

    from app.workers.event_summary_pipeline import run_event_summary_pipeline

    background_tasks.add_task(
        run_event_summary_pipeline,
        project_id=str(project.id),
        run_id=str(run.id),
        session_count=requested_count,
        force_reprocess=req.force_reprocess,
        session_ids=req.session_ids,
        filters=filters_dict,
        execution_mode=req.execution_mode,
        reextract_only=req.reextract_only,
    )

    return _run_response(run)


@router.get("/runs", response_model=list[EventAnalysisRunResponse])
async def list_event_analysis_runs(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await get_project_for_user_or_admin(db, project_id, user)
    result = await db.execute(
        select(AnalysisRun)
        .where(AnalysisRun.project_id == uuid.UUID(project_id))
        .order_by(desc(AnalysisRun.started_at))
        .limit(10)
    )
    return [_run_response(r) for r in result.scalars().all()]


@router.get("/runs/{run_id}", response_model=EventAnalysisRunResponse)
async def get_event_analysis_run(
    project_id: str,
    run_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await get_project_for_user_or_admin(db, project_id, user)
    result = await db.execute(
        select(AnalysisRun).where(
            AnalysisRun.id == uuid.UUID(run_id),
            AnalysisRun.project_id == uuid.UUID(project_id),
        )
    )
    run = result.scalar_one_or_none()
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    return _run_response(run)


@router.get("/summaries", response_model=list[SessionSummaryResponse])
async def list_session_summaries(
    project_id: str,
    limit: int = 50,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List event-based session summaries for a project."""
    await get_project_for_user_or_admin(db, project_id, user)
    result = await db.execute(
        select(EventSessionSummary)
        .where(EventSessionSummary.project_id == uuid.UUID(project_id))
        .order_by(desc(EventSessionSummary.created_at))
        .limit(min(limit, 100))
    )
    return [
        SessionSummaryResponse(
            id=str(s.id),
            session_id=s.session_id,
            summary=s.summary,
            model_used=s.model_used,
            video_validated=s.video_validated,
            event_count=s.event_count,
            replay_url=s.replay_url,
            replay_embed_token=s.replay_embed_token,
            session_metadata=s.session_metadata,
            created_at=s.created_at.isoformat(),
        )
        for s in result.scalars().all()
    ]


@router.get("/summaries/{session_id}", response_model=SessionSummaryResponse)
async def get_session_summary(
    project_id: str,
    session_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get a single session summary by session_id."""
    await get_project_for_user_or_admin(db, project_id, user)
    result = await db.execute(
        select(EventSessionSummary).where(
            EventSessionSummary.project_id == uuid.UUID(project_id),
            EventSessionSummary.session_id == session_id,
        )
    )
    s = result.scalar_one_or_none()
    if not s:
        raise HTTPException(status_code=404, detail="Session summary not found")
    return SessionSummaryResponse(
        id=str(s.id),
        session_id=s.session_id,
        summary=s.summary,
        model_used=s.model_used,
        video_validated=s.video_validated,
        event_count=s.event_count,
        replay_url=s.replay_url,
        replay_embed_token=s.replay_embed_token,
        session_metadata=s.session_metadata,
        created_at=s.created_at.isoformat(),
    )


@router.post("/summaries/{session_id}/enable-replay-embed", response_model=SessionSummaryResponse)
async def enable_replay_embed(
    project_id: str,
    session_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Enable PostHog sharing for a session and store the embed token."""
    project = await get_project_for_user_or_admin(db, project_id, user)

    result = await db.execute(
        select(EventSessionSummary).where(
            EventSessionSummary.project_id == uuid.UUID(project_id),
            EventSessionSummary.session_id == session_id,
        )
    )
    s = result.scalar_one_or_none()
    if not s:
        raise HTTPException(status_code=404, detail="Session summary not found")

    if s.replay_embed_token:
        return _summary_response(s)

    from app.models.project_credential import ProjectCredential
    from app.services.posthog_client import PostHogClient

    cred_result = await db.execute(
        select(ProjectCredential).where(
            ProjectCredential.project_id == uuid.UUID(project_id),
        )
    )
    credentials = cred_result.scalar_one_or_none()
    if not credentials:
        raise HTTPException(status_code=400, detail="Project credentials not configured")

    from app.routers.integrations import get_valid_posthog_token
    oauth_token = await get_valid_posthog_token(uuid.UUID(project_id), db)
    api_key = oauth_token or credentials.posthog_api_key

    posthog = PostHogClient(
        api_key=api_key,
        host=project.posthog_host,
        project_id=project.posthog_project_id,
    )

    import httpx
    import logging
    logger = logging.getLogger(__name__)

    try:
        embed_token = await posthog.enable_sharing(session_id)
    except httpx.HTTPStatusError as e:
        logger.warning("Failed to enable sharing for session %s: %s", session_id, e)
        raise HTTPException(status_code=502, detail="Could not enable PostHog sharing")
    except Exception as e:
        logger.warning("Failed to enable sharing for session %s: %s", session_id, e)
        raise HTTPException(status_code=502, detail="Could not enable PostHog sharing")

    if not embed_token:
        raise HTTPException(status_code=502, detail="PostHog returned empty sharing token")

    s.replay_embed_token = embed_token
    s.replay_url = posthog.get_embed_url(embed_token)
    await db.commit()
    await db.refresh(s)

    return _summary_response(s)


@router.post("/summaries/{session_id}/fetch-context", response_model=SessionSummaryResponse)
async def fetch_session_context(
    project_id: str,
    session_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Fetch console/network from PostHog recording blobs on demand.

    Useful for sessions stored before blob-based extraction was added,
    or when HogQL had no $console_log / $network_request events.
    """
    project = await get_project_for_user_or_admin(db, project_id, user)

    result = await db.execute(
        select(EventSessionSummary).where(
            EventSessionSummary.project_id == uuid.UUID(project_id),
            EventSessionSummary.session_id == session_id,
        )
    )
    s = result.scalar_one_or_none()
    if not s:
        raise HTTPException(status_code=404, detail="Session summary not found")

    from app.models.project_credential import ProjectCredential
    from app.routers.integrations import get_valid_posthog_token
    from src.posthog_pipeline.client.posthog_client import PipelinePostHogClient
    from src.posthog_pipeline.ingestion.blob_ingester import ingest_session_blobs
    from src.posthog_pipeline.extraction.console import extract_console
    from src.posthog_pipeline.extraction.network import extract_network

    cred_result = await db.execute(
        select(ProjectCredential).where(
            ProjectCredential.project_id == uuid.UUID(project_id),
        )
    )
    credentials = cred_result.scalar_one_or_none()
    if not credentials:
        raise HTTPException(status_code=400, detail="Project credentials not configured")

    oauth_token = await get_valid_posthog_token(uuid.UUID(project_id), db)
    api_key = oauth_token or credentials.posthog_api_key

    client = PipelinePostHogClient(
        api_key=api_key,
        host=project.posthog_host,
        project_id=project.posthog_project_id,
    )

    _MAX_CONSOLE = 100
    _MAX_NETWORK = 100
    _STATIC_SUFFIXES = (
        ".js", ".css", ".png", ".jpg", ".jpeg", ".gif", ".svg",
        ".woff", ".woff2", ".ttf", ".ico", ".map",
    )

    try:
        blob_result = await ingest_session_blobs(client=client, session_id=session_id)
    except Exception as exc:
        logger.warning("fetch-context: blob fetch failed for %s — %s", session_id, exc)
        raise HTTPException(status_code=502, detail="Could not fetch recording blobs from PostHog")

    console_logs = extract_console(blob_result.events)[:_MAX_CONSOLE]
    raw_network = extract_network(blob_result.events)
    network_requests = [
        r for r in raw_network
        if not any(r.url.rstrip("/").lower().endswith(suf) for suf in _STATIC_SUFFIXES)
    ][:_MAX_NETWORK]

    s.session_metadata = {
        **(s.session_metadata or {}),
        "console_logs": [e.model_dump() for e in console_logs],
        "network_requests": [r.model_dump() for r in network_requests],
    }

    await db.commit()
    await db.refresh(s)

    logger.info(
        "fetch-context: session %s — stored %d console, %d network from blobs",
        session_id, len(console_logs), len(network_requests),
    )
    return _summary_response(s)


@router.get("/patterns", response_model=list[PatternReportListItem])
async def list_pattern_reports(
    project_id: str,
    execution_mode: Optional[str] = None,
    period: Optional[str] = Query(None, regex="^(24h|7d|30d|all)$"),
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List cross-session pattern reports for a project (lightweight, no patterns JSONB)."""
    await get_project_for_user_or_admin(db, project_id, user)

    query = select(
        SessionPatternReport.id,
        SessionPatternReport.title,
        SessionPatternReport.sessions_analyzed,
        SessionPatternReport.sessions_succeeded,
        SessionPatternReport.model_used,
        SessionPatternReport.execution_mode,
        SessionPatternReport.session_rule_id,
        SessionPatternReport.created_at,
    ).where(SessionPatternReport.project_id == uuid.UUID(project_id))

    if execution_mode:
        query = query.where(SessionPatternReport.execution_mode == execution_mode)

    if period and period != "all" and period in _PERIOD_MAP:
        td, _ = _PERIOD_MAP[period]
        cutoff = datetime.now(timezone.utc) - td
        query = query.where(SessionPatternReport.created_at >= cutoff)

    priority = case(
        (SessionPatternReport.execution_mode == "research_agent", 0),
        else_=1,
    )
    result = await db.execute(
        query.order_by(priority, desc(SessionPatternReport.created_at)).limit(20)
    )
    return [
        PatternReportListItem(
            id=str(r.id),
            title=r.title,
            sessions_analyzed=r.sessions_analyzed,
            sessions_succeeded=r.sessions_succeeded,
            model_used=r.model_used,
            execution_mode=r.execution_mode,
            session_rule_id=str(r.session_rule_id) if r.session_rule_id else None,
            created_at=r.created_at.isoformat(),
        )
        for r in result.all()
    ]


@router.get("/patterns/{report_id}", response_model=PatternReportResponse)
async def get_pattern_report(
    project_id: str,
    report_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await get_project_for_user_or_admin(db, project_id, user)
    result = await db.execute(
        select(SessionPatternReport).where(
            SessionPatternReport.id == uuid.UUID(report_id),
            SessionPatternReport.project_id == uuid.UUID(project_id),
        )
    )
    report = result.scalar_one_or_none()
    if not report:
        raise HTTPException(status_code=404, detail="Pattern report not found")
    return PatternReportResponse(
        id=str(report.id),
        title=report.title,
        session_ids=report.session_ids,
        patterns=report.patterns,
        sessions_analyzed=report.sessions_analyzed,
        sessions_succeeded=report.sessions_succeeded,
        model_used=report.model_used,
        execution_mode=report.execution_mode,
        session_rule_id=str(report.session_rule_id) if report.session_rule_id else None,
        created_at=report.created_at.isoformat(),
    )


@router.get("/filtered-patterns/{report_id}", response_model=PatternReportResponse)
async def get_filtered_pattern_report(
    project_id: str,
    report_id: str,
    posthog_event: Optional[str] = Query(None),
    visited_url: Optional[str] = Query(None),
    person_distinct_id: Optional[str] = Query(None),
    has_console_errors: Optional[bool] = Query(None),
    min_duration_seconds: Optional[int] = Query(None),
    person_property_filters: Optional[str] = Query(None),
    period: str = Query("7d", regex="^(24h|7d|30d|all)$"),
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get a pattern report filtered by PostHog session properties.

    Queries PostHog for matching session IDs, then filters the pattern
    report examples to only include sessions in that set.
    """
    project = await get_project_for_user_or_admin(db, project_id, user)
    pid = uuid.UUID(project_id)

    result = await db.execute(
        select(SessionPatternReport).where(
            SessionPatternReport.id == uuid.UUID(report_id),
            SessionPatternReport.project_id == pid,
        )
    )
    report = result.scalar_one_or_none()
    if not report:
        raise HTTPException(status_code=404, detail="Pattern report not found")

    import json

    parsed_pp_filters: list[dict] | None = None
    if person_property_filters:
        try:
            parsed_pp_filters = json.loads(person_property_filters)
            if not isinstance(parsed_pp_filters, list):
                parsed_pp_filters = None
        except (json.JSONDecodeError, TypeError):
            parsed_pp_filters = None

    has_posthog_filters = any([
        posthog_event, visited_url, person_distinct_id,
        has_console_errors, min_duration_seconds, parsed_pp_filters,
    ])

    if not has_posthog_filters:
        return PatternReportResponse(
            id=str(report.id),
            title=report.title,
            session_ids=report.session_ids,
            patterns=report.patterns,
            sessions_analyzed=report.sessions_analyzed,
            sessions_succeeded=report.sessions_succeeded,
            model_used=report.model_used,
            execution_mode=report.execution_mode,
            session_rule_id=str(report.session_rule_id) if report.session_rule_id else None,
            created_at=report.created_at.isoformat(),
        )

    # Resolve PostHog date_from
    ph_date_from = "-7d"
    if period != "all" and period in _PERIOD_MAP:
        _, ph_date_from = _PERIOD_MAP[period]

    import hashlib
    filter_key_data = json.dumps({
        "event": posthog_event, "url": visited_url, "person": person_distinct_id,
        "errors": has_console_errors, "duration": min_duration_seconds,
        "person_props": parsed_pp_filters, "period": period,
    }, sort_keys=True)
    cache_key = f"filter_{hashlib.md5(filter_key_data.encode()).hexdigest()}"

    now = datetime.now(timezone.utc)
    cache_ttl = timedelta(minutes=10)

    cache_result = await db.execute(
        select(PostHogCache).where(
            PostHogCache.project_id == pid,
            PostHogCache.cache_key == cache_key,
        )
    )
    cache_row = cache_result.scalar_one_or_none()

    matching_session_ids: Optional[set[str]] = None
    if cache_row and (now - cache_row.fetched_at) < cache_ttl:
        matching_session_ids = set(cache_row.value_json.get("session_ids", []))
    else:
        try:
            posthog_client = await _get_posthog_client(project, pid, db)
            ids = await posthog_client.get_filtered_session_ids(
                date_from=ph_date_from if period != "all" else "-365d",
                event_name=posthog_event,
                visited_url=visited_url,
                person_distinct_id=person_distinct_id,
                has_console_errors=has_console_errors,
                min_duration_seconds=min_duration_seconds,
                person_property_filters=parsed_pp_filters,
            )
            matching_session_ids = set(ids)

            cache_value = {"session_ids": ids[:1000]}
            if cache_row:
                cache_row.value_json = cache_value
                cache_row.fetched_at = now
            else:
                db.add(PostHogCache(
                    project_id=pid,
                    cache_key=cache_key,
                    value_json=cache_value,
                    fetched_at=now,
                ))
            await db.commit()
        except Exception as e:
            logger.warning("Failed to query PostHog for filtered sessions: %s", e)
            if cache_row:
                matching_session_ids = set(cache_row.value_json.get("session_ids", []))
            else:
                raise HTTPException(
                    status_code=502,
                    detail="Could not query PostHog for session filters",
                )

    # Filter patterns in-memory
    blob = dict(report.patterns)
    patterns_list: list[dict] = blob.get("patterns", [])
    filtered_patterns: list[dict] = []

    for pattern in patterns_list:
        examples = pattern.get("examples", [])
        filtered_examples = [
            ex for ex in examples
            if ex.get("session_id") in matching_session_ids
        ]
        if filtered_examples:
            filtered_pattern = {**pattern}
            filtered_pattern["examples"] = filtered_examples
            filtered_pattern["total_example_count"] = len(filtered_examples)
            filtered_pattern["affected_session_count"] = len(
                {ex.get("session_id") for ex in filtered_examples}
            )
            filtered_patterns.append(filtered_pattern)

    filtered_session_ids = list(
        {ex.get("session_id") for p in filtered_patterns for ex in p.get("examples", [])}
    )
    filtered_blob = {**blob, "patterns": filtered_patterns}

    return PatternReportResponse(
        id=str(report.id),
        title=report.title,
        session_ids=filtered_session_ids,
        patterns=filtered_blob,
        sessions_analyzed=len(filtered_session_ids),
        sessions_succeeded=len(filtered_session_ids),
        model_used=report.model_used,
        execution_mode=report.execution_mode,
        session_rule_id=str(report.session_rule_id) if report.session_rule_id else None,
        created_at=report.created_at.isoformat(),
    )


class DeleteExampleRequest(BaseModel):
    pattern_id: str
    session_id: str


@router.delete("/patterns/{report_id}/examples", status_code=204)
async def delete_pattern_example(
    project_id: str,
    report_id: str,
    req: DeleteExampleRequest,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Remove a single example from a pattern inside a SessionPatternReport."""
    await get_project_for_user_or_admin(db, project_id, user)
    result = await db.execute(
        select(SessionPatternReport).where(
            SessionPatternReport.id == uuid.UUID(report_id),
            SessionPatternReport.project_id == uuid.UUID(project_id),
        )
    )
    report = result.scalar_one_or_none()
    if not report:
        raise HTTPException(status_code=404, detail="Pattern report not found")

    blob = dict(report.patterns)
    patterns_list: list[dict] = blob.get("patterns", [])

    target = next((p for p in patterns_list if p.get("pattern_id") == req.pattern_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="Pattern not found in report")

    original_len = len(target.get("examples", []))
    target["examples"] = [
        ex for ex in target.get("examples", [])
        if ex.get("session_id") != req.session_id
    ]

    if len(target["examples"]) == original_len:
        raise HTTPException(status_code=404, detail="Example not found in pattern")

    if not target["examples"]:
        patterns_list = [p for p in patterns_list if p.get("pattern_id") != req.pattern_id]
    else:
        target["total_example_count"] = len(target["examples"])
        target["affected_session_count"] = len(
            {ex.get("session_id") for ex in target["examples"]}
        )

    all_session_ids = {
        ex.get("session_id")
        for p in patterns_list
        for ex in p.get("examples", [])
    }
    blob["patterns"] = patterns_list
    blob["sessions_analyzed"] = len(all_session_ids)
    blob["sessions_succeeded"] = len(all_session_ids)

    report.patterns = blob
    report.session_ids = list(all_session_ids)
    report.sessions_analyzed = len(all_session_ids)
    report.sessions_succeeded = len(all_session_ids)
    await db.commit()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _get_posthog_client(project, project_uuid: uuid.UUID, db: AsyncSession):
    """Build a PostHogClient from project credentials."""
    from app.models.project_credential import ProjectCredential
    from app.services.posthog_client import PostHogClient
    from app.routers.integrations import get_valid_posthog_token

    cred_result = await db.execute(
        select(ProjectCredential).where(ProjectCredential.project_id == project_uuid)
    )
    credentials = cred_result.scalar_one_or_none()
    if not credentials:
        raise HTTPException(status_code=400, detail="Project credentials not configured")

    oauth_token = await get_valid_posthog_token(project_uuid, db)
    api_key = oauth_token or credentials.posthog_api_key

    return PostHogClient(
        api_key=api_key,
        host=project.posthog_host,
        project_id=project.posthog_project_id,
    )


def _summary_response(s: EventSessionSummary) -> SessionSummaryResponse:
    return SessionSummaryResponse(
        id=str(s.id),
        session_id=s.session_id,
        summary=s.summary,
        model_used=s.model_used,
        video_validated=s.video_validated,
        event_count=s.event_count,
        replay_url=s.replay_url,
        replay_embed_token=s.replay_embed_token,
        session_metadata=s.session_metadata,
        created_at=s.created_at.isoformat(),
    )


def _run_response(run: AnalysisRun) -> EventAnalysisRunResponse:
    progress = get_run_progress(str(run.id)) or {}
    return EventAnalysisRunResponse(
        id=str(run.id),
        status=run.status,
        sessions_total=run.sessions_total,
        sessions_processed=run.sessions_processed,
        issues_found=run.issues_found,
        started_at=run.started_at.isoformat(),
        completed_at=run.completed_at.isoformat() if run.completed_at else None,
        current_phase=progress.get("current_phase"),
        phase_message=progress.get("phase_message"),
    )
