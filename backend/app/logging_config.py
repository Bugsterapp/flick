"""Structured logging configuration for GCP Cloud Logging.

On GCP (when GCP_PROJECT_ID is set), logs are emitted as JSON that Cloud Logging
parses natively -- giving you severity filters, trace correlation, and structured
field queries in the Logs Explorer.

Locally, logs use a human-readable format.
"""
from __future__ import annotations

import json
import logging
import os
import sys
from datetime import datetime, timezone
from typing import Any

# Cloud Run injects this env var with the full trace context
_TRACE_HEADER = "X-Cloud-Trace-Context"

# Thread-local storage for per-request trace/extra fields
import contextvars

_request_trace: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "_request_trace", default=None
)
_request_labels: contextvars.ContextVar[dict[str, str]] = contextvars.ContextVar(
    "_request_labels", default={}
)


def set_request_context(*, trace_id: str | None = None, labels: dict[str, str] | None = None):
    if trace_id:
        _request_trace.set(trace_id)
    if labels:
        _request_labels.set(labels)


def clear_request_context():
    _request_trace.set(None)
    _request_labels.set({})


# ---------------------------------------------------------------------------
# GCP-compatible JSON formatter
# ---------------------------------------------------------------------------

_LEVEL_TO_SEVERITY = {
    logging.DEBUG: "DEBUG",
    logging.INFO: "INFO",
    logging.WARNING: "WARNING",
    logging.ERROR: "ERROR",
    logging.CRITICAL: "CRITICAL",
}


class GCPJsonFormatter(logging.Formatter):
    """Emit one JSON object per line in the format Cloud Logging expects.

    Reference: https://cloud.google.com/logging/docs/structured-logging
    """

    def __init__(self, project_id: str = ""):
        super().__init__()
        self.project_id = project_id

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "severity": _LEVEL_TO_SEVERITY.get(record.levelno, "DEFAULT"),
            "message": record.getMessage(),
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "logging.googleapis.com/sourceLocation": {
                "file": record.pathname,
                "line": str(record.lineno),
                "function": record.funcName,
            },
            "logger": record.name,
        }

        trace = _request_trace.get()
        if trace and self.project_id:
            payload["logging.googleapis.com/trace"] = (
                f"projects/{self.project_id}/traces/{trace}"
            )

        labels = _request_labels.get()
        if labels:
            payload["logging.googleapis.com/labels"] = labels

        if record.exc_info and record.exc_info[1]:
            payload["stack_trace"] = self.formatException(record.exc_info)

        return json.dumps(payload, default=str)


# ---------------------------------------------------------------------------
# Local dev formatter (human-readable)
# ---------------------------------------------------------------------------

class LocalFormatter(logging.Formatter):
    def __init__(self):
        super().__init__(
            fmt="%(asctime)s %(levelname)-8s [%(name)s] %(message)s",
            datefmt="%H:%M:%S",
        )


# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------

def setup_logging(*, gcp_project_id: str = "", log_level: str = "INFO") -> None:
    level = getattr(logging, log_level.upper(), logging.INFO)

    root = logging.getLogger()
    root.setLevel(level)

    # Remove any pre-existing handlers (uvicorn adds its own)
    for h in root.handlers[:]:
        root.removeHandler(h)

    handler = logging.StreamHandler(sys.stdout)
    handler.setLevel(level)

    if gcp_project_id:
        handler.setFormatter(GCPJsonFormatter(project_id=gcp_project_id))
    else:
        handler.setFormatter(LocalFormatter())

    root.addHandler(handler)

    # Quiet down noisy third-party loggers
    for name in ("httpx", "httpcore", "hpack", "asyncio", "sqlalchemy.engine"):
        logging.getLogger(name).setLevel(logging.WARNING)
