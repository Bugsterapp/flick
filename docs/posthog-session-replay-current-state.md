# Current State: PostHog Session Replay Pipeline

_Last verified from code on 2026-03-13._

This document describes the current implementation of the PostHog replay processing pipeline: trigger path, PostHog APIs called, and data shape transitions at each stage.

## Trigger and Entry Point

Current trigger is manual from the dashboard UI:

- Frontend calls `POST /api/projects/{project_id}/analysis/start`
- Backend endpoint `backend/app/routers/analysis.py` creates an `analysis_runs` row and starts `process_replays(...)` in a background task

## Step-by-Step Pipeline

### 0) Run initialization

Before:

```json
{ "session_count": 10 }
```

After:

- `analysis_runs` created with `status=running`
- in-memory progress initialized to `queued`
- background worker starts

### 1) Phase 0 discovery

Code:

- `backend/app/workers/replay_processor.py`
- `backend/src/posthog_pipeline/ingestion/session_discovery.py`

Before:

- `SessionDiscoveryContext(trigger_mode="manual_ui", session_limit, date_from="-7d")`

Process:

- paginates through session recordings
- keeps only completed sessions (`ongoing=false`, `end_time` present)
- keeps sessions older than `min_completed_age_hours` (currently 2h default in code)

After:

- `list[SessionRecordingMetadata]`, sorted by latest finished first and truncated to session limit

### 2) Phase 1 ingestion (per session)

Code:

- `backend/src/posthog_pipeline/ingestion/orchestrator.py`
- `backend/src/posthog_pipeline/ingestion/blob_ingester.py`
- `backend/src/posthog_pipeline/ingestion/events_fetcher.py`

Before:

- one `SessionRecordingMetadata`

Process:

- fetches snapshot sources (`blob_v2`)
- downloads each blob payload and Snappy-decompresses it
- parses JSONL lines of `[windowId, rrwebEvent]`
- in parallel runs HogQL query for session event stream
- builds analyzer event payload:
  - prefers query events
  - falls back to rrweb-derived pageview events if query events are empty
  - appends a small rrweb meta sample for URL context when both exist

After:

- `SessionIngestionResult(recording, blob_events_count, analyzer_events)`

### 3) Sharing token + replay URL

Code:

- `backend/app/services/posthog_client.py`

Before:

- `session_id`

Process:

- checks `/sharing/`
- if not enabled, refreshes token via `/sharing/refresh/`

After:

- `embed_token` (if available)
- `replay_url` in format `{posthog_host}/embedded/{access_token}`

### 4) AI analysis

Code:

- `backend/app/services/analyzer.py`

Before:

- `session_id`
- `recording_data`
- `events`

Process:

- formats event timeline, console errors, network failures, frustration signals
- sends prompt to Anthropic model
- parses strict JSON response

After:

- `detected_issues: list[dict]` with `type`, `severity`, `title`, `description`, `affected_element`, `user_journey`, `technical_details`

### 5) Persist findings

Code:

- `backend/app/workers/replay_processor.py`
- `backend/app/models/issue.py`

Before:

- AI issues + ingestion metadata + replay URL/token

After:

- one `issues` row per detected issue, including:
  - issue fields (`type`, `severity`, `title`, etc.)
  - `technical_details` (raw analysis, extracted console/network failures, blob event count)
  - `session_metadata` (duration, timestamps, click counts, person label, start URL, activity score)
  - replay fields (`replay_url`, `replay_embed_token`)

### 6) Completion and optional notifications

- marks run `completed` (or `failed` on exception)
- writes final run counters (`sessions_processed`, `issues_found`)
- sends Slack notifications when Slack integration has `auto_notify=true` and webhook configured

## PostHog APIs Currently Called

Project-scoped base: `{POSTHOG_HOST}/api/projects/{project_id}`

Discovery:

1. `GET /session_recordings/`

Ingestion:

2. `GET /session_recordings/{session_id}/snapshots?blob_v2=true`
3. `GET /session_recordings/{session_id}/snapshots?source=blob_v2&blob_key={blob_key}&decompress=false`
4. `POST /query/` (HogQL by `properties.$session_id`)

Sharing:

5. `GET /session_recordings/{session_id}/sharing/`
6. `POST /session_recordings/{session_id}/sharing/refresh/`

Project setup validation:

7. `GET /session_recordings/?limit=1`

## Data Shape Snapshots

### Discovery output (`SessionRecordingMetadata`)

```json
{
  "id": "0194...",
  "recording_duration": 185.2,
  "start_time": "2026-03-12T10:00:00Z",
  "end_time": "2026-03-12T10:03:05Z",
  "click_count": 34,
  "keypress_count": 2,
  "console_error_count": 1,
  "start_url": "https://app.example.com/dashboard",
  "activity_score": 0.72,
  "ongoing": false
}
```

### Normalized query event (`analyzer_events` shape)

```json
{
  "timestamp": "2026-03-12T10:01:12.123Z",
  "event": "$pageview",
  "distinct_id": "user_123",
  "properties": {
    "$current_url": "https://app.example.com/settings"
  }
}
```

### rrweb fallback mapping

Raw line after decompression:

```json
["window-abc", {"type":4, "timestamp":1715000000000, "data":{"href":"https://app.example.com"}}]
```

Mapped analyzer event:

```json
{
  "timestamp": 1715000000000,
  "event": "$pageview",
  "properties": {
    "$current_url": "https://app.example.com",
    "$window_id": "window-abc",
    "$source": "rrweb_meta"
  }
}
```

### AI issue output shape

```json
{
  "type": "dead_click",
  "severity": "high",
  "title": "Dead click on Save button",
  "description": "User repeatedly clicked save but no response occurred.",
  "affected_element": "button.save",
  "user_journey": ["Opened settings", "Clicked save repeatedly"],
  "technical_details": "No matching network request fired after clicks."
}
```

## Current Status Notes

- Trigger modes `cron_batch`, `event_triggered`, `on_demand_selection` exist in code but are not wired to active jobs/endpoints yet.
- Backend start endpoint currently caps requested sessions at 10.
- Point 4 from prior review is now fixed: replay retrieval client in `process_replays` now correctly uses `ProjectCredential.posthog_api_key` (not `Project`).
