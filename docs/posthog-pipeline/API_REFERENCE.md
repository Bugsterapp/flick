# PostHog Session Replay API Reference

## Authentication
```python
import httpx

headers = {"Authorization": f"Bearer {POSTHOG_API_KEY}"}
```

Minimum scopes for this pipeline:
- `session_recording:read` (list/get recordings + snapshots)
- `sharing_configuration:read` and `sharing_configuration:write` (if enabling share links)
- `query:read` (HogQL query endpoint)

## Base URLs
- US Cloud (private API): `https://us.posthog.com`
- EU Cloud (private API): `https://eu.posthog.com`

## Rate Limits (Important for Throughput Planning)
- Analytics endpoints (includes session recordings): **240/min**, **1,200/hr**
- Query endpoint (`/query/`): **2,400/hr** (+ query concurrency limits)
- Other private CRUD endpoints: **480/min**, **4,800/hr**

At ~5 API calls/session, replay ingestion is typically constrained by analytics endpoint limits (~48 sessions/min) and possibly by `/query/` cadence.

---

## Endpoints

### 1. List Session Recordings (Phase 0 discovery)
```
GET /api/environments/{environment_id}/session_recordings/
```
Alternative path style:
```
GET /api/projects/{project_id}/session_recordings/
```
Official query params: `limit` (max 100), `offset`

Note: `date_from` / `date_to` are not documented for this endpoint. Filter by `start_time` / `end_time` client-side after retrieval.

Response model (subset used by pipeline):
```python
from pydantic import BaseModel
from typing import Optional


class Person(BaseModel):
    id: int
    name: str
    distinct_ids: str | list[str]
    uuid: str


class SessionRecording(BaseModel):
    id: str                    # session_id used in downstream calls
    distinct_id: str
    recording_duration: float  # seconds
    active_seconds: float
    inactive_seconds: float
    start_time: str            # ISO 8601
    end_time: Optional[str]
    click_count: int
    keypress_count: int
    mouse_activity_count: int
    console_log_count: int
    console_warn_count: int
    console_error_count: int
    start_url: str
    activity_score: float      # 0-1
    snapshot_source: str       # e.g. "web", "mobile"
    ongoing: bool              # skip if True
    person: Person


class RecordingsListResponse(BaseModel):
    count: int
    next: Optional[str]
    previous: Optional[str]
    results: list[SessionRecording]
```

### 2. Get Single Recording
```
GET /api/environments/{environment_id}/session_recordings/{session_id}/
```
Returns one `SessionRecording`.

### 3. Get Snapshot Sources (Phase 1, Step 1)
```
GET /api/environments/{environment_id}/session_recordings/{session_id}/snapshots?blob_v2=true
```
Response:
```python
class BlobSource(BaseModel):
    source: str            # "blob_v2"
    start_timestamp: str   # ISO 8601
    end_timestamp: str
    blob_key: str          # "0", "1", ...


class SnapshotSourcesResponse(BaseModel):
    sources: list[BlobSource]
```

This sources-list response can change while recording is still in progress, so process only recordings older than 24h for immutable exports.

### 4. Fetch Blob Data (Phase 1, Step 2)
```
GET /api/environments/{environment_id}/session_recordings/{session_id}/snapshots?source=blob_v2&blob_key={key}&decompress=false
```
Batch multiple:
`?source=blob_v2&start_blob_key={first}&end_blob_key={last}`

- Max 20 keys per request (recommend <=10 to reduce timeout risk)
- `decompress=false` -> Snappy-compressed binary (faster transport)
- `decompress=true` (default) -> JSONL text

Example fetch:
```python
import snappy
import orjson


async def fetch_blob(
    client: httpx.AsyncClient,
    environment_id: str,
    session_id: str,
    blob_key: str,
) -> list[tuple[str, dict]]:
    """Fetch and parse a single blob into (window_id, rrweb_event)."""
    url = (
        f"{POSTHOG_HOST}/api/environments/{environment_id}"
        f"/session_recordings/{session_id}/snapshots"
    )
    params = {
        "source": "blob_v2",
        "blob_key": blob_key,
        "decompress": "false",
    }
    resp = await client.get(url, params=params)
    resp.raise_for_status()

    decompressed = snappy.decompress(resp.content)

    events = []
    for line in decompressed.split(b"\n"):
        if not line.strip():
            continue
        window_id, rrweb_event = orjson.loads(line)  # [windowId, event]
        events.append((window_id, rrweb_event))
    return events
```

### 5. Sharing API (for replay links)
Get sharing config:
```
GET /api/environments/{environment_id}/session_recordings/{session_id}/sharing/
```
Other documented sharing endpoints:
```
POST   /api/environments/{environment_id}/session_recordings/{session_id}/sharing/passwords/
DELETE /api/environments/{environment_id}/session_recordings/{session_id}/sharing/passwords/{password_id}/
POST   /api/environments/{environment_id}/session_recordings/{session_id}/sharing/refresh/
```
Enable sharing (documented in PostHog sharing guide):
```
PATCH /api/projects/{project_id}/session_recordings/{session_id}/sharing/
Body: { "enabled": true }
```

Embed URL pattern: `{POSTHOG_HOST}/embedded/{access_token}`
Replay deep-link pattern: `{POSTHOG_HOST}/project/{project_id}/replay/{session_id}?t={seconds}`

### 6. Events API (HogQL) - complementary metadata
```
POST /api/projects/{project_id}/query/
```
Body:
```python
payload = {
    "query": {
        "kind": "HogQLQuery",
        "query": (
            "SELECT timestamp, event, distinct_id, properties "
            "FROM events "
            f"WHERE properties.$session_id = '{session_id}' "
            "AND event IN ('$exception', '$pageview', '$pageleave') "
            "ORDER BY timestamp"
        ),
    },
    "name": "replay_session_events",
}

resp = await client.post(
    f"{POSTHOG_HOST}/api/projects/{project_id}/query/",
    json=payload,
)
resp.raise_for_status()
```
Returns structured rows under `results` (plus query metadata).