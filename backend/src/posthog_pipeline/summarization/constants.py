"""Configuration constants for the event-based session summary pipeline."""

import os

# --- Models ---
SUMMARY_MODEL = "gemini-3-flash-preview"
PATTERN_MODEL = "gemini-3-pro-preview"
VIDEO_VALIDATION_MODEL = "gemini-3-flash-preview"
SUMMARY_TEMPERATURE = 0.1

# --- Session filtering ---
MAX_SESSIONS_TO_SUMMARIZE = 100
GROUP_SUMMARIES_MIN_SESSIONS = 5
SESSION_EVENTS_REPLAY_CUTOFF_MS = 5000
MIN_SESSION_DURATION_FOR_SUMMARY_MS = 10_001  # > 2x cutoff
MAX_EVENTS_PER_SESSION = 6000

# --- Anti-hallucination ---
HALLUCINATED_EVENTS_MIN_RATIO = 0.15

# --- Pattern extraction ---
PATTERNS_EXTRACTION_MAX_TOKENS = 150_000
PATTERNS_ASSIGNMENT_CHUNK_SIZE = 10

# --- Failure thresholds (graceful degradation) ---
FAILED_SESSION_SUMMARIES_MIN_RATIO = 0.50
FAILED_PATTERNS_EXTRACTION_MIN_RATIO = 0.75
FAILED_PATTERNS_ASSIGNMENT_MIN_RATIO = 0.75

# --- Video validation (opt-in, enable via env var) ---
EVENT_PIPELINE_VIDEO_VALIDATION_ENABLED = os.getenv(
    "EVENT_PIPELINE_VIDEO_VALIDATION_ENABLED", "true"
).lower() in ("true", "1", "yes")
SECONDS_BEFORE_EVENT_FOR_VALIDATION_VIDEO = 7
VALIDATION_VIDEO_DURATION_S = 12
VALIDATION_VIDEO_PLAYBACK_SPEED = 8

# --- Preprocessing ---
EXCEPTION_API_PATTERN = (
    r".*(api|http|fetch|request|post|put|delete|response|xhr|ajax|"
    r"graphql|socket|websocket|auth|token|login).*"
)
MAX_EXCEPTION_FINGERPRINT_DEPTH = 5
