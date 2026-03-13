from __future__ import annotations

from datetime import datetime, timezone
from threading import Lock
from typing import Any, Optional

_LOCK = Lock()
_RUN_PROGRESS: dict[str, dict[str, Any]] = {}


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
    with _LOCK:
        progress = _RUN_PROGRESS.get(run_id)
        return dict(progress) if progress else None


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
        prev = _RUN_PROGRESS.get(run_id, {})
        _RUN_PROGRESS[run_id] = {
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
