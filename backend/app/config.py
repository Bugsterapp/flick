import sys

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    DATABASE_URL: str = "postgresql+asyncpg://uxmonitor:uxmonitor_dev@localhost:5432/uxmonitor"
    SUPABASE_URL: str = ""
    SUPABASE_PUBLISHABLE_KEY: str = ""
    SUPABASE_AUTH_TIMEOUT_SECONDS: float = 5.0
    ANTHROPIC_API_KEY: str = ""
    GEMINI_API_KEY: str = ""
    LLM_PROVIDER: str = "gemini"
    LLM_TIMEOUT_SECONDS: float = 120.0
    BRAINTRUST_API_KEY: str = ""
    ENABLE_HEURISTIC_USER_JOURNEY: bool = True
    SAVE_DEBUG_FRAMES: bool = False
    MAX_SESSIONS_PER_ANALYSIS: int = 50
    LINEAR_OAUTH_CLIENT_ID: str = ""
    LINEAR_OAUTH_CLIENT_SECRET: str = ""
    LINEAR_OAUTH_REDIRECT_URI: str = "http://localhost:3000/auth/linear/callback"
    SLACK_CLIENT_ID: str = ""
    SLACK_CLIENT_SECRET: str = ""
    SLACK_OAUTH_REDIRECT_URI: str = "http://localhost:3000/auth/slack/callback"
    POSTHOG_OAUTH_CLIENT_ID: str = ""
    POSTHOG_OAUTH_CLIENT_SECRET: str = ""
    POSTHOG_OAUTH_REDIRECT_URI: str = "http://localhost:3000/auth/posthog/callback"
    POSTHOG_OAUTH_HOST: str = "https://us.posthog.com"
    FRONTEND_URL: str = "http://localhost:3000"
    SENTRY_DSN: str = ""
    SENTRY_ENVIRONMENT: str = "development"
    ADMIN_EMAILS: str = ""
    SLACK_AUTO_NOTIFY_ENABLED: bool = False
    MAX_CLUSTERS_PER_SESSION: int = 3

    # Detectors
    ENABLE_DETECTOR_CONTENT_OVERFLOW: bool = False
    ENABLE_DETECTOR_DATA_TRANSFORMATION: bool = False
    ENABLE_DETECTOR_REDIRECT_ISSUES: bool = True
    ENABLE_DETECTOR_PAYLOAD_BLOAT: bool = True
    ENABLE_DETECTOR_WATERFALL_DELAYS: bool = False
    ENABLE_DETECTOR_ASSET_ISSUES: bool = False
    ENABLE_DETECTOR_ERROR_DOM_MUTATIONS: bool = False
    ENABLE_DETECTOR_SKELETON_PERSISTENCE: bool = False
    ENABLE_DETECTOR_DOM_FLICKER: bool = False
    ENABLE_DETECTOR_SILENT_FAILURES: bool = True
    ENABLE_DETECTOR_INACTIVITY_GAPS: bool = True
    ENABLE_DETECTOR_FORM_STATE_CORRUPTION: bool = True
    ENABLE_DETECTOR_ERROR_PAGE_TEXT: bool = True
    ENABLE_DETECTOR_UNCAUGHT_EXCEPTIONS: bool = False
    ENABLE_DETECTOR_POSTHOG_EVENT_SIGNALS: bool = True

    # Video reconstruction
    VIDEO_OUTPUT_DIR: str = "session_videos"
    VIDEO_MAX_SESSION_DURATION_S: int = 600

    # GCP / Cloud Tasks (leave empty for local dev to use BackgroundTasks fallback)
    GCP_PROJECT_ID: str = ""
    CLOUD_TASKS_QUEUE: str = ""
    CLOUD_RUN_SERVICE_URL: str = ""
    CLOUD_TASKS_MAX_CONCURRENT: int = 5

    class Config:
        env_file = ".env"


settings = Settings()


def _validate_supabase_config() -> None:
    errors: list[str] = []
    if not settings.SUPABASE_URL:
        errors.append("SUPABASE_URL is required but not set")
    if not settings.SUPABASE_PUBLISHABLE_KEY:
        errors.append("SUPABASE_PUBLISHABLE_KEY is required but not set")
    elif not settings.SUPABASE_PUBLISHABLE_KEY.startswith("sb_publishable_"):
        errors.append(
            "SUPABASE_PUBLISHABLE_KEY must start with 'sb_publishable_' "
            "(legacy anon/service_role keys are no longer supported)"
        )
    if errors:
        print("Supabase configuration errors:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        sys.exit(1)


_validate_supabase_config()
