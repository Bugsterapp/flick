"""Internal endpoints called by Cloud Tasks and Cloud Scheduler.

Protected by OIDC token verification: only the task-invoker service account
can call these. In local dev (CLOUD_RUN_SERVICE_URL empty), verification is
skipped so endpoints can be hit directly for testing.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select

from app.config import settings
from app.database import async_session
from app.models.analysis_run import AnalysisRun
from app.models.project import Project
from app.models.project_credential import ProjectCredential
from app.models.session_processing_log import SessionProcessingLog
from app.services.analysis_progress import initialize_run_progress, mark_run_failed

logger = logging.getLogger(__name__)

STALE_RUN_THRESHOLD = timedelta(minutes=10)

_cached_google_request = None


def _get_google_request():
    global _cached_google_request
    if _cached_google_request is None:
        from google.auth.transport import requests as google_requests
        _cached_google_request = google_requests.Request()
    return _cached_google_request


async def verify_internal_caller(request: Request):
    """Verify OIDC token from Cloud Tasks / Cloud Scheduler.

    Skipped in local dev when CLOUD_RUN_SERVICE_URL is not set.
    """
    audience = (settings.CLOUD_RUN_WORKER_URL or settings.CLOUD_RUN_SERVICE_URL).rstrip("/")
    if not audience:
        return

    auth_header = request.headers.get("authorization", "")
    if not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing OIDC token")

    token = auth_header.split(" ", 1)[1]

    try:
        from google.oauth2 import id_token as google_id_token
        claims = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: google_id_token.verify_oauth2_token(
                token,
                _get_google_request(),
                audience=audience,
            ),
        )
    except Exception as exc:
        logger.warning("OIDC verification failed: %s", exc)
        raise HTTPException(status_code=401, detail="Invalid OIDC token")

    expected_sa = f"flick-task-invoker@{settings.GCP_PROJECT_ID}.iam.gserviceaccount.com"
    if claims.get("email") != expected_sa:
        logger.warning(
            "Unexpected caller: %s (expected %s)", claims.get("email"), expected_sa,
        )
        raise HTTPException(status_code=403, detail="Unauthorized service account")


router = APIRouter(
    prefix="/internal",
    tags=["internal"],
    dependencies=[Depends(verify_internal_caller)],
)


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------

class ProcessSessionRequest(BaseModel):
    project_id: str
    run_id: str
    session_id: str
    detection_mode: str = "unified"
    custom_event: Optional[str] = None
    investigation_context: Optional[str] = None
    forced_rule_id: Optional[str] = None


class DiscoverAndEnqueueRequest(BaseModel):
    project_id: str
    run_id: str
    session_count: int = 25
    force_reprocess: bool = False
    session_ids: Optional[list[str]] = None
    detection_mode: str = "unified"
    filters: Optional[dict] = None
    custom_event: Optional[str] = None
    investigation_context: Optional[str] = None
    forced_rule_id: Optional[str] = None


class ArchiveDeleteRequest(BaseModel):
    project_id: str
    deleted_by: str


class ReconstructVideoRequest(BaseModel):
    project_id: str
    session_id: str
    speed: Optional[int] = None


class ReconstructClipsRequest(BaseModel):
    project_id: str
    session_id: str
    timestamps_ms: list[int]
    speed: Optional[int] = None
    window_ms: int = 180_000


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("/process-session")
async def process_session(req: ProcessSessionRequest):
    """Process a single session. Called by Cloud Tasks."""
    from app.workers.replay_processor import process_single_session

    logger.info(
        "Task received: process session %s for run %s",
        req.session_id, req.run_id,
    )
    await process_single_session(
        project_id=req.project_id,
        run_id=req.run_id,
        session_id=req.session_id,
        custom_event=req.custom_event,
        investigation_context=req.investigation_context,
        forced_rule_id=req.forced_rule_id,
    )
    return {"status": "ok"}


@router.post("/discover-and-enqueue")
async def discover_and_enqueue(req: DiscoverAndEnqueueRequest):
    """Discover sessions for a run and enqueue individual processing tasks.
    Called by Cloud Tasks after an analysis is started."""
    from app.workers.replay_processor import discover_and_enqueue as _discover

    logger.info(
        "Task received: discover and enqueue for run %s (count=%d)",
        req.run_id, req.session_count,
    )
    await _discover(
        project_id=req.project_id,
        run_id=req.run_id,
        session_count=req.session_count,
        force_reprocess=req.force_reprocess,
        session_ids=req.session_ids,
        filters=req.filters,
        custom_event=req.custom_event,
        investigation_context=req.investigation_context,
        forced_rule_id=req.forced_rule_id,
    )
    return {"status": "ok"}


@router.post("/reconstruct-video")
async def reconstruct_video(req: ReconstructVideoRequest):
    """Reconstruct a session replay video. Called by Cloud Tasks."""
    from app.workers.video_processor import reconstruct_session_video

    logger.info(
        "Task received: reconstruct video for session %s (project %s)",
        req.session_id, req.project_id,
    )
    await reconstruct_session_video(
        project_id=req.project_id,
        session_id=req.session_id,
        speed=req.speed,
    )
    return {"status": "ok"}


@router.post("/reconstruct-clips")
async def reconstruct_clips(req: ReconstructClipsRequest):
    """Record clips around specific timestamps. Called by Cloud Tasks."""
    from app.workers.video_processor import reconstruct_session_clips

    logger.info(
        "Task received: reconstruct %d clips for session %s (project %s)",
        len(req.timestamps_ms), req.session_id, req.project_id,
    )
    await reconstruct_session_clips(
        project_id=req.project_id,
        session_id=req.session_id,
        timestamps_ms=req.timestamps_ms,
        speed=req.speed,
        window_ms=req.window_ms,
    )
    return {"status": "ok"}


@router.post("/archive-and-delete-project")
async def archive_and_delete_project_endpoint(req: ArchiveDeleteRequest):
    """Archive all project data to deleted_projects, then hard-delete. Called by Cloud Tasks."""
    from app.workers.project_deleter import archive_and_delete_project

    logger.info("Task received: archive and delete project %s", req.project_id)
    await archive_and_delete_project(req.project_id, req.deleted_by)
    return {"status": "ok"}


@router.post("/generate-daily-insights")
async def generate_daily_insights():
    """Generate daily insight reports and send Slack digests.

    Triggered by Cloud Scheduler once per day. For each project:
    1. Generate yesterday's daily insight report
    2. Regenerate the current weekly report
    3. Send a Slack digest if configured
    """
    from app.services.insights_generator import (
        generate_insight_report,
        get_daily_period,
        get_previous_period,
        get_weekly_period,
    )

    yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).date()
    today = datetime.now(timezone.utc).date()

    async with async_session() as db:
        result = await db.execute(
            select(Project).where(Project.deleted_at.is_(None))
        )
        projects = list(result.scalars().all())

    generated = 0
    digests_sent = 0

    for project in projects:
        try:
            async with async_session() as db:
                creds_result = await db.execute(
                    select(ProjectCredential).where(
                        ProjectCredential.project_id == project.id
                    )
                )
                if not creds_result.scalar_one_or_none():
                    continue

                # Generate daily report for yesterday
                daily_start, daily_end = get_daily_period(yesterday)
                prev_start, prev_end = get_previous_period("daily", daily_start, daily_end)
                daily_report = await generate_insight_report(
                    db=db,
                    project_id=project.id,
                    period_type="daily",
                    period_start=daily_start,
                    period_end=daily_end,
                    previous_period_start=prev_start,
                    previous_period_end=prev_end,
                )

                # Regenerate current weekly report
                weekly_start, weekly_end = get_weekly_period(today)
                wprev_start, wprev_end = get_previous_period("weekly", weekly_start, weekly_end)
                await generate_insight_report(
                    db=db,
                    project_id=project.id,
                    period_type="weekly",
                    period_start=weekly_start,
                    period_end=weekly_end,
                    previous_period_start=wprev_start,
                    previous_period_end=wprev_end,
                )

                if daily_report:
                    generated += 1
                    sent = await _send_insights_slack_digest(db, project.id, daily_report)
                    if sent:
                        digests_sent += 1

                await db.commit()

        except Exception as exc:
            logger.exception("Insight generation failed for project %s", project.id)

    logger.info(
        "Daily insights: generated %d reports, sent %d Slack digests for %d projects",
        generated, digests_sent, len(projects),
    )
    return {"status": "ok", "reports_generated": generated, "digests_sent": digests_sent}


async def _send_insights_slack_digest(
    db: AsyncSession,
    project_id: uuid.UUID,
    report: Any,
) -> bool:
    """Send a Slack digest for the given insight report."""
    from app.models.integration import Integration
    from app.models.integration_credential import IntegrationCredential
    from app.services.slack_client import SlackClient

    result = await db.execute(
        select(Integration)
        .where(Integration.project_id == project_id, Integration.type == "slack")
    )
    if not result.scalar_one_or_none():
        return False

    creds_result = await db.execute(
        select(IntegrationCredential)
        .where(IntegrationCredential.project_id == project_id, IntegrationCredential.type == "slack")
    )
    credentials = creds_result.scalar_one_or_none()
    if not credentials:
        return False

    config = credentials.config or {}
    bot_token = config.get("bot_token", "")
    channel_id = config.get("channel_id", "")
    if not bot_token or not channel_id:
        return False

    client = SlackClient(bot_token, channel_id)

    critical = [i for i in report.critical_issues if i.get("severity") == "critical"]
    high = [i for i in report.critical_issues if i.get("severity") == "high"]

    stats = report.session_stats or {}
    issue_summary = f"Sessions analyzed: {report.sessions_analyzed}"
    issue_count_line = f"Issues found: {report.issues_found}"
    if critical:
        issue_count_line += f" ({len(critical)} critical)"

    blocks: list[dict] = [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": f":bar_chart: Flick Daily Digest — {report.period_start.strftime('%b %d')}",
            },
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"{issue_summary} · {issue_count_line}\n\n{report.headline_narrative}",
            },
        },
    ]

    issue_lines = []
    for item in (critical + high)[:3]:
        emoji = ":red_circle:" if item.get("severity") == "critical" else ":large_orange_circle:"
        users = item.get("users_affected", 0)
        issue_lines.append(f"{emoji} *{item['title']}* — {users} users affected")

    for fp in report.top_friction_points[:2]:
        if not any(fp.get("page") in line for line in issue_lines):
            users = fp.get("users_affected", 0)
            issue_lines.append(f":warning: {fp.get('description', fp.get('page', 'Unknown'))} — {users} users")

    if issue_lines:
        blocks.append({
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": "\n".join(issue_lines),
            },
        })
    elif report.issues_found == 0:
        blocks.append({
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": ":white_check_mark: All clear — no critical issues detected yesterday.",
            },
        })

    dashboard_url = f"{settings.FRONTEND_URL}/dashboard/insights"
    blocks.append({
        "type": "actions",
        "elements": [
            {
                "type": "button",
                "text": {"type": "plain_text", "text": "View Full Insights"},
                "url": dashboard_url,
                "style": "primary",
            }
        ],
    })

    try:
        await client.send_blocks(blocks)
        return True
    except Exception as e:
        logger.warning("Failed to send Slack digest for project %s: %s", project_id, e)
        return False


@router.post("/discover-new-sessions")
async def discover_new_sessions():
    """Periodic discovery triggered by Cloud Scheduler.

    Iterates all projects and enqueues processing for newly completed sessions.
    """
    from app.services.cloud_tasks import enqueue_discover_and_process

    async with async_session() as db:
        result = await db.execute(
            select(Project).where(Project.deleted_at.is_(None))
        )
        projects = list(result.scalars().all())

    enqueued_runs = 0
    for project in projects:
        async with async_session() as db:
            creds_result = await db.execute(
                select(ProjectCredential).where(
                    ProjectCredential.project_id == project.id
                )
            )
            if not creds_result.scalar_one_or_none():
                continue

            already_running = await db.execute(
                select(AnalysisRun).where(
                    AnalysisRun.project_id == project.id,
                    AnalysisRun.status == "running",
                )
            )
            running = already_running.scalar_one_or_none()
            if running:
                age = datetime.now(timezone.utc) - running.started_at
                if age > STALE_RUN_THRESHOLD:
                    await mark_run_failed(
                        str(running.id),
                        error_message="Run exceeded stale timeout before scheduled discovery",
                    )
                else:
                    logger.debug("Skipping project %s: analysis already running", project.id)
                    continue

            run = AnalysisRun(
                project_id=project.id,
                sessions_total=settings.MAX_SESSIONS_PER_ANALYSIS,
            )
            db.add(run)
            await db.commit()
            await db.refresh(run)
            initialize_run_progress(str(run.id), settings.MAX_SESSIONS_PER_ANALYSIS)

        try:
            enqueue_discover_and_process(
                project_id=str(project.id),
                run_id=str(run.id),
                session_count=settings.MAX_SESSIONS_PER_ANALYSIS,
                force_reprocess=False,
            )
            enqueued_runs += 1
        except Exception as exc:
            logger.exception("Failed to enqueue scheduled analysis for project %s", project.id)
            await mark_run_failed(str(run.id), error_message=repr(exc))

    logger.info("Ongoing discovery: enqueued %d runs for %d projects", enqueued_runs, len(projects))
    return {"status": "ok", "runs_enqueued": enqueued_runs}
