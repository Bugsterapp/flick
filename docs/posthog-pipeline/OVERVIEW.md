# PostHog Session Replay Retrieval Pipeline

## What This Is
The current implementation focuses on retrieval only:
- **Phase 0 (Session Discovery):** find candidate recordings to scan.
- **Phase 1 (Session Ingestion):** fetch blobs/events needed by downstream analysis.

Replay processing, classification, and detector logic are out of scope for this phase.

## Runtime Architecture (Current)

```
MANUAL UI TRIGGER (implemented now)
  POST /api/projects/{project_id}/analysis/start
  │
  ▼
FastAPI worker: app/workers/replay_processor.py
  │
  ├─ Phase 0: session_discovery.discover_sessions(...)
  │    └─ list recordings + completion/safety constraints
  │
  └─ Phase 1: ingestion.orchestrator.ingest_session_for_analysis(...)
       ├─ blob_ingester.ingest_session_blobs(...)
       │    └─ snapshots blob_v2 → snappy decompress → JSONL [windowId, rrwebEvent]
       └─ events_fetcher.fetch_session_events(...)
            └─ HogQL query events by $session_id
```

Future trigger modes are modeled in code but not activated yet:
- `cron_batch`
- `event_triggered`
- `on_demand_selection`

## Backend Structure (Current Source of Truth)

```
backend/
├── app/
│   ├── workers/
│   │   └── replay_processor.py          # Calls Phase 0/1 retrieval, then existing analyzer
│   └── services/
│       ├── posthog_client.py            # App-level wrapper; delegates retrieval calls
│       └── analyzer.py                  # Existing downstream analyzer contract
└── src/
    └── posthog_pipeline/
        ├── __init__.py
        ├── client/
        │   ├── __init__.py
        │   ├── posthog_client.py        # Low-level PostHog API client for retrieval
        │   └── types.py                 # Pydantic models for recordings/sources/query rows
        ├── ingestion/
        │   ├── __init__.py
        │   ├── session_discovery.py     # Phase 0 + trigger context abstraction
        │   ├── blob_ingester.py         # Phase 1 blob fetch/decompress/parse
        │   ├── events_fetcher.py        # Phase 1 HogQL event fetch
        │   └── orchestrator.py          # Combines blob + query events for analyzer input
        └── models/
            ├── __init__.py
            └── rrweb.py                 # Parsed blob line model
```

## Trigger Strategy

- **Implemented now:** manual UI/API trigger via analysis start endpoint.
- **Ready (interface only):**
  - `cron_batch` (date-window pulls)
  - `event_triggered` (webhook/poll criteria)
  - `on_demand_selection` (selected sessions/playlists)

No scheduler/webhook endpoint is implemented in this phase.

## Session Selection Rules (Current)

Discovery intentionally keeps filtering minimal:
- include only recordings with `ongoing == false`
- include only recordings with `end_time` set
- include recordings older than `min_completed_age_hours` (default: 24h)
- no ranking/prioritization logic yet

Metadata used for future prioritization is still passed through (`console_error_count`, `recording_duration`, `start_url`, `activity_score`, etc.).

## Key Dependencies
- `httpx` — PostHog API calls
- `python-snappy` — Snappy decompression for blob payloads
- `orjson` — JSONL line parsing for blobs
- `pydantic` — typed API contracts
- `asyncio` — parallel blob/query retrieval per session