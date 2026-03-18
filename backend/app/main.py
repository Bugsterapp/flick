import os
import socket

import sentry_sdk
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import settings as app_settings
from app.logging_config import setup_logging, set_request_context, clear_request_context
from app.routers import auth, projects, issues, issue_groups, analysis, integrations, metrics, internal, project_context, pending_issues, users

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


app.add_middleware(TraceContextMiddleware)


def get_allowed_origins() -> list[str]:
    raw_origins = os.getenv("CORS_ALLOW_ORIGINS", "")
    if raw_origins.strip():
        return [origin.strip() for origin in raw_origins.split(",") if origin.strip()]

    return ["http://localhost:3000", "http://frontend:3000"]


allowed_origins = get_allowed_origins()

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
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


@app.get("/api/health")
async def health():
    return {"status": "ok"}
