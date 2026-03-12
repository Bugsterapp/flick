import asyncio
import logging
import uuid
from datetime import datetime

from sqlalchemy import select

from app.database import async_session
from app.models.project import Project
from app.models.issue import Issue
from app.models.analysis_run import AnalysisRun
from app.models.integration import Integration
from app.services.posthog_client import PostHogClient
from app.services.analyzer import SessionAnalyzer
from app.services.slack_client import SlackClient

logger = logging.getLogger(__name__)


async def process_replays(project_id: str, run_id: str, session_count: int = 25):
    """Background task: fetch recordings from PostHog, analyze them, save issues."""
    async with async_session() as db:
        try:
            # Get project
            result = await db.execute(select(Project).where(Project.id == uuid.UUID(project_id)))
            project = result.scalar_one_or_none()
            if not project:
                logger.error(f"Project {project_id} not found")
                return

            # Get analysis run
            result = await db.execute(select(AnalysisRun).where(AnalysisRun.id == uuid.UUID(run_id)))
            run = result.scalar_one_or_none()
            if not run:
                logger.error(f"Analysis run {run_id} not found")
                return

            # Initialize clients
            posthog = PostHogClient(
                api_key=project.posthog_api_key,
                host=project.posthog_host,
                project_id=project.posthog_project_id,
            )
            analyzer = SessionAnalyzer()

            # Fetch recordings with frustration signals
            logger.info(f"Fetching {session_count} recordings with frustration signals...")
            recordings = await posthog.list_recordings_with_frustration(
                limit=session_count, date_from="-7d"
            )

            if not recordings:
                # Fallback: get recent recordings even without explicit frustration signals
                logger.info("No recordings with frustration signals, fetching recent recordings...")
                recordings = await posthog.list_recordings(limit=session_count, date_from="-7d")

            run.sessions_total = len(recordings)
            await db.commit()

            total_issues_found = 0

            # Process recordings in batches
            batch_size = 5
            for i in range(0, len(recordings), batch_size):
                batch = recordings[i:i + batch_size]

                tasks = [_process_single_recording(posthog, analyzer, rec, project, db) for rec in batch]
                results = await asyncio.gather(*tasks, return_exceptions=True)

                for result in results:
                    if isinstance(result, Exception):
                        logger.error(f"Error processing recording: {result}")
                    elif isinstance(result, list):
                        total_issues_found += len(result)

                # Update progress
                run.sessions_processed = min(i + batch_size, len(recordings))
                run.issues_found = total_issues_found
                await db.commit()

                # Small delay to respect rate limits
                await asyncio.sleep(0.5)

            # Mark as completed
            run.status = "completed"
            run.completed_at = datetime.utcnow()
            run.issues_found = total_issues_found
            run.sessions_processed = len(recordings)
            await db.commit()

            # Send Slack notifications if configured
            try:
                new_issues_result = await db.execute(
                    select(Issue)
                    .where(Issue.project_id == project.id)
                    .where(Issue.created_at >= run.started_at)
                )
                new_issues = list(new_issues_result.scalars().all())
                await _send_slack_notifications(
                    project.id, len(recordings), new_issues, db
                )
            except Exception as e:
                logger.error(f"Slack notification failed: {e}")

            logger.info(
                f"Analysis complete: {len(recordings)} sessions processed, "
                f"{total_issues_found} issues found"
            )

        except Exception as e:
            logger.error(f"Analysis failed: {e}")
            # Update run status
            try:
                result = await db.execute(select(AnalysisRun).where(AnalysisRun.id == uuid.UUID(run_id)))
                run = result.scalar_one_or_none()
                if run:
                    run.status = "failed"
                    run.completed_at = datetime.utcnow()
                    await db.commit()
            except Exception:
                pass


async def _send_slack_notifications(
    project_id, sessions_processed: int, all_issues: list, db
) -> None:
    """Send Slack notifications if auto_notify is enabled."""
    result = await db.execute(
        select(Integration)
        .where(Integration.project_id == project_id)
        .where(Integration.type == "slack")
    )
    integration = result.scalar_one_or_none()
    if not integration:
        return

    config = integration.config or {}
    if not config.get("auto_notify"):
        return

    webhook_url = config.get("webhook_url", "")
    if not webhook_url:
        return

    client = SlackClient(webhook_url)

    # Send analysis summary
    await client.send_analysis_summary(sessions_processed, all_issues)

    # Send individual alerts for matching severities (max 5)
    notify_severities = config.get("notify_severities", ["critical", "high"])
    matching = [
        i for i in all_issues if i.severity in notify_severities
    ][:5]
    for issue in matching:
        await client.send_critical_alert(issue)


async def _process_single_recording(
    posthog: PostHogClient,
    analyzer: SessionAnalyzer,
    recording: dict,
    project: Project,
    db,
) -> list:
    """Process a single recording: get details, analyze, save issues."""
    session_id = recording.get("id", "")
    logger.info(f"Processing session: {session_id}")

    try:
        # Get detailed recording data
        recording_detail = await posthog.get_recording(session_id)

        # Extract events from the recording detail
        events = recording_detail.get("snapshot_data", {}).get("events", [])
        if not events:
            # Try getting events from the top-level
            events = recording_detail.get("events", [])

        if not events:
            logger.info(f"No events found for session {session_id}, skipping")
            return []

        # Enable sharing to get embed URL
        try:
            embed_token = await posthog.enable_sharing(session_id)
            embed_url = posthog.get_embed_url(embed_token) if embed_token else None
        except Exception as e:
            logger.warning(f"Could not enable sharing for {session_id}: {e}")
            embed_token = None
            embed_url = None

        # AI Analysis
        detected_issues = await analyzer.analyze_session(session_id, recording_detail, events)

        # Save issues to DB
        saved_issues = []
        for issue_data in detected_issues:
            issue = Issue(
                project_id=project.id,
                session_id=session_id,
                type=issue_data.get("type", "unknown"),
                severity=issue_data.get("severity", "medium"),
                title=issue_data.get("title", "Untitled Issue"),
                description=issue_data.get("description"),
                affected_element=issue_data.get("affected_element"),
                user_journey=issue_data.get("user_journey", []),
                technical_details={
                    "raw_analysis": issue_data.get("technical_details", ""),
                    "console_errors": analyzer.extract_console_errors(events),
                    "network_failures": analyzer.extract_network_failures(events),
                },
                replay_url=embed_url,
                replay_embed_token=embed_token,
                session_metadata={
                    "duration": recording_detail.get("recording_duration", 0),
                    "start_time": recording.get("start_time"),
                    "end_time": recording.get("end_time"),
                    "click_count": recording.get("click_count", 0),
                    "keypress_count": recording.get("keypress_count", 0),
                    "person": recording.get("person", {}).get("name") or recording.get("person", {}).get("distinct_ids", [None])[0] if recording.get("person") else None,
                },
            )
            db.add(issue)
            saved_issues.append(issue)

        await db.commit()
        logger.info(f"Session {session_id}: found {len(saved_issues)} issues")
        return saved_issues

    except Exception as e:
        logger.error(f"Error processing session {session_id}: {e}")
        return []
