import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import Date, DateTime, Integer, Numeric, String, Text, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID, JSONB

from app.database import Base


class SessionSummary(Base):
    __tablename__ = "session_summaries"
    __table_args__ = (
        UniqueConstraint("project_id", "session_id", name="uq_session_summaries_project_session"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id"))
    session_id: Mapped[str] = mapped_column(String(255), nullable=False)
    summary_text: Mapped[str] = mapped_column(Text, nullable=False)
    pages_visited: Mapped[list] = mapped_column(JSONB, default=list)
    friction_points: Mapped[list] = mapped_column(JSONB, default=list)
    drop_off_page: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    drop_off_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    user_sentiment: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    session_outcome: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    session_duration: Mapped[Optional[Decimal]] = mapped_column(Numeric, nullable=True)
    distinct_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    replay_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    issues_found: Mapped[int] = mapped_column(Integer, default=0)
    session_date: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    project = relationship("Project", back_populates="session_summaries")
