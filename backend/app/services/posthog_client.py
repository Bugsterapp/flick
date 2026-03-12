import httpx
from typing import Optional


class PostHogClient:
    def __init__(self, api_key: str, host: str, project_id: str):
        self.api_key = api_key
        self.host = host.rstrip("/")
        self.project_id = project_id
        # Use project-scoped session recording endpoints to avoid environment-id ambiguity.
        self.base_url = f"{self.host}/api/projects/{self.project_id}"
        self.headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    async def test_connection(self) -> dict:
        """Test if the API key and project ID are valid."""
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(
                f"{self.base_url}/session_recordings/",
                headers=self.headers,
                params={"limit": 1},
            )
            resp.raise_for_status()
            return resp.json()

    async def list_recordings(
        self,
        limit: int = 25,
        date_from: str = "-7d",
        events_filter: Optional[list] = None,
    ) -> list:
        """List session recordings with optional event filters."""
        params = {"limit": limit, "date_from": date_from}

        async with httpx.AsyncClient(timeout=30) as client:
            if events_filter:
                # Some PostHog deployments accept POST bodies for event-filtered recording queries.
                # If unsupported, we fall back to standard listing.
                body = {"events": events_filter}
                resp = await client.post(
                    f"{self.base_url}/session_recordings/",
                    headers=self.headers,
                    params=params,
                    json=body,
                )
                if resp.status_code in (400, 404, 405):
                    resp = await client.get(
                        f"{self.base_url}/session_recordings/",
                        headers=self.headers,
                        params=params,
                    )
            else:
                resp = await client.get(
                    f"{self.base_url}/session_recordings/",
                    headers=self.headers,
                    params=params,
                )
            resp.raise_for_status()
            data = resp.json()
            return data.get("results", [])

    async def list_recordings_with_frustration(self, limit: int = 25, date_from: str = "-7d") -> list:
        """List recordings that have frustration signals (rage clicks, dead clicks, exceptions)."""
        events_filter = [
            {"id": "$rageclick", "type": "events"},
            {"id": "$dead_click", "type": "events"},
            {"id": "$exception", "type": "events"},
        ]
        try:
            return await self.list_recordings(limit=limit, date_from=date_from, events_filter=events_filter)
        except httpx.HTTPError:
            return []

    async def get_recording(self, session_id: str) -> dict:
        """Get detailed recording metadata including events."""
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(
                f"{self.base_url}/session_recordings/{session_id}/",
                headers=self.headers,
            )
            resp.raise_for_status()
            return resp.json()

    async def enable_sharing(self, session_id: str) -> str:
        """Enable sharing for a recording and return the embed token."""
        async with httpx.AsyncClient(timeout=15) as client:
            # First check if sharing is already enabled
            resp = await client.get(
                f"{self.base_url}/session_recordings/{session_id}/sharing/",
                headers=self.headers,
            )

            if resp.status_code == 200:
                data = resp.json()
                if data.get("enabled"):
                    return data.get("access_token", "")
                if data.get("results") and len(data["results"]) > 0:
                    existing = data["results"][0]
                    if existing.get("enabled"):
                        return existing.get("access_token", "")

            # Enable sharing
            resp = await client.post(
                f"{self.base_url}/session_recordings/{session_id}/sharing/refresh/",
                headers=self.headers,
                json={},
            )
            resp.raise_for_status()
            result = resp.json()
            return result.get("access_token", "")

    def get_embed_url(self, access_token: str) -> str:
        """Get the embed URL for a shared recording."""
        return f"{self.host}/embedded/{access_token}"

    async def get_recording_events(self, session_id: str) -> list:
        """Extract events from a recording's detail endpoint."""
        recording = await self.get_recording(session_id)
        return recording.get("snapshot_data", {}).get("events", [])
