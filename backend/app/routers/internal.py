"""Internal endpoints called by Cloud Tasks and Cloud Scheduler.

These are NOT exposed to end-users. They are authenticated via OIDC tokens
from the task-invoker service account (enforced at the Cloud Run IAM level
when the service is configured to require authentication for /internal/* paths).

In local dev (Cloud Tasks not configured), these endpoints are unused.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select

from app.config import settings
from app.database import async_session
from app.models.analysis_run import AnalysisRun
from app.models.project import Project
from app.models.project_credential import ProjectCredential
from app.models.session_processing_log import SessionProcessingLog

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/internal", tags=["internal"])


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------

class ProcessSessionRequest(BaseModel):
    project_id: str
    run_id: str
    session_id: str
    detection_mode: str = "heuristic_first"


class DiscoverAndEnqueueRequest(BaseModel):
    project_id: str
    run_id: str
    session_count: int = 25
    force_reprocess: bool = False
    session_ids: Optional[list[str]] = None
    detection_mode: str = "heuristic_first"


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
        detection_mode=req.detection_mode,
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
        detection_mode=req.detection_mode,
    )
    return {"status": "ok"}


@router.post("/discover-new-sessions")
async def discover_new_sessions():
    """Periodic discovery triggered by Cloud Scheduler.

    Iterates all projects and enqueues processing for newly completed sessions.
    """
    from app.services.cloud_tasks import enqueue_discover_and_process

    async with async_session() as db:
        result = await db.execute(select(Project))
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
            if already_running.scalar_one_or_none():
                logger.debug("Skipping project %s: analysis already running", project.id)
                continue

            run = AnalysisRun(
                project_id=project.id,
                sessions_total=settings.MAX_SESSIONS_PER_ANALYSIS,
            )
            db.add(run)
            await db.commit()
            await db.refresh(run)

        enqueue_discover_and_process(
            project_id=str(project.id),
            run_id=str(run.id),
            session_count=settings.MAX_SESSIONS_PER_ANALYSIS,
            force_reprocess=False,
            detection_mode="heuristic_first",
        )
        enqueued_runs += 1

    logger.info("Ongoing discovery: enqueued %d runs for %d projects", enqueued_runs, len(projects))
    return {"status": "ok", "runs_enqueued": enqueued_runs}
