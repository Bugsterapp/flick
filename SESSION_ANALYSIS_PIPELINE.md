# Session Replay Analysis Pipeline

High-level architecture of how Flick analyzes PostHog session replays to automatically detect UX bugs — without anyone watching a single replay.

---

## Pipeline Overview

```
┌─────────────┐     ┌──────────────┐     ┌───────────────┐     ┌──────────────┐
│   Trigger    │────▶│  Discovery   │────▶│  Per-Session   │────▶│  Persistence │
│  (API/Cron)  │     │  (Phase 0)   │     │  Processing    │     │  & Grouping  │
└─────────────┘     └──────────────┘     │  (Phases 1-3)  │     └──────────────┘
                                         └───────────────┘
```

Each session flows through 4 phases:

| Phase | Name | What Happens |
|-------|------|-------------|
| 0 | Discovery | Find candidate sessions from PostHog |
| 1 | Ingestion | Fetch rrweb blobs + query events |
| 2 | Video Analysis Pipeline | Extract signals → LLM epoch selection → record video clips → Gemini visual analysis |
| 3 | Issue Filtering & Persistence | LLM picks top 1-2 issues → deduplicate → persist to DB → notify |

---

## How It Gets Triggered

There are two execution modes:

### Production (Cloud Tasks)
```
POST /api/projects/{id}/analysis/start
  → Creates AnalysisRun in DB
  → Enqueues Cloud Task: /internal/discover-and-enqueue
    → Discovers N sessions
    → Enqueues 1 Cloud Task per session: /internal/process-session
      → Each task runs the full per-session pipeline independently
```

### Local Dev (BackgroundTasks)
```
POST /api/projects/{id}/analysis/start
  → Creates AnalysisRun in DB
  → Schedules process_replays() as a background task
    → Discovers sessions
    → Processes them in batches of 3 (asyncio.gather)
```

There is also a cron entry point (`POST /internal/discover-new-sessions`) that auto-discovers sessions for all projects on a schedule.

**Key files:**
- `backend/app/routers/analysis.py` — API endpoints
- `backend/app/routers/internal.py` — Cloud Tasks / cron endpoints
- `backend/app/services/cloud_tasks.py` — task enqueueing
- `backend/app/workers/replay_processor.py` — main orchestrator

---

## Phase 0: Session Discovery

**Goal:** Find sessions worth analyzing from PostHog.

```
PostHog API
  → HogQL query for session_ids (or REST pagination fallback)
  → Filter: duration ≥ 60s, completed, recent (last 45 days)
  → Exclude already-processed sessions (by SessionProcessingLog)
  → Return list[SessionRecordingMetadata]
```

- Supports explicit session ID selection (from the UI) or automatic discovery.
- `force_reprocess` flag bypasses the already-processed exclusion.
- Accepts optional filters (date range, URL patterns, custom events).

**Key file:** `backend/src/posthog_pipeline/ingestion/session_discovery.py`

---

## Phase 1: Ingestion

**Goal:** Fetch all raw data for a single session from PostHog.

Two data sources are fetched **in parallel** (`asyncio.gather`):

### 1a. Blob Ingestion (rrweb snapshots)
```
PostHog blob_v2 API
  → Fetch rrweb recording blobs (DOM snapshots + incremental mutations)
  → Decompress & parse into ParsedBlobEvent list
  → Run snapshot parity diagnostics (replayability check)
```

### 1b. Query Events (HogQL)
```
PostHog HogQL API
  → Query for: $pageview, $rageclick, $dead_click, $autocapture,
               $console_log, $exception, $web_vitals, custom events
  → Return structured event list with timestamps + properties
```

### Merge Strategy
- Query events are preferred as the primary `analyzer_events` (richer, typed).
- rrweb-derived events supplement with URL context (top 20 added).
- If query events fail, falls back to rrweb-derived events.
- `blob_events` (raw rrweb) are always kept — they're needed for video recording.

**Output:** `SessionIngestionResult` containing `blob_events`, `analyzer_events`, parity diagnostics.

**Key files:**
- `backend/src/posthog_pipeline/ingestion/orchestrator.py` — parallel fetch + merge
- `backend/src/posthog_pipeline/ingestion/blob_ingester.py` — rrweb blob fetching/parsing
- `backend/src/posthog_pipeline/ingestion/events_fetcher.py` — HogQL query

---

## Phase 2: V2 Video Analysis Pipeline

This is the core detection engine. It has 4 sub-steps.

### Step 2a: Stream Extraction

**Goal:** Parse raw rrweb blobs into structured signal streams.

