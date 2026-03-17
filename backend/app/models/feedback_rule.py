import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import String, Text, Integer, Boolean, DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID

from app.database import Base


class FeedbackRule(Base):
    __tablename__ = "feedback_rules"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False,
    )
    rule_type: Mapped[str] = mapped_column(String(30), nullable=False)
    signal: Mapped[str] = mapped_column(String(100), nullable=False)
    url_pattern: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    element_pattern: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    source_feedback: Mapped[str] = mapped_column(String(30), nullable=False)
    source_group_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("issue_groups.id", ondelete="SET NULL"), nullable=True,
    )
    feedback_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    match_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc),
    )

    project = relationship("Project", backref="feedback_rules")
    source_group = relationship("IssueGroup", foreign_keys=[source_group_id])
