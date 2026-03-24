#!/usr/bin/env python3
"""Count PostHog sessions for a project over different time ranges.

Usage:
    python scripts/count_sessions.py <project_id>

Example:
    python scripts/count_sessions.py 123e4567-e89b-12d3-a456-426614174000
"""

import asyncio
import sys
import uuid

# Ensure backend is importable
sys.path.insert(0, "backend")

from sqlalchemy import select

from app.database import async_session
from app.models.project import Project
from app.models.project_credential import ProjectCredential
from app.routers.integrations import get_valid_posthog_token
from src.posthog_pipeline.client.posthog_client import PipelinePostHogClient


RANGES = [
    ("Last 24 hours", "-1d"),
    ("Last 7 days", "-7d"),
    ("Last 30 days", "-30d"),
]


async def count_sessions_for_range(
    client: PipelinePostHogClient, date_from: str
) -> int:
    """Run a HogQL COUNT(DISTINCT session_id) query for the given range."""
    query = (
        f"SELECT count(DISTINCT session_id) "
        f"FROM session_replay_events "
        f"WHERE start_time >= now() - toIntervalDay({abs(int(date_from[:-1]))})"
    )
    payload = {
        "query": {"kind": "HogQLQuery", "query": query},
        "name": "count_sessions",
    }
    resp = await client._request_with_retry(
        "POST",
        f"{client.project_base_url}/query/",
        label="count_sessions",
        timeout=30.0,
        json=payload,
    )
    data = resp.json()
    results = data.get("results", [])
    if results and isinstance(results[0], list) and results[0]:
        return int(results[0][0])
    return 0


async def main(project_id_str: str) -> None:
    project_uuid = uuid.UUID(project_id_str)

    async with async_session() as db:
        # Load project
        result = await db.execute(
            select(Project).where(Project.id == project_uuid)
        )
        project = result.scalar_one_or_none()
        if not project:
            print(f"Project {project_id_str} not found")
            sys.exit(1)

        # Load credentials
        cred_result = await db.execute(
            select(ProjectCredential).where(
                ProjectCredential.project_id == project.id
            )
        )
        credentials = cred_result.scalar_one_or_none()
        if not credentials:
            print(f"No credentials found for project {project_id_str}")
            sys.exit(1)

        # Prefer OAuth token, fall back to static API key
        oauth_token = await get_valid_posthog_token(project.id, db)
        api_key = oauth_token or credentials.posthog_api_key

    # Create PostHog client
    client = PipelinePostHogClient(
        api_key=api_key,
        host=project.posthog_host,
        project_id=project.posthog_project_id,
        timeout_seconds=30.0,
    )

    print(f"\nProject: {project.name}")
    print(f"PostHog project: {project.posthog_project_id}")
    print(f"Host: {project.posthog_host}")
    print("-" * 40)

    for label, date_from in RANGES:
        count = await count_sessions_for_range(client, date_from)
        print(f"{label:20s}  {count:>6,} sessions")

    print()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python scripts/count_sessions.py <project_id>")
        sys.exit(1)
    asyncio.run(main(sys.argv[1]))
