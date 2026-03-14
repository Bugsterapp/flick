from __future__ import annotations

import time
from datetime import datetime, timezone
from threading import Lock
from typing import Any, Optional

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
    with _LOCK:
        progress = _RUN_PROGRESS.get(run_id)
        if not progress:
            return None
        return {k: v for k, v in progress.items() if not k.startswith("_")}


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
