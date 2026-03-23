import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import String, Text, Integer, Boolean, DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID, JSONB

from app.database import Base


class SessionRule(Base):
    __tablename__ = "session_rules"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    posthog_event_name: Mapped[str] = mapped_column(String(255), nullable=False)
    property_filters: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    verification_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    window_before_ms: Mapped[int] = mapped_column(Integer, default=60000, nullable=False)
    window_after_ms: Mapped[int] = mapped_column(Integer, default=420000, nullable=False)
    output_categories: Mapped[Optional[list]] = mapped_column(JSONB, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc),
    )

    project = relationship("Project", backref="session_rules")
