from __future__ import annotations

import asyncio
import logging
from typing import Any, Optional

import httpx
import orjson

from .types import (
    RecordingsListResponse,
    SessionQueryEvent,
    SessionRecordingMetadata,
    SnapshotSourcesResponse,
)

logger = logging.getLogger(__name__)

_RETRY_MAX = 3
_RETRY_BASE_DELAY = 2.0


def _is_retryable(exc: Exception) -> bool:
    if isinstance(exc, httpx.TimeoutException):
        return True
    if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code >= 500:
        return True
    return False


class PipelinePostHogClient:
    """Low-level PostHog client used by Phase 0/1 retrieval."""

    def __init__(
        self,
        api_key: str,
        host: str,
        project_id: str,
        timeout_seconds: float = 30.0,
    ):
        self.api_key = api_key
        self.host = host.rstrip("/")
        self.project_id = project_id
        self.project_base_url = f"{self.host}/api/environments/{self.project_id}"
        self.headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        self.timeout_seconds = timeout_seconds

    async def test_connection(self) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            resp = await client.get(
                f"{self.project_base_url}/session_recordings/",
                headers=self.headers,
                params={"limit": 1},
            )
            resp.raise_for_status()
            return resp.json()

    async def list_recordings(
        self,
        limit: int = 100,
        offset: int = 0,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
    ) -> RecordingsListResponse:
        params: dict[str, Any] = {"limit": limit, "offset": offset}
        if date_from:
            params["date_from"] = date_from
        if date_to:
            params["date_to"] = date_to

        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            resp = await client.get(
                f"{self.project_base_url}/session_recordings/",
                headers=self.headers,
                params=params,
            )
            resp.raise_for_status()
            return RecordingsListResponse.model_validate(resp.json())

    async def get_recording(self, session_id: str) -> SessionRecordingMetadata:
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            resp = await client.get(
                f"{self.project_base_url}/session_recordings/{session_id}/",
                headers=self.headers,
            )
            resp.raise_for_status()
            return SessionRecordingMetadata.model_validate(resp.json())

    async def get_snapshot_sources(self, session_id: str) -> SnapshotSourcesResponse:
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            resp = await client.get(
                f"{self.project_base_url}/session_recordings/{session_id}/snapshots",
                headers=self.headers,
                params={"blob_v2": "true"},
            )
            resp.raise_for_status()
            return SnapshotSourcesResponse.model_validate(resp.json())

    async def fetch_blob(
        self,
        session_id: str,
        blob_key: str,
        decompress: bool = False,
    ) -> bytes:
        return await self.fetch_blob_range(
            session_id=session_id,
            start_blob_key=blob_key,
            end_blob_key=blob_key,
            decompress=decompress,
        )

    async def fetch_blob_range(
        self,
        session_id: str,
        start_blob_key: str,
        end_blob_key: str,
        decompress: bool = False,
    ) -> bytes:
        last_exc: Exception | None = None
        for attempt in range(_RETRY_MAX):
            try:
                async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                    resp = await client.get(
                        f"{self.project_base_url}/session_recordings/{session_id}/snapshots",
                        headers=self.headers,
                        params={
                            "source": "blob_v2",
                            "start_blob_key": start_blob_key,
                            "end_blob_key": end_blob_key,
                            "decompress": str(decompress).lower(),
                        },
                    )
                    resp.raise_for_status()
                    return resp.content
            except Exception as exc:
                last_exc = exc
                if attempt < _RETRY_MAX - 1 and _is_retryable(exc):
                    delay = _RETRY_BASE_DELAY * (2 ** attempt)
                    logger.info("fetch_blob_range retry %d/%d for %s after %.1fs", attempt + 1, _RETRY_MAX, session_id, delay)
                    await asyncio.sleep(delay)
                    continue
                raise
        raise last_exc  # type: ignore[misc]

    async def query_session_events(
        self,
        session_id: str,
        event_names: Optional[list[str]] = None,
    ) -> list[SessionQueryEvent]:
        names = event_names or [
            "$exception",
            "$pageview",
            "$pageleave",
            "$rageclick",
            "$dead_click",
            "$autocapture",
            "$web_vitals",
            "$network_request",
            "$performance_event",
        ]
        quoted_events = ", ".join(f"'{_escape_hogql(name)}'" for name in names)
        sanitized_session_id = _escape_hogql(session_id)
        query = (
            "SELECT timestamp, event, distinct_id, properties "
            "FROM events "
            f"WHERE properties.$session_id = '{sanitized_session_id}' "
            f"AND event IN ({quoted_events}) "
            "ORDER BY timestamp "
            "LIMIT 1000"
        )

        payload = {
            "query": {
                "kind": "HogQLQuery",
                "query": query,
            },
            "name": "phase0_phase1_session_events",
        }

        query_timeout = max(self.timeout_seconds, 60.0)
        last_exc: Exception | None = None
        for attempt in range(_RETRY_MAX):
            try:
                async with httpx.AsyncClient(timeout=query_timeout) as client:
                    resp = await client.post(
                        f"{self.project_base_url}/query/",
                        headers=self.headers,
                        json=payload,
                    )
                    resp.raise_for_status()
                    return _parse_hogql_results(resp.json())
            except Exception as exc:
                last_exc = exc
                if attempt < _RETRY_MAX - 1 and _is_retryable(exc):
                    delay = _RETRY_BASE_DELAY * (2 ** attempt)
                    logger.info("query_session_events retry %d/%d for %s after %.1fs", attempt + 1, _RETRY_MAX, session_id, delay)
                    await asyncio.sleep(delay)
                    continue
                raise
        raise last_exc  # type: ignore[misc]

    async def get_sharing(self, session_id: str) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            resp = await client.get(
                f"{self.project_base_url}/session_recordings/{session_id}/sharing/",
                headers=self.headers,
            )
            resp.raise_for_status()
            return resp.json()

    async def patch_sharing(self, session_id: str, enabled: bool = True) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            resp = await client.patch(
                f"{self.project_base_url}/session_recordings/{session_id}/sharing/",
                headers=self.headers,
                json={"enabled": enabled},
            )
            resp.raise_for_status()
            return resp.json()

    async def refresh_sharing(self, session_id: str) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            resp = await client.post(
                f"{self.project_base_url}/session_recordings/{session_id}/sharing/refresh/",
                headers=self.headers,
                json={"enabled": True},
            )
            resp.raise_for_status()
            return resp.json()


