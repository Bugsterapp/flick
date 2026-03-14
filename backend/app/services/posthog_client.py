import httpx
from typing import Optional

from src.posthog_pipeline.client.posthog_client import PipelinePostHogClient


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
        except httpx.HTTPError:
            return []

    async def get_recording(self, session_id: str) -> dict:
        """Get detailed recording metadata including events."""
        recording = await self.pipeline_client.get_recording(session_id)
        return recording.model_dump(mode="json")

    async def enable_sharing(self, session_id: str) -> str:
        """Enable sharing for a recording and return the embed token."""
        sharing = await self.pipeline_client.get_sharing(session_id)
        if sharing.get("enabled"):
            return sharing.get("access_token", "")
        if sharing.get("results") and len(sharing["results"]) > 0:
            existing = sharing["results"][0]
            if existing.get("enabled"):
                return existing.get("access_token", "")

        refreshed = await self.pipeline_client.refresh_sharing(session_id)
        return refreshed.get("access_token", "")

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
