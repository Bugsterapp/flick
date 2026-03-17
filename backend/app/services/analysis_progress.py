from __future__ import annotations

import logging
import time
import uuid
from datetime import datetime, timezone
from threading import Lock
from typing import Any, Optional

from sqlalchemy import func, select

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# In-memory cache (used during local dev and as a fast read path)
# ---------------------------------------------------------------------------
_LOCK = Lock()
_RUN_PROGRESS: dict[str, dict[str, Any]] = {}

_TERMINAL_PHASES = frozenset(("completed", "failed"))
_EVICTION_SECONDS = 300


def initialize_run_progress(run_id: str, requested_sessions: int) -> None:
    _set_progress(
        run_id=run_id,
        phase="queued",
        message="Run queued",
        current_session_index=0,
        current_session_total=requested_sessions,
    )


def update_run_progress(
    run_id: str,
    phase: str,
    message: str,
    *,
    current_session_id: Optional[str] = None,
    current_session_index: Optional[int] = None,
    current_session_total: Optional[int] = None,
) -> None:
    _set_progress(
        run_id=run_id,
        phase=phase,
        message=message,
        current_session_id=current_session_id,
        current_session_index=current_session_index,
        current_session_total=current_session_total,
    )


def complete_run_progress(run_id: str, *, issues_found: int) -> None:
    _set_progress(
        run_id=run_id,
        phase="completed",
        message=f"Completed. Found {issues_found} issues.",
    )


def fail_run_progress(run_id: str, *, error_message: str) -> None:
    _set_progress(
        run_id=run_id,
        phase="failed",
        message=f"Failed: {error_message}",
    )


def get_run_progress(run_id: str) -> Optional[dict[str, Any]]:
    """Return cached progress if available (fast path for local dev)."""
    with _LOCK:
        progress = _RUN_PROGRESS.get(run_id)
        if not progress:
            return None
        return {k: v for k, v in progress.items() if not k.startswith("_")}


async def get_run_progress_from_db(run_id: str) -> Optional[dict[str, Any]]:
    """Compute progress from DB for Cloud Run (distributed) environments."""
    from app.database import async_session
    from app.models.analysis_run import AnalysisRun
    from app.models.session_processing_log import SessionProcessingLog

    cached = get_run_progress(run_id)
    if cached:
        return cached

    async with async_session() as db:
        result = await db.execute(
            select(AnalysisRun).where(AnalysisRun.id == uuid.UUID(run_id))
        )
        run = result.scalar_one_or_none()
        if not run:
            return None

        processed_count = await db.scalar(
            select(func.count())
            .select_from(SessionProcessingLog)
            .where(SessionProcessingLog.run_id == run.id)
        ) or 0

        if run.status == "completed":
            phase = "completed"
            message = f"Completed. Found {run.issues_found} issues."
        elif run.status == "failed":
            phase = "failed"
            message = "Analysis failed"
        elif processed_count > 0:
            phase = "processing"
            message = f"Processed {processed_count}/{run.sessions_total} sessions"
        else:
            phase = "queued"
            message = "Run queued"

        return {
            "current_phase": phase,
            "phase_message": message,
            "current_session_id": None,
            "current_session_index": processed_count,
            "current_session_total": run.sessions_total,
            "phase_updated_at": (
                run.completed_at.isoformat() if run.completed_at
                else run.started_at.isoformat()
            ),
        }


async def try_complete_run(run_id: str) -> bool:
    """Check if all sessions for a run are processed and mark it complete.

    Returns True if the run was just completed by this call.
    """
    from app.database import async_session
    from app.models.analysis_run import AnalysisRun
    from app.models.session_processing_log import SessionProcessingLog
    from app.models.issue import Issue

    async with async_session() as db:
        result = await db.execute(
            select(AnalysisRun).where(AnalysisRun.id == uuid.UUID(run_id))
        )
        run = result.scalar_one_or_none()
        if not run or run.status != "running":
            return False

        processed_count = await db.scalar(
            select(func.count())
            .select_from(SessionProcessingLog)
            .where(SessionProcessingLog.run_id == run.id)
        ) or 0

        if processed_count < run.sessions_total:
            run.sessions_processed = processed_count
            issues_count = await db.scalar(
                select(func.count())
                .select_from(Issue)
                .where(
                    Issue.project_id == run.project_id,
                    Issue.created_at >= run.started_at,
                )
            ) or 0
            run.issues_found = issues_count
            await db.commit()
            return False

        issues_count = await db.scalar(
            select(func.count())
            .select_from(Issue)
            .where(
                Issue.project_id == run.project_id,
                Issue.created_at >= run.started_at,
            )
        ) or 0

        run.status = "completed"
        run.completed_at = datetime.now(timezone.utc)
        run.sessions_processed = processed_count
        run.issues_found = issues_count
        await db.commit()

        complete_run_progress(run_id, issues_found=issues_count)
        logger.info("Run %s completed: %d sessions, %d issues", run_id, processed_count, issues_count)
        return True


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _evict_stale() -> None:
    """Remove terminal entries older than the eviction window. Caller must hold _LOCK."""
    cutoff = time.monotonic() - _EVICTION_SECONDS
    stale = [
        rid for rid, data in _RUN_PROGRESS.items()
        if data.get("_terminal_at", float("inf")) < cutoff
    ]
    for rid in stale:
        del _RUN_PROGRESS[rid]


def _set_progress(
    *,
    run_id: str,
    phase: str,
    message: str,
    current_session_id: Optional[str] = None,
    current_session_index: Optional[int] = None,
    current_session_total: Optional[int] = None,
) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with _LOCK:
        _evict_stale()
        prev = _RUN_PROGRESS.get(run_id, {})
        entry: dict[str, Any] = {
            "current_phase": phase,
            "phase_message": message,
            "current_session_id": (
                current_session_id if current_session_id is not None else prev.get("current_session_id")
            ),
            "current_session_index": (
                current_session_index
                if current_session_index is not None
                else prev.get("current_session_index")
            ),
            "current_session_total": (
                current_session_total
                if current_session_total is not None
                else prev.get("current_session_total")
            ),
            "phase_updated_at": now,
        }
        if phase in _TERMINAL_PHASES:
            entry["_terminal_at"] = time.monotonic()
        _RUN_PROGRESS[run_id] = entry
