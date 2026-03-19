"""Background worker that archives all project data to deleted_projects, then hard-deletes."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select, delete

from app.database import async_session
from app.models.project import Project
from app.models.project_credential import ProjectCredential
from app.models.issue_group import IssueGroup
from app.models.issue import Issue
from app.models.pending_issue import PendingIssue
from app.models.analysis_run import AnalysisRun
from app.models.integration import Integration
from app.models.integration_credential import IntegrationCredential
from app.models.session_processing_log import SessionProcessingLog
from app.models.detector_metric import DetectorRunMetric
from app.models.project_context import ProjectContext
from app.models.feedback_rule import FeedbackRule
from app.models.deleted_project import DeletedProject

logger = logging.getLogger(__name__)


def _json_safe(val: Any) -> Any:
    if isinstance(val, uuid.UUID):
        return str(val)
    if isinstance(val, datetime):
        return val.isoformat()
    if isinstance(val, Decimal):
        return float(val)
    return val


def _row_to_dict(row: Any, columns: list[str]) -> dict:
    return {col: _json_safe(getattr(row, col, None)) for col in columns}


async def archive_and_delete_project(project_id: str, deleted_by: str) -> None:
    pid = uuid.UUID(project_id)

    async with async_session() as db:
        project = (await db.execute(
            select(Project).where(Project.id == pid)
        )).scalar_one_or_none()

        if not project:
            logger.warning("Project %s not found, skipping archive", project_id)
            return

        project_data = _row_to_dict(project, [
            "id", "user_id", "name", "posthog_host", "posthog_project_id",
            "review_required", "created_at", "deleted_at",
        ])

        creds = (await db.execute(
            select(ProjectCredential).where(ProjectCredential.project_id == pid)
        )).scalar_one_or_none()
        creds_data = _row_to_dict(creds, [
            "project_id", "posthog_api_key", "created_at",
        ]) if creds else None

        groups = (await db.execute(
            select(IssueGroup).where(IssueGroup.project_id == pid)
        )).scalars().all()
        groups_data = [_row_to_dict(g, [
            "id", "project_id", "fingerprint", "type", "severity", "title",
            "description", "affected_element", "first_seen", "last_seen",
            "occurrence_count", "session_count", "affected_users",
            "sample_session_ids", "sample_replay_url", "status",
            "linear_issue_id", "source", "feedback", "feedback_note", "created_at",
        ]) for g in groups]

        issues = (await db.execute(
            select(Issue).where(Issue.project_id == pid)
        )).scalars().all()
        issues_data = [_row_to_dict(i, [
            "id", "project_id", "group_id", "session_id", "type", "severity",
            "title", "description", "affected_element", "user_journey",
            "technical_details", "replay_url", "replay_embed_token",
            "session_metadata", "status", "linear_issue_id", "fingerprint",
            "source", "braintrust_trace_id", "created_at",
        ]) for i in issues]

        pending = (await db.execute(
            select(PendingIssue).where(PendingIssue.project_id == pid)
        )).scalars().all()
        pending_data = [_row_to_dict(p, [
            "id", "project_id", "session_id", "type", "severity", "title",
            "description", "affected_element", "user_journey",
            "technical_details", "replay_url", "replay_embed_token",
            "session_metadata", "fingerprint", "source", "braintrust_trace_id", "recording_metadata",
            "review_status", "reviewed_at", "reviewed_by", "rejection_reason",
            "created_at",
        ]) for p in pending]

        runs = (await db.execute(
            select(AnalysisRun).where(AnalysisRun.project_id == pid)
        )).scalars().all()
        runs_data = [_row_to_dict(r, [
            "id", "project_id", "status", "sessions_total", "sessions_processed",
            "issues_found", "started_at", "completed_at",
        ]) for r in runs]

        integrations = (await db.execute(
            select(Integration).where(Integration.project_id == pid)
        )).scalars().all()
        integrations_data = [_row_to_dict(i, [
            "id", "project_id", "type", "created_at",
        ]) for i in integrations]

        int_creds = (await db.execute(
            select(IntegrationCredential).where(IntegrationCredential.project_id == pid)
        )).scalars().all()
        int_creds_data = [_row_to_dict(ic, [
            "project_id", "type", "config", "created_at",
        ]) for ic in int_creds]

        logs = (await db.execute(
            select(SessionProcessingLog).where(SessionProcessingLog.project_id == pid)
        )).scalars().all()
        logs_data = [_row_to_dict(l, [
            "id", "project_id", "run_id", "session_id", "status", "issues_found",
            "error_message", "session_start_time", "session_end_time",
            "session_duration", "session_url", "replay_url", "processed_at",
            "processing_duration_ms", "detection_source", "created_at",
        ]) for l in logs]

        metrics = (await db.execute(
            select(DetectorRunMetric).where(DetectorRunMetric.project_id == pid)
        )).scalars().all()
        metrics_data = [_row_to_dict(m, [
            "id", "run_id", "project_id", "session_id", "detector_name",
            "findings_raw_count", "findings_deduped_count", "signals",
            "severity_counts", "execution_time_ms", "error", "created_at",
        ]) for m in metrics]

        ctx = (await db.execute(
            select(ProjectContext).where(ProjectContext.project_id == pid)
        )).scalar_one_or_none()
        ctx_data = _row_to_dict(ctx, [
            "project_id", "product_description", "updated_at", "created_at",
        ]) if ctx else None

        rules = (await db.execute(
            select(FeedbackRule).where(FeedbackRule.project_id == pid)
        )).scalars().all()
        rules_data = [_row_to_dict(r, [
            "id", "project_id", "rule_type", "signal", "url_pattern",
            "element_pattern", "source_feedback", "source_group_id",
            "feedback_note", "match_count", "active", "updated_at", "created_at",
        ]) for r in rules]

        archived_data = {
            "project": project_data,
            "credentials": creds_data,
            "issue_groups": groups_data,
            "issues": issues_data,
            "pending_issues": pending_data,
            "analysis_runs": runs_data,
            "integrations": integrations_data,
            "integration_credentials": int_creds_data,
            "session_processing_logs": logs_data,
            "detector_run_metrics": metrics_data,
            "project_context": ctx_data,
            "feedback_rules": rules_data,
        }

        archive_row = DeletedProject(
            original_project_id=pid,
            user_id=project.user_id,
            project_name=project.name,
            archived_data=archived_data,
            deleted_by=uuid.UUID(deleted_by),
        )
        db.add(archive_row)
        await db.flush()

        await db.delete(project)
        await db.commit()

        logger.info(
            "Project %s (%s) archived and deleted. Archive ID: %s",
            project_id, project.name, archive_row.id,
        )
