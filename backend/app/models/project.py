import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import Boolean, String, Text, DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID, JSONB

from app.database import Base


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    posthog_host: Mapped[str] = mapped_column(String(255), default="https://us.posthog.com")
    posthog_project_id: Mapped[str] = mapped_column(String(255), nullable=False)
    review_required: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True, default=None)
    analysis_filters: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True, default=None)
    posthog_status: Mapped[str] = mapped_column(String(20), default="ok", server_default="ok")
    posthog_status_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True, default=None)

    credentials = relationship(
        "ProjectCredential",
        back_populates="project",
        uselist=False,
        cascade="all, delete-orphan",
    )
    issue_groups = relationship("IssueGroup", back_populates="project", cascade="all, delete-orphan")
    issues = relationship("Issue", back_populates="project", cascade="all, delete-orphan")
    integrations = relationship("Integration", back_populates="project", cascade="all, delete-orphan")
    analysis_runs = relationship("AnalysisRun", back_populates="project", cascade="all, delete-orphan")
    session_processing_logs = relationship("SessionProcessingLog", back_populates="project", cascade="all, delete-orphan")
    detector_run_metrics = relationship("DetectorRunMetric", back_populates="project", cascade="all, delete-orphan")
    pending_issues = relationship("PendingIssue", back_populates="project", cascade="all, delete-orphan")
    access_entries = relationship("ProjectAccess", back_populates="project", cascade="all, delete-orphan")
    session_summaries = relationship("SessionSummary", back_populates="project", cascade="all, delete-orphan")
    insight_reports = relationship("InsightReport", back_populates="project", cascade="all, delete-orphan")
