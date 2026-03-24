# Event Summary Pipeline

Automated session analysis pipeline that summarizes PostHog sessions using LLMs, validates blocking errors with video, and extracts cross-session patterns. **Completely separate** from the video-centric pipeline documented in `SESSION_ANALYSIS_PIPELINE.md`.

---

## Why a Second Pipeline?

The original pipeline (video-centric) works per-session: ingest rrweb blobs → extract signals → LLM epoch selection → record video clips → Gemini visual analysis → filter → persist individual issues. It's powerful but expensive — every session requires rendering video and multiple LLM calls.

The event summary pipeline takes a different approach inspired by PostHog's own research:

1. **Events first, video second.** Analyze the event stream to understand what happened, only generate video when you need to verify something specific.
2. **Cross-session patterns.** Instead of reporting isolated issues, aggregate across sessions to find *recurring* problems that affect multiple users.
3. **Lower cost per session.** A single Gemini Flash call per session (no video rendering unless blocking exceptions are found).

The two pipelines coexist — they use different tables, different endpoints, and different frontend pages.

---

## Architecture

```
PostHog Sessions
       │
       ▼
 [0] Discovery ─── exclude already-processed sessions
       │
       ▼  (batches of 5, concurrent)
 [1] Preprocess ── noise filter, URL aliasing, CSV serialization
       │
       ▼
 [2] Summarize ─── Gemini Flash → structured JSON (segments, actions, outcome)
       │
       ▼  (only if blocking exceptions found)
 [3] Video Validation ── Playwright clip → Gemini multimodal → confirm/downgrade
       │
       ▼  persist batch to DB
       │
       ▼  (only if ≥5 successful sessions)
 [4] Pattern Extraction ── chunk → extract → merge → assign examples
       │
       ▼
 [5] Persist PatternReport + complete AnalysisRun
```

---

## Inventory of Changes

### New Files (16)

| Layer | File | Purpose |
|-------|------|---------|
| Pipeline Core | `backend/src/posthog_pipeline/summarization/__init__.py` | Package init |
| Pipeline Core | `backend/src/posthog_pipeline/summarization/constants.py` | All tunable constants |
| Pipeline Core | `backend/src/posthog_pipeline/summarization/summary_models.py` | Pydantic models for the entire pipeline |
| Pipeline Core | `backend/src/posthog_pipeline/summarization/event_preprocessor.py` | Noise filter, aliasing, dedup, CSV serialization |
| Pipeline Core | `backend/src/posthog_pipeline/summarization/session_summarizer.py` | Per-session LLM summarization with anti-hallucination |
| Pipeline Core | `backend/src/posthog_pipeline/summarization/video_validator.py` | Multimodal validation of blocking exceptions |
| Pipeline Core | `backend/src/posthog_pipeline/summarization/pattern_extractor.py` | 4-phase cross-session pattern extraction |
| Pipeline Core | `backend/src/posthog_pipeline/summarization/PIPELINE.md` | Internal pipeline documentation |
| Worker | `backend/app/workers/event_summary_pipeline.py` | Main orchestrator (entry point) |
| Models | `backend/app/models/event_session_summary.py` | SQLAlchemy model for summaries |
| Models | `backend/app/models/session_pattern_report.py` | SQLAlchemy model for pattern reports |
| Router | `backend/app/routers/event_analysis.py` | 8 REST endpoints |
| DB Migration | `db/supabase/migrations/022_...summaries_and_pattern_reports.sql` | Tables + indexes + RLS |
| Frontend | `frontend/src/app/dashboard/patterns/page.tsx` | Pattern reports list + detail |
| Frontend | `frontend/src/app/dashboard/patterns/[reportId]/session/[sessionId]/page.tsx` | Session detail with embedded replay |

### Modified Files (5)

