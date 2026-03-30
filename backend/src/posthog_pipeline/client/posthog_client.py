from __future__ import annotations

import asyncio
import logging
import random
import re
from typing import Any, Optional

import httpx
import orjson

from .types import (
    RecordingsListResponse,
    SessionDiscoveryFilters,
    SessionQueryEvent,
    SessionRecordingMetadata,
    SnapshotSourcesResponse,
)

logger = logging.getLogger(__name__)

_RETRY_MAX = 3
_RETRY_BASE_DELAY = 2.0
_DEFAULT_MAX_CONCURRENT = 6

# Maps request label prefixes to the PostHog API scope they require.
_LABEL_TO_SCOPE: dict[str, str] = {
    "test_connection": "session_recording:read",
    "list_recordings": "session_recording:read",
    "get_recording": "session_recording:read",
    "get_snapshot_sources": "session_recording:read",
    "fetch_snapshot_source": "session_recording:read",
    "query_session_events": "query:read",
    "query_filtered_session_ids": "query:read",
    "get_event_definitions": "query:read",
    "get_sharing": "sharing_configuration:read",
    "patch_sharing": "sharing_configuration:write",
    "refresh_sharing": "sharing_configuration:write",
}


class PostHogPermissionError(Exception):
    """Raised when PostHog returns 401 or 403, indicating a key/scope problem."""

    def __init__(self, status_code: int, scope_hint: str, detail: str):
        self.status_code = status_code
        self.scope_hint = scope_hint
        super().__init__(
            f"PostHog {status_code}: {detail} (likely missing scope: {scope_hint})"
        )


def _is_retryable(exc: Exception) -> bool:
    if isinstance(exc, httpx.TimeoutException):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        if code == 429 or code >= 500:
            return True
    return False


_MAX_RETRY_DELAY = 30.0  # never sleep longer than 30s per retry


def _retry_delay(exc: Exception, attempt: int) -> float:
    """Compute backoff with jitter; honour Retry-After on 429s (capped)."""
    if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 429:
        retry_after = exc.response.headers.get("Retry-After")
        if retry_after:
            try:
                return min(float(retry_after), _MAX_RETRY_DELAY) + random.uniform(0.1, 1.0)
            except ValueError:
                pass
    base = _RETRY_BASE_DELAY * (2 ** attempt)
    return min(base + random.uniform(0, base * 0.5), _MAX_RETRY_DELAY)


