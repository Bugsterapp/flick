import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import String, DateTime, Integer, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID

from app.database import Base


class AnalysisRun(Base):
    __tablename__ = "analysis_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id"))
    status: Mapped[str] = mapped_column(String(20), default="running")
    sessions_total: Mapped[int] = mapped_column(Integer, default=0)
    sessions_processed: Mapped[int] = mapped_column(Integer, default=0)
    issues_found: Mapped[int] = mapped_column(Integer, default=0)
    sessions_with_issues: Mapped[int] = mapped_column(Integer, default=0)
    sessions_without_issues: Mapped[int] = mapped_column(Integer, default=0)
    groups_created: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    triggered_rule_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("session_rules.id", ondelete="SET NULL"), nullable=True,
    )

    project = relationship("Project", back_populates="analysis_runs")
    session_processing_logs = relationship("SessionProcessingLog", back_populates="analysis_run", cascade="all, delete-orphan")
    detector_run_metrics = relationship("DetectorRunMetric", back_populates="analysis_run", cascade="all, delete-orphan")
