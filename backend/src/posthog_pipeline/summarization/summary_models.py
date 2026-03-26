"""Pydantic models for the event-based session summary pipeline."""

from __future__ import annotations

from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class ExceptionSeverity(str, Enum):
    BLOCKING = "blocking"
    NON_BLOCKING = "non-blocking"


class UserSentiment(str, Enum):
    SMOOTH = "smooth"
    CONFUSED = "confused"
    FRUSTRATED = "frustrated"
    BLOCKED = "blocked"


class SessionOutcomeStatus(str, Enum):
    COMPLETED = "completed"
    ABANDONED = "abandoned"
    ERROR_EXIT = "error_exit"


# ---------------------------------------------------------------------------
# Single-session summary structures (LLM output)
# ---------------------------------------------------------------------------

class KeyAction(BaseModel):
    event_id: str
    description: str
    exception: Optional[ExceptionSeverity] = None
    confusion: bool = False
    abandonment: bool = False


class SessionSegment(BaseModel):
    index: int
    name: str
    start_event_id: str
    end_event_id: str
    key_actions: list[KeyAction] = Field(default_factory=list)


class SegmentOutcome(BaseModel):
    segment_index: int
    success: bool
    summary: str


class SessionOutcome(BaseModel):
    success: bool
    description: str


class SingleSessionSummary(BaseModel):
    """Structured summary produced by the LLM for one session."""
    segments: list[SessionSegment] = Field(default_factory=list)
    segment_outcomes: list[SegmentOutcome] = Field(default_factory=list)
    session_outcome: SessionOutcome


# ---------------------------------------------------------------------------
# Preprocessed event data
# ---------------------------------------------------------------------------

class PreprocessedSession(BaseModel):
    session_id: str
    events_csv: str
    url_mapping: dict[str, str] = Field(default_factory=dict)
    window_mapping: dict[str, str] = Field(default_factory=dict)
    event_ids_mapping: dict[str, str] = Field(default_factory=dict)
    event_id_to_timestamp_ms: dict[str, int] = Field(default_factory=dict)
    event_id_to_context: dict[str, dict[str, Any]] = Field(default_factory=dict)
    event_count: int = 0
    metadata: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Cross-session pattern models
# ---------------------------------------------------------------------------

class PatternExample(BaseModel):
    session_id: str
    event_id: str
    description: str
    timestamp: Optional[str] = None
    session_start_time: Optional[str] = None
    replay_offset_ms: Optional[int] = None
    current_url: Optional[str] = None
    element_tag: Optional[str] = None
    element_text: Optional[str] = None
    element_ids: Optional[str] = None
    event_type: Optional[str] = None
    distinct_id: Optional[str] = None
    person_display: Optional[str] = None
    replay_url: Optional[str] = None


class ExtractedPattern(BaseModel):
    pattern_id: str
    name: str
    description: str
    severity: str = "warning"
    pattern_type: str = "exception"
    affected_session_count: int = 0
    affected_segment_count: int = 0
    total_example_count: int = 0
    examples: list[PatternExample] = Field(default_factory=list)


class PatternReport(BaseModel):
    """Cross-session pattern extraction result."""
    patterns: list[ExtractedPattern] = Field(default_factory=list)
    sessions_analyzed: int = 0
    sessions_succeeded: int = 0
    unmatched_session_ids: list[str] = Field(default_factory=list)
    clustering_metrics: Optional[dict] = None
    session_pattern_map: Optional[dict[str, list]] = None


# ---------------------------------------------------------------------------
# Pipeline-level result containers
# ---------------------------------------------------------------------------

class SessionSummaryResult(BaseModel):
    session_id: str
    status: str  # "success" | "failed" | "skipped"
    summary: Optional[SingleSessionSummary] = None
    error: Optional[str] = None
    video_validated: bool = False
    model_used: Optional[str] = None
    event_count: int = 0
    event_ids_mapping: dict[str, str] = Field(default_factory=dict)
    event_id_to_timestamp_ms: dict[str, int] = Field(default_factory=dict)
    url_mapping: dict[str, str] = Field(default_factory=dict)
    event_id_to_context: dict[str, dict[str, Any]] = Field(default_factory=dict)
    console_logs: list = Field(default_factory=list)
    network_requests: list = Field(default_factory=list)


class EventPipelineResult(BaseModel):
    """Top-level result for the entire event-summary pipeline run."""
    run_id: str
    sessions_total: int = 0
    sessions_succeeded: int = 0
    sessions_failed: int = 0
    session_results: list[SessionSummaryResult] = Field(default_factory=list)
    pattern_report: Optional[PatternReport] = None
    pattern_report_id: Optional[str] = None
