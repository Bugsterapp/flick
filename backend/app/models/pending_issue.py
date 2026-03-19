import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import String, DateTime, Text, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID, JSONB

from app.database import Base


class PendingIssue(Base):
    __tablename__ = "pending_issues"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id"))
    session_id: Mapped[str] = mapped_column(String(255), nullable=False)
    type: Mapped[str] = mapped_column(String(50), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    affected_element: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    user_journey: Mapped[Optional[dict]] = mapped_column(JSONB, default=list)
    technical_details: Mapped[Optional[dict]] = mapped_column(JSONB, default=dict)
    replay_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    replay_embed_token: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    session_metadata: Mapped[Optional[dict]] = mapped_column(JSONB, default=dict)
    fingerprint: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    source: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    recording_metadata: Mapped[Optional[dict]] = mapped_column(JSONB, default=dict)
    braintrust_trace_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    review_status: Mapped[str] = mapped_column(String(20), default="pending")
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_by: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), nullable=True)
    rejection_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    project = relationship("Project", back_populates="pending_issues")
