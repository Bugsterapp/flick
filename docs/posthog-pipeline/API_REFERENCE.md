# PostHog Session Replay API Reference

## Authentication
```python
import httpx

headers = {"Authorization": f"Bearer {POSTHOG_API_KEY}"}
```
Key scope required: `session_recording:read`, `sharing_configuration:read/write`, `query:read`

## Base URLs
- US Cloud: `https://us.posthog.com`
- EU Cloud: `https://eu.posthog.com`

## Rate Limits
- Analytics endpoints (recordings, queries): **240/min**, **1,200/hr**
- CRUD endpoints: 480/min, 4,800/hr
- At ~5 API calls per session, you can process ~48 sessions/minute

---

## Endpoints

### 1. List Session Recordings
```
GET /api/environments/{env_id}/session_recordings/
```
Query params: `limit` (max 100), `offset`, `date_from`, `date_to` (ISO 8601)

Response model:
```python
from pydantic import BaseModel
from typing import Optional


class Person(BaseModel):
    id: int
    name: str
    distinct_ids: str
    uuid: str


class SessionRecording(BaseModel):
    id: str                    # session_id, use for all subsequent calls
    distinct_id: str
    recording_duration: float  # seconds
    active_seconds: float
    inactive_seconds: float
    start_time: str            # ISO 8601
    end_time: Optional[str]    # None if ongoing
    click_count: int
    keypress_count: int
    mouse_activity_count: int
    console_log_count: int
    console_warn_count: int
    console_error_count: int
    start_url: str
    activity_score: float      # 0-1, higher = more interaction
    snapshot_source: str       # "web" | "mobile"
    ongoing: bool              # True = still recording, skip these
    person: Person


class RecordingsListResponse(BaseModel):
    count: int
    next: Optional[str]        # pagination URL
    previous: Optional[str]
    results: list[SessionRecording]
```

### 2. Get Single Recording
```
GET /api/environments/{env_id}/session_recordings/{session_id}/
```
Returns: single `SessionRecording` object.

### 3. Get Snapshot Sources (Phase 1, Step 1)
```
GET /api/environments/{env_id}/session_recordings/{session_id}/snapshots?blob_v2=true
```
Response:
```python
class BlobSource(BaseModel):
    source: str            # "blob_v2"
    start_timestamp: str   # ISO 8601
    end_timestamp: str
    blob_key: str          # "0", "1", "2", etc.


class SnapshotSourcesResponse(BaseModel):
    sources: list[BlobSource]
```
**NOT idempotent** — sources list can change second to second.

### 4. Fetch Blob Data (Phase 1, Step 2)
```
GET /api/environments/{env_id}/session_recordings/{session_id}/snapshots?source=blob_v2&blob_key={key}&decompress=false
```
Batch multiple: `?source=blob_v2&start_blob_key={first}&end_blob_key={last}`
- Max 20 keys per request (recommend 10 to avoid timeouts)
- `decompress=false` → returns Snappy-compressed binary (much faster)
- `decompress=true` (default) → returns JSONL text

Example fetch:
```python
import snappy
import orjson


async def fetch_blob(
    client: httpx.AsyncClient,
    env_id: str,
    session_id: str,
    blob_key: str,
) -> list[tuple[str, dict]]:
    """Fetch and parse a single blob. Returns list of (window_id, event) tuples."""
    url = (
        f"{POSTHOG_HOST}/api/environments/{env_id}"
        f"/session_recordings/{session_id}/snapshots"
    )
    params = {
        "source": "blob_v2",
        "blob_key": blob_key,
        "decompress": "false",
    }
    resp = await client.get(url, params=params)
    resp.raise_for_status()

    # Snappy decompress
    decompressed = snappy.decompress(resp.content)

    # Parse JSONL
    events = []
    for line in decompressed.split(b"\n"):
        if not line.strip():
            continue
        parsed = orjson.loads(line)  # [window_id, rrweb_event]
        events.append((parsed[0], parsed[1]))
    return events
```

### 5. Sharing API (for replay deep-links)
Get sharing config:
```
GET /api/environments/{env_id}/session_recordings/{session_id}/sharing/
```
Enable sharing:
```
PATCH /api/environments/{env_id}/session_recordings/{session_id}/sharing/
Body: { "enabled": true }
→ Response: { "access_token": "string", "enabled": true, ... }
```
Embed URL: `https://app.posthog.com/embedded/{access_token}`
Deep link: `https://us.posthog.com/project/{project_id}/replay/{session_id}?t={seconds}`

### 6. Events API (HogQL) — Complementary Data
```
POST /api/environments/{env_id}/query/
```
Body:
```python
payload = {
    "kind": "HogQLQuery",
    "query": (
        f"SELECT * FROM events "
        f"WHERE $session_id = '{session_id}' "
        f"AND event IN ('$exception', '$pageview', '$pageleave') "
        f"ORDER BY timestamp"
    ),
}
resp = await client.post(f"{POSTHOG_HOST}/api/environments/{env_id}/query/", json=payload)
```
Returns structured event data with properties, timestamps, person info.

### 7. Error Tracking (cross-reference)
```
GET /api/environments/{env_id}/error_tracking/issues/
```
Use to check if a detected bug already exists as a tracked error. Avoid duplicate noise.