```
blob_events (raw rrweb)
  → extract_console()      — console.log/warn/error entries
  → extract_network()      — XHR/fetch requests with status + duration
  → extract_navigation()   — URL changes / page transitions
  → extract_interactions() — clicks, inputs, scrolls
  → extract_dom_states()   — DOM snapshots at key moments
  → extract_errors()       — exception aggregation
  → build_node_registry()  — rrweb node ID → element mapping
  → extract_mutation_log() — DOM mutations over time
```

Falls back to query events for console/network if blobs contain none.
Network requests are filtered to stay within the rrweb timeline bounds (±60s tolerance).

**Output:** `SessionStreams` (all extracted signals in one object).

**Key file:** `backend/src/posthog_pipeline/extraction/pipeline.py`

---

### Step 2b: LLM Epoch Selection

**Goal:** Use an LLM to identify up to 3 suspicious moments in the session.

```
SessionStreams + analyzer_events
  → Build structured prompt:
      - Session metadata (duration, pages visited)
      - Event timeline (pageviews, rage clicks, dead clicks, exceptions, autocapture)
      - Console errors/warnings (from streams)
      - Network failures (4xx/5xx) and slow requests (>10s)
  → Send to Anthropic Claude (via llm_client.generate())
  → Parse JSON response → list[Epoch]
```

Each `Epoch` contains:
- `replay_timestamp_ms` — exact moment in the session
- `reason` — why this moment looks suspicious
- `suspected_issue` — what the LLM thinks might be wrong

**Signals the LLM looks for:**
- Rage clicks / dead clicks (user frustration)
- Erratic navigation (back-and-forth)
- Console errors near user interactions
- HTTP 4xx/5xx near user actions
- Flow abandonment
- Page reloads / unexpected redirects
- Form submission failures

If the LLM finds nothing suspicious → **pipeline exits early** (no video recording needed).

**Key file:** `backend/src/posthog_pipeline/verification/epoch_selector.py`

---

### Step 2c: Video Clip Recording

**Goal:** Render rrweb snapshots into actual video clips around the suspicious epochs.

Two paths depending on session length:

#### Short sessions (< 6 min)
```
blob_events
  → record_session_video() — single clip of the full session
  → All epoch contexts bundled into one clip
```

#### Long sessions (≥ 6 min)
```
epoch timestamps
  → _plan_clips() — plan ±3 min windows around each epoch
     → Merge overlapping windows (e.g. clip_1+clip_2)
  → record_session_clips() for each planned clip:
     → _prepare_events() — group by window_id, find FullSnapshot
     → _slice_events_for_clip() — extract events in time range + bootstrap
     → Playwright: inject rrweb-player, replay at 4x speed
     → Capture video output → WebM
  → convert_webm_to_mp4() (ffmpeg) → MP4 for Gemini
```

**How rrweb → video works:**
1. Slice the rrweb events to the clip's time window
2. Inject a `FullSnapshot` + `Meta` event to bootstrap the replay
3. Launch headless Playwright browser
4. Load `rrweb.umd.cjs.js` replayer with `speed: 4`
5. Record the browser viewport as it plays back the session
6. Output WebM → convert to MP4

**Key file:** `backend/src/posthog_pipeline/rendering/video_capture.py`

---

### Step 2d: Gemini Video Analysis

**Goal:** Have Gemini visually watch the video clips and identify UX issues.

```
For each clip (up to 3 in parallel):
  → Upload MP4 to Gemini File Upload API
  → Wait for processing (poll every 3s, max 120s)
  → Send to gemini-3-flash-preview with:
      - System prompt (UX analyst persona)
      - Epoch context (what to look for and when)
      - The video file
  → Parse JSON response → list[VideoIssue]
  → Delete uploaded file from Gemini
```

**What Gemini reports (issue types):**
- `error_state` — error messages, broken pages, 404s
- `dead_click` — clicks with no response
- `rage_click` — repeated frustrated clicking
- `slow_page` — infinite loading / spinners that don't resolve
- `form_abandonment` — forms that fail to submit or lose input
- `navigation_confusion` — unexpected redirects
- `broken_element` — broken layouts, missing elements
- `api_failure` — visible API errors
- `visual_glitch` — significant visual bugs
- `silent_failure` — interactions with no feedback

**What Gemini ignores:**
- Minor cosmetic issues
- Brief loading states (< 3s)
- Normal auth flows
- Expected empty states
- Standard form validation
- Momentary flickers

**Quantity rule:** At most 1 issue per clip (rarely 2). Returning 0 is the expected outcome for most clips.

**Timestamp conversion:** Video plays at 4x speed, so `video_timestamp_s × 4 × 1000 + clip_start_ms = replay_timestamp_ms`.

**Output:** Merged `list[VideoIssue]` across all clips.

**Key file:** `backend/src/posthog_pipeline/verification/video_analyzer.py`

