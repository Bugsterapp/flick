# Custom Event Analysis

Custom Event Analysis lets you investigate what happens in your app around a specific PostHog event (e.g. `paid_onboarding_started`, `checkout_completed`). Instead of scanning for heuristic signals, it captures before/after screenshots around the event and sends them to an LLM to check whether a given behavior is happening correctly.

## How it works

```
┌─────────────────────────────────────────────────────────┐
│                   Frontend (Dashboard)                   │
│                                                         │
│  1. User opens "Investigate Event" modal                │
│  2. Selects event name from PostHog dropdown            │
│  3. Optionally describes "What to look for"             │
│  4. Sets number of sessions to analyze                  │
│  5. Clicks "Start Investigation"                        │
└──────────────────────┬──────────────────────────────────┘
                       │ POST /api/projects/{id}/analysis/start
                       │ { custom_event, investigation_context, session_count }
                       ▼
┌─────────────────────────────────────────────────────────┐
│                   Backend (Analysis Router)              │
│                                                         │
│  Sets detection_mode = "event_centric"                  │
│  Discovers sessions that contain the custom event       │
│  via HogQL subquery on PostHog                          │
└──────────────────────┬──────────────────────────────────┘
                       │ Background task per session
                       ▼
┌─────────────────────────────────────────────────────────┐
│              Pipeline (replay_processor.py)              │
│                                                         │
│  Phase 1: Ingest session replay (rrweb DOM snapshots)   │
│  Phase 2: Capture screenshots around the event          │
│  Phase 3: LLM analyzes before/after screenshots         │
│                                                         │
│  (Phases 2-3 of signal-guided mode are SKIPPED —        │
│   no stream extraction, no heuristic detectors,         │
│   no clustering)                                        │
└─────────────────────────────────────────────────────────┘
```

## Pipeline phases (event-centric mode)

### Phase 1 — Session ingestion

The pipeline ingests the session replay from PostHog. This downloads rrweb DOM snapshot blobs and PostHog query events. Sessions shorter than 30 seconds are skipped.

**Files:** `backend/app/workers/replay_processor.py` (lines 927–994)

### Event timestamp resolution

A HogQL query fetches all occurrences of the custom event within the session. The first occurrence's timestamp is used as the anchor point. If the event is not found in the session, the session is skipped.

**File:** `backend/app/workers/replay_processor.py` (lines 1049–1086)

### Phase 2 — Screenshot capture

The rrweb replay is rendered in a headless browser (Playwright) at 11 fixed offsets around the event timestamp:

| Offset | Label |
|--------|-------|
| -10s | T-10s |
| -8s | T-8s |
| -6s | T-6s |
| -4s | T-4s |
| -2s | T-2s |
| 0s | T+0s_EVENT |
| +2s | T+2s |
| +4s | T+4s |
| +6s | T+6s |
| +8s | T+8s |
| +10s | T+10s |

Each offset is clamped to the session bounds. All 11 screenshots are sent to the LLM without deduplication.

**File:** `backend/src/posthog_pipeline/rendering/frame_capture.py` (`capture_event_frames`, `_EVENT_FRAME_OFFSETS_MS`)

### Phase 3 — LLM analysis

The `analyze_event_impact` function sends all screenshots plus contextual information to the LLM:

- **Screenshots**: all 11 frames in chronological order
- **Event properties**: the PostHog properties attached to the event
- **Events timeline**: PostHog events within ±60 seconds of the target event
- **Console errors**: any `console.error` calls in the window
- **Network failures**: failed HTTP requests in the window
- **Investigation context**: the user-provided "What to look for" text
- **Product context**: project-level product description (if configured)

The LLM returns structured JSON with any issues found, including severity, description, and affected elements.

**File:** `backend/src/posthog_pipeline/verification/unified_analyzer.py` (`analyze_event_impact`)

### Issue persistence

LLM-reported issues are converted to issue dicts, deduplicated by fingerprint, and saved as pending issues (or auto-approved issues depending on project settings). Each issue includes a link to the exact moment in the PostHog replay.

## Key differences from signal-guided mode

| Aspect | Signal-guided | Event-centric |
|--------|--------------|---------------|
| Session selection | Recent sessions, optionally filtered | Only sessions containing the custom event |
| Stream extraction | Yes (Phase 2) | Skipped |
| Heuristic detectors | Yes (Phase 3) — 68K+ findings typical | Skipped |
| Clustering | Yes — groups findings into clusters | None |
| Screenshot strategy | Around cluster center-of-gravity | Fixed 2s intervals around event |
| LLM prompt | Cluster-scoped with signal context | Event-scoped with investigation context |
| Detection source | `unified` | `event_centric` |

## Debug screenshots

When `SAVE_DEBUG_FRAMES=true` is set (in `.env`), all screenshots and the full LLM prompt are saved to:

```
backend/debug_frames/{session_id}/
├── cluster_0_frame_0.png    # T-10s
├── cluster_0_frame_1.png    # T-8s
├── ...
├── cluster_0_frame_10.png   # T+10s
└── cluster_0_prompt.txt     # Full system + user prompt sent to LLM
```

## API

### Fetch available custom events

```
GET /api/projects/{project_id}/posthog/event-definitions?limit=50&search=paid
```

Returns custom events from PostHog sorted by most recently seen, powered by a HogQL query. Used by the frontend dropdown in the Investigate Event modal.

### Start an investigation

```
POST /api/projects/{project_id}/analysis/start
{
  "custom_event": "paid_onboarding_started",
  "investigation_context": "Check if credit balance updates after purchase",
  "session_count": 5
}
```

When `custom_event` is provided, `detection_mode` is automatically set to `event_centric`.

## File reference

| File | Role |
|------|------|
| `frontend/src/app/dashboard/page.tsx` | Investigate Event modal UI with event dropdown |
| `frontend/src/lib/api.ts` | `projects.getPostHogEventDefinitions` + `analysis.startEventInvestigation` |
| `backend/app/routers/analysis.py` | `/analysis/start` endpoint, sets `detection_mode` |
| `backend/app/routers/projects.py` | `/posthog/event-definitions` endpoint |
| `backend/app/services/posthog_client.py` | `get_event_definitions` via HogQL query |
| `backend/app/workers/replay_processor.py` | Pipeline orchestration, event-centric branch |
| `backend/src/posthog_pipeline/rendering/frame_capture.py` | `capture_event_frames`, screenshot offsets |
| `backend/src/posthog_pipeline/verification/unified_analyzer.py` | `analyze_event_impact`, LLM interaction |
