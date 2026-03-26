import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import DateTime, Integer, String, Text, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID, JSONB

from app.database import Base


class SessionPatternReport(Base):
    """Cross-session pattern report produced by the event-based pipeline."""

    __tablename__ = "session_pattern_reports"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id"))
    run_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("analysis_runs.id", ondelete="SET NULL"), nullable=True)

    title: Mapped[str] = mapped_column(String(500), nullable=False, default="Pattern Report")
    # List of session IDs that were included in the analysis
    session_ids: Mapped[list] = mapped_column(JSONB, default=list)
    # The extracted patterns with examples (PatternReport model serialised)
    patterns: Mapped[dict] = mapped_column(JSONB, nullable=False)

    sessions_analyzed: Mapped[int] = mapped_column(Integer, default=0)
    sessions_succeeded: Mapped[int] = mapped_column(Integer, default=0)
    model_used: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    execution_mode: Mapped[str] = mapped_column(String(50), nullable=False, default="event_summary")
    session_rule_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("session_rules.id", ondelete="SET NULL"), nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc),
    )

    project = relationship("Project")
    session_rule = relationship("SessionRule")