---

### Step 2e: LLM Judge (Passthrough)

Currently a placeholder — issues pass through unchanged. Reserved for future validation/filtering.

**Key file:** `backend/src/posthog_pipeline/verification/llm_judge.py`

---

### Step 2f: Clip Upload

Video clips are uploaded to GCS (if configured) for later playback in the dashboard.
Each issue gets linked to its source clip via `video_clip_gcs_path`.

---

## Phase 3: Issue Filtering

**Goal:** Reduce noise — pick only the 1-2 most critical issues per session.

```
All issues from video analysis
  → If only 1 issue → keep it
  → If multiple → send to Anthropic Claude:
      - Simplified issue list (type, severity, title, description, evidence)
      - Ask: "select the most critical 1-2 issues"
  → Parse response → selected_indices
  → On LLM failure → fallback: pick highest-severity issue
```

**Key file:** `backend/src/posthog_pipeline/verification/issue_filter.py`

---

## Persistence & Deduplication

After all phases complete, each issue is persisted.

### Issue Creation

Two paths depending on project configuration:

```
if project.review_required:
  → Create PendingIssue (requires human approval)
  → Deduplicate by fingerprint within pending issues
else:
  → Create Issue directly
  → Upsert IssueGroup (deduplication)
```

### Fingerprinting

Each issue gets a deterministic fingerprint:

```python
fingerprint = sha256(f"{type}|{normalized_page}|{grouping_key}")[:16]
```

- `type`: issue type (e.g. `dead_click`, `error_state`)
- `normalized_page`: URL with UUIDs and long numbers replaced by `*`
- `grouping_key`: derived from affected element or LLM-provided key

### Issue Group Upsert

When the same fingerprint appears again:

```
Existing group found?
  YES → Update: last_seen, occurrence_count++, session_count++,
        add to affected_users, update sample_session_ids (keep last 10),
        auto-escalate severity
  NO  → Create new IssueGroup with initial values
```

**Auto-escalation thresholds:**
| Sessions | Minimum Severity |
|----------|-----------------|
| ≥ 50 | critical |
| ≥ 15 | high |
| ≥ 5 | medium |

### Context Enrichment

Each issue is enriched with console logs and network requests from around the bug moment:

```
bug_epoch_ms = session_start + replay_timestamp_ms
window = [bug_epoch_ms - 30s, bug_epoch_ms + 5s]

1. Try: entries within the time window
2. Fallback: nearest entries (within 2 min)
3. Fallback: entries before the bug
4. Fallback: all entries (capped at 100)
```

**Key files:**
- `backend/app/workers/replay_processor.py` — persistence orchestration
- `backend/app/services/issue_group_upsert.py` — dedup + grouping

---

## Post-Run

After all sessions in a run are processed:

1. Mark `AnalysisRun` as `completed`
2. Send Slack notifications (if configured):
   - Summary message (sessions processed, issues found)
   - Individual alerts for critical/high severity issues
3. Update progress tracking for the frontend

---

## AI Models Used

| Step | Model | Provider | Purpose |
|------|-------|----------|---------|
| Epoch Selection | Claude (Anthropic) | `llm_client.generate()` | Identify suspicious moments from structured data |
| Video Analysis | `gemini-3-flash-preview` | Google GenAI | Visually analyze video clips for UX issues |
| Issue Filtering | Claude (Anthropic) | `llm_client.generate()` | Pick top 1-2 issues per session |

All LLM calls are traced via Braintrust for observability.

---

## Full Per-Session Flow (Summary)

```
Session ID
  │
  ├─ 1. INGEST
  │    ├─ Fetch rrweb blobs (DOM snapshots)
  │    └─ Fetch query events (HogQL)
  │
  ├─ 2. EXTRACT SIGNALS
  │    └─ Parse blobs → console, network, navigation, interactions, DOM, errors
  │
  ├─ 3. EPOCH SELECTION (Claude)
  │    └─ "Where in this session should we look?" → up to 3 timestamps
  │
  ├─ 4. RECORD VIDEO CLIPS (Playwright + rrweb)
  │    └─ Render rrweb snapshots into MP4 clips around each epoch (±3 min, 4x speed)
  │
  ├─ 5. GEMINI VIDEO ANALYSIS
  │    └─ Upload clips → Gemini watches them → reports UX issues with timestamps
  │
  ├─ 6. FILTER (Claude)
  │    └─ Keep only the top 1-2 most critical issues
  │
  ├─ 7. ENRICH
  │    └─ Attach console logs + network requests from around the bug moment
  │
  └─ 8. PERSIST
       ├─ Compute fingerprint → deduplicate
       ├─ Create/update IssueGroup
       └─ Log to SessionProcessingLog
```