| File | Change |
|------|--------|
| `backend/app/main.py` | Register `event_analysis` router |
| `backend/app/services/llm_client.py` | Export `start_span` with noop fallback; wrap `generate` and `generate_with_images` in spans |
| `frontend/src/lib/api.ts` | New `eventAnalysis` namespace with 8 API functions |
| `frontend/src/app/dashboard/layout.tsx` | "Patterns" link in sidebar (admin-only, `Network` icon) |
| `db/init.sql` | `event_session_summaries` and `session_pattern_reports` tables + indexes + RLS |

---

## Phase 0: Session Discovery

**File:** `backend/app/workers/event_summary_pipeline.py` → `_discover()`

Queries PostHog for eligible sessions. Excludes sessions that already have a summary in `event_session_summaries` (unless `force_reprocess=True`).

Two modes:

- **Manual selection:** explicit list of `session_ids` → `DiscoveryTriggerMode.ON_DEMAND_SELECTION`, lookback `-30d`
- **Auto-discovery:** `build_manual_ui_context()` with optional filters, lookback `-45d`

Filters supported:

| Filter | Type | Description |
|--------|------|-------------|
| `person_distinct_id` | `str` | Specific PostHog user |
| `visited_url` | `str` | URL pattern |
| `min_duration_seconds` | `int` | Minimum session length |
| `has_console_errors` | `bool` | Only sessions with console errors |

---

## Phase 1: Preprocessing

**File:** `backend/src/posthog_pipeline/summarization/event_preprocessor.py`

Transforms raw PostHog events into a token-efficient format for the LLM.

### Noise Filtering

| Filter | Reason |
|--------|--------|
| Events in first/last 5s of replay | Replay bootstrap noise |
| `$feature_flag_called` | High volume, no user intent signal |
| Non-API JS exceptions | Frontend noise that rarely affects users |
| Contextless generic events | No text, href, or element IDs — nothing for the LLM to work with |

The exception filter is the most nuanced. It uses a regex to detect API-related signals:

```
.*(api|http|fetch|request|post|put|delete|response|xhr|ajax|
graphql|socket|websocket|auth|token|login).*
```

Exceptions are **kept** only if the function names, sources, or values match this pattern. Everything else is dropped — this prevents the LLM from panicking over harmless frontend errors (e.g. Monaco editor internal exceptions).

### Token Optimization

- **URL aliasing** — repeated URLs replaced with `url_1`, `url_2`, etc. A reverse mapping is passed alongside the CSV so the LLM can dereference.
- **Window aliasing** — same concept for `$window_id` → `window_1`, `window_2`.
- **Sliding-window dedup** — deterministic SHA-256 hash of event content; duplicates within a 2-second window are dropped (catches cross-window duplicate events from PostHog).
- **CSV format** — events serialized as CSV, not JSON. PostHog found CSV yields better LLM quality per input token.

### CSV Schema (13 columns)

```
event_id, event_index, event, timestamp, elements_chain_href,
elements_chain_texts, elements_chain_elements, $window_id,
$current_url, $event_type, $elements_chain_ids,
$exception_types, $exception_values
```

### Output

`PreprocessedSession` containing:

| Field | Type | Description |
|-------|------|-------------|
| `session_id` | `str` | PostHog session ID |
| `events_csv` | `str` | Full CSV string with header |
| `url_mapping` | `dict[str, str]` | `url_1` → `https://app.example.com/dashboard` |
| `window_mapping` | `dict[str, str]` | `window_1` → actual `$window_id` |
| `event_ids_mapping` | `dict[str, str]` | 8-char event ID → full UUID hash |
| `event_id_to_timestamp_ms` | `dict[str, int]` | event ID → absolute epoch ms |
| `event_count` | `int` | Events after filtering |
| `metadata` | `dict` | Duration, start_time, click_count, etc. |

---

## Phase 2: Single-Session Summarization

**File:** `backend/src/posthog_pipeline/summarization/session_summarizer.py`

Sends the **entire** preprocessed session in a single Gemini Flash call. No session splitting — dividing into parallel segments destroys narrative coherence.

### LLM Instructions

The LLM is positioned as an "expert analyst of web application user behaviour" and asked to:

