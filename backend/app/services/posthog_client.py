import logging

import httpx
import sentry_sdk
from typing import Optional

from src.posthog_pipeline.client.posthog_client import PipelinePostHogClient

logger = logging.getLogger(__name__)


class PostHogClient:
    def __init__(self, api_key: str, host: str, project_id: str):
        self.api_key = api_key
        self.host = host.rstrip("/")
        self.project_id = project_id
        self.base_url = f"{self.host}/api/environments/{self.project_id}"
        self.headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        self.pipeline_client = PipelinePostHogClient(
            api_key=api_key,
            host=host,
            project_id=project_id,
        )

    async def test_connection(self) -> dict:
        """Test if the API key and project ID are valid."""
        return await self.pipeline_client.test_connection()

    async def test_all_permissions(self) -> dict[str, dict]:
        """Test all required PostHog API scopes and return per-scope results."""
        return await self.pipeline_client.test_all_permissions()

    async def list_recordings(
        self,
        limit: int = 25,
        date_from: str = "-7d",
        events_filter: Optional[list] = None,
    ) -> list:
        """
        List session recordings.

        `events_filter` is accepted for backward compatibility but ignored; filtering
        now happens in the pipeline discovery layer.
        """
        _ = events_filter
        page = await self.pipeline_client.list_recordings(
            limit=limit,
            offset=0,
            date_from=date_from,
        )
        return [recording.model_dump(mode="json") for recording in page.results]

    async def list_recordings_with_frustration(self, limit: int = 25, date_from: str = "-7d") -> list:
        """
        Backward-compatible shim.

        Historically this used API-side event filters; now discovery controls
        selection strategy, so this returns the same as `list_recordings`.
        """
        try:
            return await self.list_recordings(limit=limit, date_from=date_from)
        except httpx.HTTPError as e:
            sentry_sdk.capture_exception(e)
            return []

    async def get_recording(self, session_id: str) -> dict:
        """Get detailed recording metadata including events."""
        recording = await self.pipeline_client.get_recording(session_id)
        return recording.model_dump(mode="json")

    async def enable_sharing(self, session_id: str) -> str:
        """Enable sharing for a recording and return the embed token."""
        sharing = await self.pipeline_client.get_sharing(session_id)
        if sharing.get("enabled") and sharing.get("access_token"):
            return sharing["access_token"]

        patched = await self.pipeline_client.patch_sharing(session_id, enabled=True)
        return patched.get("access_token", "")

    def get_embed_url(self, access_token: str) -> str:
        """Get the embed URL for a shared recording."""
        return f"{self.host}/embedded/{access_token}"

    def get_direct_replay_url(self, session_id: str) -> str:
        """Direct link to the replay in PostHog (no sharing token needed)."""
        return f"{self.host}/project/{self.project_id}/replay/{session_id}"

    async def get_recording_events(self, session_id: str) -> list:
        """Fetch query-backed event stream used by the analyzer pipeline."""
        events = await self.pipeline_client.query_session_events(session_id)
        return [event.model_dump(mode="json") for event in events]

    async def get_event_definitions(
        self, search: str | None = None, limit: int = 50
    ) -> list[dict]:
        """Fetch custom event names sorted by most recently seen.

        Uses a HogQL query against the ``/query/`` endpoint (which works
        reliably with both environment and project IDs) instead of the
        ``event_definitions`` REST endpoint which is project-scoped only.
        """
        from src.posthog_pipeline.client.posthog_client import _escape_hogql

        search_clause = ""
        if search:
            escaped = _escape_hogql(search)
            search_clause = f"AND event ILIKE '%{escaped}%' "

        query = (
            "SELECT event, max(timestamp) AS last_seen_at "
            "FROM events "
            "WHERE event NOT LIKE '$%%' "
            f"{search_clause}"
            "GROUP BY event "
            "ORDER BY last_seen_at DESC "
            f"LIMIT {int(limit)}"
        )

        resp = await self.pipeline_client._request_with_retry(
            "POST",
            f"{self.base_url}/query/",
            label="get_event_definitions",
            timeout=30.0,
            json={
                "query": {"kind": "HogQLQuery", "query": query},
                "name": "custom_event_definitions",
            },
        )

        data = resp.json()
        results: list[dict] = []
        for row in data.get("results", []):
            if isinstance(row, list) and len(row) >= 2:
                results.append({
                    "name": row[0],
                    "description": None,
                    "last_seen_at": row[1],
                    "tags": [],
                })
        return results

    async def get_session_count(self, date_from: str = "-7d") -> int:
        """Get total session recording count from PostHog for a time range.

        Uses list_recordings with limit=1 to fetch only the count field
        without transferring actual recording data.
        """
        page = await self.pipeline_client.list_recordings(
            limit=1, offset=0, date_from=date_from,
        )
        return page.count

    async def get_filtered_session_ids(
        self,
        date_from: str = "-7d",
        event_name: str | None = None,
        visited_url: str | None = None,
        person_distinct_id: str | None = None,
        has_console_errors: bool | None = None,
        min_duration_seconds: int | None = None,
        person_property_filters: list[dict] | None = None,
        limit: int = 500,
    ) -> list[str]:
        """Get session IDs matching PostHog filters via HogQL.

        Delegates to the pipeline client's query_filtered_session_ids which
        builds a HogQL query against session_replay_events.
        """
        from src.posthog_pipeline.client.types import (
            PersonPropertyFilter,
            SessionDiscoveryFilters,
        )

        pp_filters = None
        if person_property_filters:
            pp_filters = [
                PersonPropertyFilter(key=f["key"], value=f["value"])
                for f in person_property_filters
                if f.get("key") and f.get("value")
            ]

        filters = SessionDiscoveryFilters(
            person_distinct_id=person_distinct_id,
            visited_url=visited_url,
            min_duration_seconds=min_duration_seconds,
            has_console_errors=has_console_errors,
            custom_event=event_name,
            person_property_filters=pp_filters or None,
        )

        return await self.pipeline_client.query_filtered_session_ids(
            filters=filters if not filters.is_empty() else None,
            date_from=date_from,
            limit=limit,
        )