class PipelinePostHogClient:
    """Low-level PostHog client used by Phase 0/1 retrieval."""

    def __init__(
        self,
        api_key: str,
        host: str,
        project_id: str,
        timeout_seconds: float = 30.0,
        max_concurrent_requests: int = _DEFAULT_MAX_CONCURRENT,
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
        self._semaphore = asyncio.Semaphore(max_concurrent_requests)

    async def _request_with_retry(
        self,
        method: str,
        url: str,
        label: str,
        timeout: float | None = None,
        **kwargs: Any,
    ) -> httpx.Response:
        timeout = timeout or self.timeout_seconds
        last_exc: Exception | None = None
        for attempt in range(_RETRY_MAX):
            try:
                async with self._semaphore:
                    async with httpx.AsyncClient(timeout=timeout) as client:
                        resp = await client.request(
                            method, url, headers=self.headers, **kwargs,
                        )
                        resp.raise_for_status()
                        return resp
            except Exception as exc:
                last_exc = exc
                if isinstance(exc, httpx.HTTPStatusError) and exc.response is not None:
                    logger.error(
                        "%s HTTP %d — %s",
                        label, exc.response.status_code, exc.response.text[:1000],
                    )
                if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in (401, 403):
                    scope = _LABEL_TO_SCOPE.get(label.split("(")[0], "unknown")
                    raise PostHogPermissionError(
                        status_code=exc.response.status_code,
                        scope_hint=scope,
                        detail=exc.response.text[:200],
                    ) from exc
                if attempt < _RETRY_MAX - 1 and _is_retryable(exc):
                    delay = _retry_delay(exc, attempt)
                    logger.info(
                        "%s retry %d/%d after %.1fs",
                        label, attempt + 1, _RETRY_MAX, delay,
                    )
                    await asyncio.sleep(delay)
                    continue
                raise
        raise last_exc  # type: ignore[misc]

    async def test_all_permissions(self) -> dict[str, dict]:
        """Test each required PostHog API scope and return per-scope results.

        Returns a dict like:
        {
            "session_recording:read": {"ok": True},
            "query:read": {"ok": False, "status": 403, "error": "Forbidden"},
        }
        """
        results: dict[str, dict] = {}
        timeout = min(self.timeout_seconds, 15.0)

        # 1. session_recording:read — GET /session_recordings/?limit=1
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.get(
                    f"{self.project_base_url}/session_recordings/",
                    headers=self.headers,
                    params={"limit": 1},
                )
                resp.raise_for_status()
                results["session_recording:read"] = {"ok": True}
        except httpx.HTTPStatusError as e:
            results["session_recording:read"] = {
                "ok": False,
                "status": e.response.status_code,
                "error": e.response.text[:200],
            }
        except httpx.RequestError:
            raise  # network error — can't test anything

        # 2. query:read — POST /query/ with SELECT 1
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(
                    f"{self.project_base_url}/query/",
                    headers=self.headers,
                    json={"query": {"kind": "HogQLQuery", "query": "SELECT 1"}},
                )
                resp.raise_for_status()
                results["query:read"] = {"ok": True}
        except httpx.HTTPStatusError as e:
            results["query:read"] = {
                "ok": False,
                "status": e.response.status_code,
                "error": e.response.text[:200],
            }
        except httpx.RequestError:
            raise  # network error — can't test anything

        # 3. sharing_configuration:write — PATCH sharing on a fake session
        #    Only 401/403 means the scope is denied. Any other error (404, 400,
        #    405, 500, etc.) means the request passed authorization — the scope
        #    is granted, the endpoint just can't act on a non-existent session.
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.patch(
                    f"{self.project_base_url}/session_recordings/__test__/sharing/",
                    headers=self.headers,
                    json={"enabled": True},
                )
                resp.raise_for_status()
                results["sharing_configuration:write"] = {"ok": True}
        except httpx.HTTPStatusError as e:
            if e.response.status_code in (401, 403):
                results["sharing_configuration:write"] = {
                    "ok": False,
                    "status": e.response.status_code,
                    "error": e.response.text[:200],
                }
            else:
                results["sharing_configuration:write"] = {"ok": True}
        except httpx.RequestError:
            raise  # network error — can't test anything

        return results

    async def test_connection(self) -> dict[str, Any]:
        resp = await self._request_with_retry(
            "GET",
            f"{self.project_base_url}/session_recordings/",
            label="test_connection",
            params={"limit": 1},
        )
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

        resp = await self._request_with_retry(
            "GET",
            f"{self.project_base_url}/session_recordings/",
            label="list_recordings",
            params=params,
        )
        return RecordingsListResponse.model_validate(resp.json())

    async def get_recording(self, session_id: str) -> SessionRecordingMetadata:
        resp = await self._request_with_retry(
            "GET",
            f"{self.project_base_url}/session_recordings/{session_id}/",
            label=f"get_recording({session_id})",
        )
        return SessionRecordingMetadata.model_validate(resp.json())

    async def get_snapshot_sources(self, session_id: str) -> SnapshotSourcesResponse:
        resp = await self._request_with_retry(
            "GET",
            f"{self.project_base_url}/session_recordings/{session_id}/snapshots",
            label=f"get_snapshot_sources({session_id})",
        )
        return SnapshotSourcesResponse.model_validate(resp.json())

    async def fetch_blob(
        self,
        session_id: str,
        blob_key: str,
        decompress: bool = True,
        source: str = "blob_v2",
    ) -> bytes:
        if source == "blob_v2":
            return await self.fetch_blob_range(
                session_id=session_id,
                start_blob_key=blob_key,
                end_blob_key=blob_key,
                decompress=decompress,
                source=source,
            )
        return await self.fetch_snapshot_source(
            session_id=session_id,
            source=source,
            blob_key=blob_key,
            decompress=decompress,
        )

    async def fetch_snapshot_source(
        self,
        session_id: str,
        source: str,
        *,
        blob_key: str | None = None,
        start_blob_key: str | None = None,
        end_blob_key: str | None = None,
        decompress: bool = False,
    ) -> bytes:
        params: dict[str, Any] = {
            "source": source,
            "decompress": str(decompress).lower(),
        }
        if blob_key:
            params["blob_key"] = blob_key
        if start_blob_key:
            params["start_blob_key"] = start_blob_key
        if end_blob_key:
            params["end_blob_key"] = end_blob_key

        resp = await self._request_with_retry(
            "GET",
            f"{self.project_base_url}/session_recordings/{session_id}/snapshots",
            label=f"fetch_snapshot_source({session_id},{source})",
            timeout=max(self.timeout_seconds, 90.0),
            params=params,
        )
        return resp.content

    async def fetch_blob_range(
        self,
        session_id: str,
        start_blob_key: str,
        end_blob_key: str,
        decompress: bool = True,
        source: str = "blob_v2",
    ) -> bytes:
        return await self.fetch_snapshot_source(
            session_id=session_id,
            source=source,
            start_blob_key=start_blob_key,
            end_blob_key=end_blob_key,
            decompress=decompress,
        )

    async def query_session_events(
        self,
        session_id: str,
        event_names: Optional[list[str]] = None,
        session_start: Optional[str] = None,
        session_end: Optional[str] = None,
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
            "$console_log",
        ]
        quoted_events = ", ".join(f"'{_escape_hogql(name)}'" for name in names)
        sanitized_session_id = _escape_hogql(session_id)

        time_bounds = ""
        if session_start:
            escaped_start = _escape_hogql(session_start)
            time_bounds += f"AND timestamp >= toDateTime('{escaped_start}') - INTERVAL 1 HOUR "
        if session_end:
            escaped_end = _escape_hogql(session_end)
            time_bounds += f"AND timestamp <= toDateTime('{escaped_end}') + INTERVAL 1 HOUR "

        query = (
            "SELECT timestamp, event, distinct_id, properties "
            "FROM events "
            f"WHERE properties.$session_id = '{sanitized_session_id}' "
            f"AND event IN ({quoted_events}) "
            f"{time_bounds}"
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

        resp = await self._request_with_retry(
            "POST",
            f"{self.project_base_url}/query/",
            label=f"query_session_events({session_id})",
            timeout=max(self.timeout_seconds, 60.0),
            json=payload,
        )
        return _parse_hogql_results(resp.json())

    async def query_filtered_session_ids(
        self,
        filters: SessionDiscoveryFilters | None = None,
        date_from: str = "-7d",
        date_to: str | None = None,
        limit: int = 500,
        min_completed_age_hours: int = 0,
        exclude_session_ids: set[str] | None = None,
    ) -> list[str]:
        """Use HogQL to find completed, old-enough session IDs server-side.

        Pushes age/completion, content filters, and exclusion of already-processed
        sessions into a single ClickHouse query so the caller never needs to
        paginate the REST list endpoint.
        """
        conditions: list[str] = []

        date_from_clause = _date_from_to_hogql(date_from)
        if date_from_clause:
            conditions.append(f"start_time >= {date_from_clause}")
        if date_to:
            date_to_clause = _date_from_to_hogql(date_to)
            if date_to_clause:
                conditions.append(f"start_time <= {date_to_clause}")

        if filters:
            if filters.person_distinct_id:
                escaped = _escape_hogql(filters.person_distinct_id)
                conditions.append(f"distinct_id = '{escaped}'")
            if filters.visited_url:
                escaped = _escape_hogql_like(filters.visited_url)
                conditions.append(f"first_url LIKE '%{escaped}%'")
            if filters.min_duration_seconds and filters.min_duration_seconds > 0:
                conditions.append(
                    f"active_milliseconds / 1000 >= {int(filters.min_duration_seconds)}"
                )
            if filters.has_console_errors:
                conditions.append("console_error_count > 0")
            if filters.custom_event:
                escaped_event = _escape_hogql(filters.custom_event)
                conditions.append(
                    f"session_id IN ("
                    f"SELECT DISTINCT properties.$session_id "
                    f"FROM events "
                    f"WHERE event = '{escaped_event}' "
                    f"AND properties.$session_id IS NOT NULL"
                    f")"
                )
            if filters.person_property_filters:
                for ppf in filters.person_property_filters:
                    escaped_key = _validate_hogql_identifier(ppf.key)
                    escaped_val = _escape_hogql(ppf.value)
                    conditions.append(
                        f"distinct_id IN ("
                        f"SELECT distinct_id FROM raw_person_distinct_ids "
                        f"WHERE person_id IN ("
                        f"SELECT id FROM raw_persons "
                        f"WHERE properties.{escaped_key} = '{escaped_val}'"
                        f"))"
                    )

        if exclude_session_ids:
            _MAX_INLINE_EXCLUDES = 500
            exclude_list = list(exclude_session_ids)
            if len(exclude_list) <= _MAX_INLINE_EXCLUDES:
                quoted = ", ".join(f"'{_escape_hogql(sid)}'" for sid in exclude_list)
                conditions.append(f"session_id NOT IN ({quoted})")
            else:
                for chunk_start in range(0, len(exclude_list), _MAX_INLINE_EXCLUDES):
                    chunk = exclude_list[chunk_start : chunk_start + _MAX_INLINE_EXCLUDES]
                    quoted = ", ".join(f"'{_escape_hogql(sid)}'" for sid in chunk)
                    conditions.append(f"session_id NOT IN ({quoted})")

        if min_completed_age_hours > 0:
            conditions.append(
                f"end_time <= now() - INTERVAL {int(min_completed_age_hours)} HOUR"
            )

        where = " AND ".join(conditions) if conditions else "1=1"
        query = (
            f"SELECT session_id FROM ("
            f"SELECT session_id, max(end_time) AS latest_end "
            f"FROM session_replay_events "
            f"WHERE {where} "
            f"GROUP BY session_id"
            f") ORDER BY latest_end DESC "
            f"LIMIT {int(limit)}"
        )

        logger.info("query_filtered_session_ids: %s", query)

        payload = {
            "query": {
                "kind": "HogQLQuery",
                "query": query,
            },
            "name": "filtered_session_discovery",
        }

        resp = await self._request_with_retry(
            "POST",
            f"{self.project_base_url}/query/",
            label="query_filtered_session_ids",
            timeout=max(self.timeout_seconds, 60.0),
            json=payload,
        )
        data = resp.json()
        raw_results = data.get("results", [])
        session_ids: list[str] = []
        for row in raw_results:
            if isinstance(row, list) and row:
                session_ids.append(str(row[0]))
            elif isinstance(row, dict) and "session_id" in row:
                session_ids.append(str(row["session_id"]))
        logger.info(
            "query_filtered_session_ids: found %d matching sessions", len(session_ids),
        )
        return session_ids

    async def get_sharing(self, session_id: str) -> dict[str, Any]:
        resp = await self._request_with_retry(
            "GET",
            f"{self.project_base_url}/session_recordings/{session_id}/sharing/",
            label=f"get_sharing({session_id})",
        )
        return resp.json()

    async def patch_sharing(self, session_id: str, enabled: bool = True) -> dict[str, Any]:
        resp = await self._request_with_retry(
            "PATCH",
            f"{self.project_base_url}/session_recordings/{session_id}/sharing/",
            label=f"patch_sharing({session_id})",
            json={"enabled": enabled},
        )
        return resp.json()

    async def refresh_sharing(self, session_id: str) -> dict[str, Any]:
        resp = await self._request_with_retry(
            "POST",
            f"{self.project_base_url}/session_recordings/{session_id}/sharing/refresh/",
            label=f"refresh_sharing({session_id})",
            json={"enabled": True},
        )
        return resp.json()


_SAFE_IDENTIFIER_RE = re.compile(r"^[a-zA-Z_$][a-zA-Z0-9_.$]*$")


def _validate_hogql_identifier(name: str) -> str:
    """Validate that *name* is safe to interpolate as a HogQL property identifier."""
    if not _SAFE_IDENTIFIER_RE.match(name):
        raise ValueError(f"Unsafe HogQL identifier: {name!r}")
    return name


def _escape_hogql(value: str) -> str:
    """Escape a value for safe interpolation inside a single-quoted HogQL string literal."""
    return value.replace("\\", "\\\\").replace("'", "\\'")


def _escape_hogql_like(value: str) -> str:
    """Escape a value for use inside a HogQL LIKE pattern (literal match)."""
    return _escape_hogql(value).replace("%", "\\%").replace("_", "\\_")


def _date_from_to_hogql(date_from: str) -> str | None:
    """Convert a relative date string like '-7d' to a HogQL expression."""
    m = re.match(r"^-(\d+)([dhm])$", date_from.strip())
    if not m:
        return None
    amount, unit = int(m.group(1)), m.group(2)
    interval_map = {"d": "DAY", "h": "HOUR", "m": "MINUTE"}
    interval = interval_map.get(unit)
    if not interval:
        return None
    return f"now() - INTERVAL {amount} {interval}"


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