1. **Segment the session** into chronological phases (good: "Logged into application", bad: "Page loading")
2. **Identify key actions** per segment (max 5) with exception/confusion/abandonment flags
3. **Determine segment outcomes** — success/failure + 1-sentence summary
4. **Assess session outcome** — overall success/failure + description

### Output Structure

```json
{
  "segments": [
    {
      "index": 0,
      "name": "Logged into application",
      "start_event_id": "abcd1234",
      "end_event_id": "efgh5678",
      "key_actions": [
        {
          "event_id": "abcd1234",
          "description": "Clicked login button",
          "exception": null,
          "confusion": false,
          "abandonment": false
        }
      ]
    }
  ],
  "segment_outcomes": [
    { "segment_index": 0, "success": true, "summary": "User logged in successfully" }
  ],
  "session_outcome": {
    "success": true,
    "description": "User completed their primary goal"
  }
}
```

### Key Action Flags

| Flag | Values | Evidence Required |
|------|--------|-------------------|
| `exception` | `null`, `"blocking"`, `"non-blocking"` | Explicit `$exception_types`/`$exception_values` or error text in elements |
| `confusion` | `true`/`false` | Navigation loops, rapid identical submissions, rageclicks, deadclicks |
| `abandonment` | `true`/`false` | Form abandoned after typing, conversion flow exited midway |

### Anti-Hallucination

After parsing, the pipeline validates that referenced `event_id`s actually exist in the input. If more than 15% are hallucinated, it retries (up to 2 times). This prevents the LLM from inventing events that didn't happen.

```
attempt 1: parse + validate → 20% invalid IDs → retry
attempt 2: parse + validate → 8% invalid IDs → accept
```

