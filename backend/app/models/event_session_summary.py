import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import Boolean, DateTime, Integer, String, Text, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID, JSONB

from app.database import Base


class EventSessionSummary(Base):
    """Per-session LLM summary produced by the event-based pipeline."""

    __tablename__ = "event_session_summaries"
    __table_args__ = (
        UniqueConstraint(
            "project_id", "session_id",
            name="uq_event_session_summaries_project_session",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id"))
    run_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("analysis_runs.id", ondelete="SET NULL"), nullable=True)
    session_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)

    # Structured LLM output (segments, key_actions, outcomes)
    summary: Mapped[dict] = mapped_column(JSONB, nullable=False)
    # URL alias -> real URL mapping used when generating the summary
    url_mapping: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    # Deterministic event_id -> full event UUID mapping
    event_ids_mapping: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)

    model_used: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    video_validated: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    event_count: Mapped[int] = mapped_column(Integer, default=0)

    # Metadata from the session recording
    session_metadata: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    replay_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    replay_embed_token: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc),
    )

    project = relationship("Project")
