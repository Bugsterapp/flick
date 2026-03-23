import uuid
from datetime import date, datetime, timezone
from typing import Optional

from sqlalchemy import Date, DateTime, Integer, String, Text, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID, JSONB

from app.database import Base


class InsightReport(Base):
    __tablename__ = "insight_reports"
    __table_args__ = (
        UniqueConstraint("project_id", "period_type", "period_start", name="uq_insight_reports_project_period"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id"))
    period_type: Mapped[str] = mapped_column(String(10), nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    headline_narrative: Mapped[str] = mapped_column(Text, nullable=False)
    top_friction_points: Mapped[list] = mapped_column(JSONB, default=list)
    drop_off_highlights: Mapped[list] = mapped_column(JSONB, default=list)
    critical_issues: Mapped[list] = mapped_column(JSONB, default=list)
    session_stats: Mapped[dict] = mapped_column(JSONB, default=dict)
    sessions_analyzed: Mapped[int] = mapped_column(Integer, default=0)
    issues_found: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    project = relationship("Project", back_populates="insight_reports")