If all 3 attempts fail, an empty summary is returned (the session is counted as failed but doesn't crash the pipeline).

---

## Phase 3: Video Validation (Optional)

**File:** `backend/src/posthog_pipeline/summarization/video_validator.py`

Gated behind `EVENT_PIPELINE_VIDEO_VALIDATION_ENABLED` (env var, default `true`). Only triggers when the summary contains `exception: "blocking"`.

### Process

1. Find all `key_actions` with `exception = blocking`
2. Resolve the real timestamp from `event_id_to_timestamp_ms`
3. Fetch rrweb blob snapshots from PostHog
4. Generate a ~12s video clip around the error moment using Playwright + rrweb replay at 8x speed
5. Send the clip to Gemini Flash multimodal: *"Did this error actually block the user?"*
6. If Gemini says NO → downgrade from `blocking` to `non-blocking`

### Why Validate with Video?

Event data can lie. A `TypeError` in console looks critical, but if a retry succeeded in 200ms, the user never noticed. Video shows what the user actually experienced.

The insight: events explain *why* (HTTP 500, cached stale data). Video confirms *if* the user was actually affected. Neither alone is sufficient.

### Validation Output

```json
{
  "actually_blocking": true,
  "explanation": "User saw a full-page error modal and could not dismiss it"
}
```

### Configuration

| Constant | Default | Description |
|----------|---------|-------------|
| `VIDEO_VALIDATION_MODEL` | `gemini-3-flash-preview` | Multimodal model for clip analysis |
| `SECONDS_BEFORE_EVENT_FOR_VALIDATION_VIDEO` | 7 | Seconds of context before the error |
| `VALIDATION_VIDEO_DURATION_S` | 12 | Total clip duration |
| `VALIDATION_VIDEO_PLAYBACK_SPEED` | 8 | rrweb replay speed multiplier |

---

## Phase 4: Cross-Session Pattern Extraction

**File:** `backend/src/posthog_pipeline/summarization/pattern_extractor.py`

Only runs when ≥5 sessions were successfully summarized. Implements a 4-phase chunked pipeline.

### Phase B: Extract Patterns from Chunks

- Groups session summaries into chunks that fit within ~150K tokens
- Each chunk is sent to **Gemini Pro** to extract recurring patterns
- Patterns must appear in 2+ sessions
- Max 15 patterns per chunk
- **Failure threshold:** if >25% of chunks fail, the phase aborts

### Phase C: Merge Patterns Across Chunks

- If multiple chunks produced patterns, a single LLM call merges and deduplicates them
- Keeps the best description and highest severity for duplicates
- Max 15 patterns after merge

### Phase D: Assign Session Examples to Patterns

- Iterates over session summaries in chunks of 10
- For each pattern, finds concrete events that match
- **1 example maximum per session per pattern** — prevents a single rage-clicking user from inflating occurrence counts
- **Failure threshold:** warns if >25% of assignment chunks fail

### Output

```json
{
  "patterns": [
    {
      "pattern_id": "p1",
      "name": "Checkout payment form timeout",
      "description": "Users experience a 10+ second hang...",
      "severity": "critical",
      "pattern_type": "performance",
      "affected_session_count": 8,
      "total_example_count": 8,
      "examples": [
        {
          "session_id": "...",
          "event_id": "abcd1234",
          "description": "Payment form hung for 15 seconds",
          "timestamp": "2025-03-20T14:32:00Z",
          "current_url": "/checkout/payment",
          "replay_url": "https://us.posthog.com/replay/..."
        }
      ]
    }
  ],
  "sessions_analyzed": 25,
  "sessions_succeeded": 23
}
```

### Pattern Severity Levels

| Severity | Meaning |
|----------|---------|
| `critical` | Blocks the user's primary goal |
| `warning` | Degraded experience but user can continue |
| `info` | Minor issue worth noting |

### Pattern Types

| Type | Example |
|------|---------|
| `exception` | Unhandled API errors visible to users |
| `confusion` | Users navigating in circles on settings page |
| `abandonment` | Cart abandoned after payment form error |
| `performance` | 10+ second hang on checkout |

---

## Phase 5: Persistence

| Table | What Gets Stored |
|-------|-----------------|
| `event_session_summaries` | One row per session — structured summary JSON, model used, video_validated flag, replay URL, session metadata. Upserted by `(project_id, session_id)`. |
| `session_pattern_reports` | One row per pipeline run — merged patterns with examples, session count stats. |
| `analysis_runs` | Updated with `status=completed`, `sessions_processed`, `issues_found`, `completed_at`. |

---

## Database Schema

### Table: `event_session_summaries`

```sql
CREATE TABLE event_session_summaries (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    run_id UUID REFERENCES analysis_runs(id) ON DELETE SET NULL,
    session_id VARCHAR(255) NOT NULL,
    summary JSONB NOT NULL,
    url_mapping JSONB,
    event_ids_mapping JSONB,
    model_used VARCHAR(100),
    video_validated BOOLEAN NOT NULL DEFAULT false,
    event_count INT NOT NULL DEFAULT 0,
    session_metadata JSONB,
    replay_url TEXT,
    replay_embed_token VARCHAR(255),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    UNIQUE(project_id, session_id)
);
```

Indexes: `project_id`, `session_id`, `run_id`

### Table: `session_pattern_reports`

```sql
CREATE TABLE session_pattern_reports (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    run_id UUID REFERENCES analysis_runs(id) ON DELETE SET NULL,
    title VARCHAR(500) NOT NULL DEFAULT 'Pattern Report',
    session_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    patterns JSONB NOT NULL,
    sessions_analyzed INT NOT NULL DEFAULT 0,
    sessions_succeeded INT NOT NULL DEFAULT 0,
    model_used VARCHAR(100),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);
```

Indexes: `project_id`, `run_id`

Both tables have **Row Level Security** using `has_project_access(project_id)`.

---

## API Endpoints

**File:** `backend/app/routers/event_analysis.py`

Prefix: `/api/projects/{project_id}/event-analysis`

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `POST` | `/start` | Admin | Trigger a new pipeline run. Creates `AnalysisRun` and launches `run_event_summary_pipeline` as a background task. |
| `GET` | `/runs` | Auth | List the 10 most recent runs. |
| `GET` | `/runs/{run_id}` | Auth | Run status + progress (current phase, message). |
| `GET` | `/summaries` | Auth | List session summaries (max 100, default 50). |
| `GET` | `/summaries/{session_id}` | Auth | Single summary by session_id. |
| `POST` | `/summaries/{session_id}/enable-replay-embed` | Auth | Enable PostHog sharing for the session and store the embed token. |
| `GET` | `/patterns` | Auth | List pattern reports (max 20). |
| `GET` | `/patterns/{report_id}` | Auth | Single pattern report. |

### Start Request

```json
{
  "session_count": 25,
  "force_reprocess": false,
  "session_ids": ["abc123", "def456"],
  "filters": {
    "person_distinct_id": "user@example.com",
    "visited_url": "/checkout",
    "min_duration_seconds": 30,
    "has_console_errors": true
  }
}
```

### Run Response (with progress)

```json
{
  "id": "...",
  "status": "running",
  "sessions_total": 25,
  "sessions_processed": 12,
  "issues_found": 3,
  "started_at": "2026-03-23T...",
  "completed_at": null,
  "current_phase": "event_summarisation_and_validation",
  "phase_message": "Summarising & validating sessions 11-15/25"
}
```

---

## Frontend

### Patterns List (`/dashboard/patterns`)

**File:** `frontend/src/app/dashboard/patterns/page.tsx`

- Lists all pattern reports for the project
- Each card shows: title, date, sessions analyzed/succeeded, pattern count, critical count
- Click navigates to the report detail view
- Detail view shows each pattern as an expandable card with severity badge, type, and affected session count
- Each pattern expands to show examples with links to individual sessions
- Paginated examples (3 per page, "Show more" button)

### Session Detail (`/dashboard/patterns/[reportId]/session/[sessionId]`)

**File:** `frontend/src/app/dashboard/patterns/[reportId]/session/[sessionId]/page.tsx`

Split-panel layout:

- **Left panel (60%):** PostHog replay embedded via iframe + metadata bar (duration, user, start URL, analyzed time ago)
- **Right panel (40%):** AI Summary (session outcome badge), "What confirmed the pattern" card, expandable segment timeline

Features:

- Auto-enables PostHog sharing to embed the replay on first visit
- Segment cards with success/failed badges
- Key actions with color-coded indicator dots:
  - Red = blocking exception
  - Amber = non-blocking exception
  - Purple = confusion
  - Orange = abandonment
  - Gray = normal action
- Fallback to "Watch in PostHog" external link if embed fails

### Navigation

"Patterns" added to the dashboard sidebar (admin-only), with `Network` icon, between "Insights" and "Review".

---

## LLM Client Changes

**File:** `backend/app/services/llm_client.py`

Exported `start_span` for use from pipeline modules. When Braintrust is enabled, uses the real `start_span`. When not, uses a noop context manager so pipeline code doesn't need conditional imports.

Also wrapped `GeminiClient.generate()` and `GeminiClient.generate_with_images()` with `start_span` for granular tracing of every LLM call.

---

## Configuration Reference

**File:** `backend/src/posthog_pipeline/summarization/constants.py`

| Constant | Default | Description |
|----------|---------|-------------|
| `SUMMARY_MODEL` | `gemini-3-flash-preview` | Model for per-session summarization |
| `PATTERN_MODEL` | `gemini-3-pro-preview` | Model for pattern extraction/merge |
| `VIDEO_VALIDATION_MODEL` | `gemini-3-flash-preview` | Multimodal model for clip analysis |
| `SUMMARY_TEMPERATURE` | `0.1` | Temperature for all LLM calls |
| `MAX_SESSIONS_TO_SUMMARIZE` | `100` | Hard cap on sessions per run |
| `GROUP_SUMMARIES_MIN_SESSIONS` | `5` | Minimum sessions to trigger pattern extraction |
| `SESSION_EVENTS_REPLAY_CUTOFF_MS` | `5000` | Cutoff for events at replay start/end |
| `MIN_SESSION_DURATION_FOR_SUMMARY_MS` | `10001` | Minimum session duration |
| `MAX_EVENTS_PER_SESSION` | `6000` | Events cap per session before LLM |
| `HALLUCINATED_EVENTS_MIN_RATIO` | `0.15` | Retry threshold for fake event IDs |
| `FAILED_SESSION_SUMMARIES_MIN_RATIO` | `0.50` | Minimum success rate to continue |
| `FAILED_PATTERNS_EXTRACTION_MIN_RATIO` | `0.75` | Minimum chunk success rate for patterns |
| `FAILED_PATTERNS_ASSIGNMENT_MIN_RATIO` | `0.75` | Minimum chunk success rate for assignment |
| `PATTERNS_EXTRACTION_MAX_TOKENS` | `150,000` | Token budget per extraction chunk |
| `PATTERNS_ASSIGNMENT_CHUNK_SIZE` | `10` | Sessions per assignment chunk |
| `MAX_EXCEPTION_FINGERPRINT_DEPTH` | `5` | Max exception fingerprint depth |

---

## AI Models Used

| Step | Model | Provider | Purpose |
|------|-------|----------|---------|
| Per-session summarization | `gemini-3-flash-preview` | Google GenAI | Summarize events into structured segments |
| Video validation | `gemini-3-flash-preview` | Google GenAI | Multimodal: confirm blocking errors via video |
| Pattern extraction/merge | `gemini-3-pro-preview` | Google GenAI | Cross-session pattern analysis |
| Pattern assignment | `gemini-3-pro-preview` | Google GenAI | Map session examples to patterns |

All LLM calls are traced via Braintrust `start_span` for observability.

---

## Key Design Decisions

1. **CSV over JSON for LLM input** — Better quality per token. PostHog validated this empirically.

2. **No session splitting** — Full session in one LLM call preserves narrative. Splitting into parallel segments loses critical context about cause and effect.

3. **Exception filtering before LLM** — Drop non-API JS exceptions. Prevents the "crying wolf" effect where the LLM panics over harmless frontend errors.

4. **Video validates events, not replaces them** — Events explain *why* (HTTP 500, cached stale data). Video confirms *if* the user was actually affected. Neither alone is sufficient.

5. **1 example per session per pattern** — Prevents occurrence inflation from a single user hitting the same bug repeatedly.

6. **Failure budgets, not fail-fast** — 50% of sessions can fail and the pipeline still produces useful patterns. A report from 15 sessions is better than no report at all.

7. **Completely separate from the video-centric pipeline** — Own tables (`event_session_summaries` vs `session_summaries`), own router (`event_analysis` vs `analysis`), own worker. Zero coupling between the two approaches.

8. **Batch concurrency** — Sessions processed in batches of 5, not all at once, to avoid overwhelming the Gemini API and PostHog.

9. **Graceful tracing** — `start_span` noop fallback means pipeline code works identically with or without Braintrust configured.

---

## Comparison: Video Pipeline vs Event Pipeline

| Aspect | Video Pipeline | Event Pipeline |
|--------|---------------|----------------|
| Primary signal | rrweb DOM snapshots → video | PostHog query events |
| LLM calls per session | 3+ (epoch selection, video analysis, filtering) | 1 (summarization) + optional video validation |
| Video generation | Always (Playwright + rrweb replay) | Only for blocking exceptions |
| Cross-session analysis | No (issues grouped by fingerprint) | Yes (pattern extraction across 5+ sessions) |
| Output | Individual issues with video clips | Session summaries + pattern reports |
| Cost per session | Higher (video render + Gemini file upload) | Lower (single text LLM call) |
| Best for | Deep per-session investigation | Broad trend detection across many sessions |
| DB tables | `issues`, `issue_groups`, `session_summaries` | `event_session_summaries`, `session_pattern_reports` |
| API prefix | `/api/projects/{id}/analysis` | `/api/projects/{id}/event-analysis` |
| Frontend | Issues list, issue detail | Patterns list, pattern detail, session detail |