def _escape_hogql(value: str) -> str:
    """Escape a value for safe interpolation inside a single-quoted HogQL string literal."""
    return value.replace("\\", "\\\\").replace("'", "\\'")


def _parse_hogql_results(payload: dict[str, Any]) -> list[SessionQueryEvent]:
    raw_results = payload.get("results", [])
    if not raw_results:
        return []

    if isinstance(raw_results[0], dict):
        rows = [_coerce_properties(row) for row in raw_results]
        return [SessionQueryEvent.model_validate(row) for row in rows]

    columns = payload.get("columns", [])
    parsed: list[SessionQueryEvent] = []
    for row in raw_results:
        if not isinstance(row, list):
            continue
        mapped = {key: row[idx] for idx, key in enumerate(columns) if idx < len(row)}
        mapped = _coerce_properties(mapped)
        try:
            parsed.append(SessionQueryEvent.model_validate(mapped))
        except Exception:
            continue
    return parsed


def _coerce_properties(row: dict[str, Any]) -> dict[str, Any]:
    """HogQL sometimes returns properties as a JSON string; parse it to a dict."""
    props = row.get("properties")
    if isinstance(props, str):
        try:
            row = {**row, "properties": orjson.loads(props)}
        except Exception:
            row = {**row, "properties": {}}
    return row
