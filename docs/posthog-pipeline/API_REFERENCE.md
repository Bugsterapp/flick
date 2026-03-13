# PostHog Session Replay API Reference (Implemented)

This document reflects the endpoints and request patterns currently used by code in:
- `backend/src/posthog_pipeline/client/posthog_client.py`
- `backend/app/services/posthog_client.py`

## Authentication

```python
headers = {"Authorization": f"Bearer {POSTHOG_API_KEY}"}
```

Required capabilities:
- read session recordings and snapshots
- read query endpoint (`/query/`)
- read/write sharing config (if replay embedding is enabled)

## Base URLs
- US Cloud: `https://us.posthog.com`
- EU Cloud: `https://eu.posthog.com`

Code uses project-scoped paths:
`{POSTHOG_HOST}/api/projects/{project_id}/...`

---

## Trigger Entry (App API)

Current manual trigger:
```
POST /api/projects/{project_id}/analysis/start
```
This is the app backend endpoint that starts the Phase 0/1 retrieval worker.

Future trigger modes (`cron_batch`, `event_triggered`, `on_demand_selection`) are represented in discovery code but do not have dedicated endpoints yet.

---

## Phase 0: Session Discovery Endpoints

### 1) List session recordings
```
GET /api/projects/{project_id}/session_recordings/
```

Params used by implementation:
- `limit` (<=100)
- `offset`
- `date_from` (optional)
- `date_to` (optional)

Example:
```python
resp = await client.get(
    f"{POSTHOG_HOST}/api/projects/{project_id}/session_recordings/",
    headers=headers,
    params={"limit": 100, "offset": 0, "date_from": "-7d"},
)
```

Selection behavior in app code:
- only completed recordings (`ongoing == false`, `end_time` present)
- only recordings older than `min_completed_age_hours` (default 24h)
- no ranking/prioritization yet

### 2) Get single recording metadata
```
GET /api/projects/{project_id}/session_recordings/{session_id}/
```
Used for app-level compatibility and metadata retrieval.

---

## Phase 1: Session Ingestion Endpoints

### 3) Snapshot sources (blob_v2)
```
GET /api/projects/{project_id}/session_recordings/{session_id}/snapshots?blob_v2=true
```
Returns `sources[]` with `blob_key`.

### 4) Fetch one blob payload
```
GET /api/projects/{project_id}/session_recordings/{session_id}/snapshots?source=blob_v2&blob_key={blob_key}&decompress=false
```
- `decompress=false` is used by implementation.
- Response body is Snappy-compressed bytes.
- After decompressing, payload is JSONL where each line is `[windowId, rrwebEvent]`.

### 5) Fetch complementary event stream (HogQL)
```
POST /api/projects/{project_id}/query/
```

Implementation query shape:
```python
payload = {
    "query": {
        "kind": "HogQLQuery",
        "query": (
            "SELECT timestamp, event, distinct_id, properties "
            "FROM events "
            f"WHERE properties.$session_id = '{session_id}' "
            "AND event IN (...) "
            "ORDER BY timestamp"
        ),
    },
    "name": "phase0_phase1_session_events",
}
```

Event names currently requested:
- `$exception`
- `$pageview`
- `$pageleave`
- `$rageclick`
- `$dead_click`
- `$autocapture`
- `$web_vitals`
- `$network_request`
- `$performance_event`

---

## Sharing Endpoints (Replay Embed)

### 6) Get sharing state
```
GET /api/projects/{project_id}/session_recordings/{session_id}/sharing/
```

### 7) Refresh/create sharing token
```
POST /api/projects/{project_id}/session_recordings/{session_id}/sharing/refresh/
```

Embed URL format used by app:
```
{POSTHOG_HOST}/embedded/{access_token}
```

---

## Notes

- Discovery includes metadata fields needed for future prioritization (`console_error_count`, `recording_duration`, `start_url`, `activity_score`) but does not rank/filter by them yet.
- Ingestion currently prepares data for existing analyzer input contract and does not include rrweb replay reconstruction.