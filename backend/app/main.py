import os
import socket
import time
from collections import defaultdict

import sentry_sdk
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.config import settings as app_settings
from app.logging_config import setup_logging, set_request_context, clear_request_context
from app.routers import projects, issues, issue_groups, analysis, integrations, metrics, internal, project_context, pending_issues, users, audit_logs, video, insights, session_rules, event_analysis

# ---------------------------------------------------------------------------
# Logging — must be configured before anything else logs
# ---------------------------------------------------------------------------
setup_logging(
    gcp_project_id=app_settings.GCP_PROJECT_ID,
    log_level=os.getenv("LOG_LEVEL", "INFO"),
)


def _is_localhost() -> bool:
    try:
        hostname = socket.gethostname()
        return hostname in ("localhost", "127.0.0.1") or hostname.endswith(".local")
    except Exception:
        return False


def _before_send(event: dict, hint: dict) -> dict | None:
    server_name = event.get("server_name", "")
    if "localhost" in server_name or "127.0.0.1" in server_name:
        return None
    return event


sentry_sdk.init(
    dsn=app_settings.SENTRY_DSN if app_settings.SENTRY_DSN and not _is_localhost() else "",
    environment=app_settings.SENTRY_ENVIRONMENT,
    send_default_pii=True,
    traces_sample_rate=0.2,
    before_send=_before_send,
)

app = FastAPI(title="flick API", version="0.1.0")


# ---------------------------------------------------------------------------
# Middleware: propagate Cloud Run trace context into every log line
# ---------------------------------------------------------------------------

class TraceContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        trace_header = request.headers.get("x-cloud-trace-context")
        trace_id = trace_header.split("/")[0] if trace_header else None
        set_request_context(trace_id=trace_id)
        try:
            return await call_next(request)
        finally:
            clear_request_context()


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Per-IP rate limiting (in-memory, per Cloud Run instance)."""

    def __init__(self, app, max_requests: int = 200, window_seconds: int = 60):
        super().__init__(app)
        self.max_requests = max_requests
        self.window = window_seconds
        self._hits: dict[str, list[float]] = defaultdict(list)
        self._last_cleanup = 0.0

    async def dispatch(self, request: Request, call_next):
        ip = (
            request.headers.get("x-forwarded-for", "").split(",")[-1].strip()
            or (request.client.host if request.client else "unknown")
        )
        now = time.monotonic()

        if now - self._last_cleanup > self.window * 2:
            cutoff = now - self.window
            stale = [k for k, v in self._hits.items() if not v or v[-1] < cutoff]
            for k in stale:
                del self._hits[k]
            self._last_cleanup = now

        window_start = now - self.window
        self._hits[ip] = [t for t in self._hits[ip] if t > window_start]

        if len(self._hits[ip]) >= self.max_requests:
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded"},
                headers={"Retry-After": str(self.window)},
            )

        self._hits[ip].append(now)
        return await call_next(request)


app.add_middleware(TraceContextMiddleware)
app.add_middleware(RateLimitMiddleware, max_requests=200, window_seconds=60)


def get_allowed_origins() -> list[str]:
    raw_origins = os.getenv("CORS_ALLOW_ORIGINS", "")
    if raw_origins.strip():
        return [origin.strip() for origin in raw_origins.split(",") if origin.strip()]

    return ["http://localhost:3000", "http://frontend:3000"]


allowed_origins = get_allowed_origins()

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_origin_regex=r"^https?://localhost:\d+$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(projects.router)
app.include_router(issues.router)
app.include_router(issue_groups.router)
app.include_router(analysis.router)
app.include_router(integrations.router)
app.include_router(metrics.router)
app.include_router(internal.router)
app.include_router(project_context.router)
app.include_router(pending_issues.router)
app.include_router(users.router)
app.include_router(audit_logs.router)
app.include_router(video.router)
app.include_router(insights.router)
app.include_router(session_rules.router)
app.include_router(event_analysis.router)


@app.get("/api/health/live")
async def health_live():
    """Lightweight liveness probe — no external dependencies."""
    from datetime import datetime, timezone

    return {"status": "ok", "timestamp": datetime.now(timezone.utc).isoformat()}


@app.get("/api/health")
async def health():
    from datetime import datetime, timezone
    from sqlalchemy import text
    from app.database import async_session

    db_status = "ok"
    try:
        async with async_session() as db:
            await db.execute(text("SELECT 1"))
    except Exception:
        db_status = "degraded"

    overall = "ok" if db_status == "ok" else "degraded"
    return {
        "status": overall,
        "database": db_status,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
