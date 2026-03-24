# Event Summary Pipeline

Automated session analysis pipeline that summarizes PostHog sessions using LLMs, validates blocking errors with video, and extracts cross-session patterns.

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

## Phase 0: Session Discovery

**File:** `event_summary_pipeline.py` → `_discover()`

Queries PostHog for eligible sessions via the discovery API. Excludes sessions that already have a summary in `event_session_summaries`. Supports optional filters (user, URL, min duration, console errors) and explicit session ID lists.

## Phase 1: Preprocessing

**File:** `summarization/event_preprocessor.py`

Transforms raw PostHog events into a token-efficient format for the LLM.

### Noise filtering

| Filter | Reason |
|--------|--------|
| Events in first/last 5s of replay | Replay bootstrap noise |
| `$feature_flag_called` | High volume, no user intent signal |
| Non-API JS exceptions | Frontend noise that rarely affects users (PostHog approach) |
| Contextless generic events | No text, href, or element IDs — nothing for the LLM to work with |

### Token optimization

- **URL aliasing** — repeated URLs replaced with `url_1`, `url_2`, etc. A reverse mapping is passed alongside the CSV so the LLM can dereference.
- **Window aliasing** — same concept for `$window_id` → `window_1`, `window_2`.
- **Dedup** — deterministic SHA-256 hash of each row; exact duplicates are dropped.
- **CSV format** — events serialized as CSV (not JSON). PostHog found CSV yields better LLM quality per input token.

### Output

`PreprocessedSession` containing:
- `events_csv` — CSV with 13 columns (`event_id`, `event`, `timestamp`, `$current_url`, `$exception_values`, etc.)
- `url_mapping` / `window_mapping` — alias → real value
- `event_ids_mapping` — deterministic 8-char event IDs for LLM referencing
- `event_id_to_timestamp_ms` — event ID → absolute epoch ms (used later for video validation)

## Phase 2: Single-Session Summarization

**File:** `summarization/session_summarizer.py`

Sends the **entire** preprocessed session in a single Gemini Flash call. Splitting sessions into parallel segments destroys narrative coherence (a lesson from PostHog's blog).

### LLM output structure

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

### Key action flags

| Flag | Values | Evidence required |
|------|--------|-------------------|
| `exception` | `null`, `"blocking"`, `"non-blocking"` | Explicit `$exception_types`/`$exception_values` or error text in elements |
| `confusion` | `true`/`false` | Navigation loops, rapid identical submissions, rageclicks, deadclicks |
| `abandonment` | `true`/`false` | Form abandoned after typing, conversion flow exited midway |

### Anti-hallucination

After parsing, the pipeline validates that referenced `event_id`s actually exist in the input. If more than 15% are hallucinated, it retries (up to 2 times). This prevents the LLM from inventing events that didn't happen.

## Phase 3: Video Validation (Optional)

**File:** `summarization/video_validator.py`

Gated behind `EVENT_PIPELINE_VIDEO_VALIDATION_ENABLED`. Only triggers when the summary contains `exception: "blocking"`.

### Process

1. Find all `key_actions` with `exception = blocking`
2. Resolve the real timestamp from `event_id_to_timestamp_ms`
3. Fetch rrweb blob snapshots from PostHog
4. Generate a ~12s video clip around the error moment using Playwright + rrweb replay at 8x speed
5. Send the clip to Gemini Flash multimodal: *"Did this error actually block the user?"*
6. If Gemini says NO → downgrade from `blocking` to `non-blocking`

### Why validate with video?

Event data can lie. A `TypeError` in console looks critical, but if a retry succeeded in 200ms, the user never noticed. Video shows what the user actually experienced. This is the core insight from PostHog's approach: *"The event-based summary flags something as blocking — we don't trust it blindly."*

### Configuration

| Constant | Default | Description |
|----------|---------|-------------|
| `VIDEO_VALIDATION_MODEL` | `gemini-3-flash-preview` | Multimodal model for clip analysis |
| `SECONDS_BEFORE_EVENT_FOR_VALIDATION_VIDEO` | 7 | Seconds of context before the error |
| `VALIDATION_VIDEO_DURATION_S` | 12 | Total clip duration |
| `VALIDATION_VIDEO_PLAYBACK_SPEED` | 8 | rrweb replay speed multiplier |

## Phase 4: Cross-Session Pattern Extraction

**File:** `summarization/pattern_extractor.py`

Only runs when ≥5 sessions were successfully summarized. Implements PostHog's 4-phase chunked pipeline.

### Phase B: Extract patterns from chunks

- Groups session summaries into chunks that fit within ~150K tokens
- Each chunk is sent to Gemini Pro to extract recurring patterns
- Patterns must appear in 2+ sessions
- Max 15 patterns per chunk
- **Failure threshold:** if >25% of chunks fail, the phase aborts

### Phase C: Merge patterns across chunks

- If multiple chunks produced patterns, a single LLM call merges and deduplicates them
- Keeps the best description and highest severity for duplicates
- Max 15 patterns after merge

### Phase D: Assign session examples to patterns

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

## Phase 5: Persistence

| Table | What gets stored |
|-------|-----------------|
| `event_session_summaries` | One row per session — structured summary JSON, model used, video_validated flag, replay URL, session metadata. Upserted by `(project_id, session_id)`. |
| `session_pattern_reports` | One row per pipeline run — merged patterns with examples, session count stats. |
| `analysis_runs` | Updated with `status=completed`, `sessions_processed`, `issues_found`, `completed_at`. |

## Configuration Reference

**File:** `summarization/constants.py`

| Constant | Default | Description |
|----------|---------|-------------|
| `SUMMARY_MODEL` | `gemini-3-flash-preview` | Model for per-session summarization |
| `PATTERN_MODEL` | `gemini-3-pro-preview` | Model for pattern extraction/merge |
| `MAX_SESSIONS_TO_SUMMARIZE` | 100 | Hard cap on sessions per run |
| `GROUP_SUMMARIES_MIN_SESSIONS` | 5 | Minimum sessions to trigger pattern extraction |
| `MAX_EVENTS_PER_SESSION` | 6000 | Events cap per session before LLM |
| `HALLUCINATED_EVENTS_MIN_RATIO` | 0.15 | Retry threshold for fake event IDs |
| `FAILED_SESSION_SUMMARIES_MIN_RATIO` | 0.50 | Minimum success rate to continue |
| `FAILED_PATTERNS_EXTRACTION_MIN_RATIO` | 0.75 | Minimum chunk success rate for patterns |
| `PATTERNS_EXTRACTION_MAX_TOKENS` | 150,000 | Token budget per extraction chunk |

## API Endpoints

**File:** `app/routers/event_analysis.py`

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/api/projects/{id}/event-analysis/start` | Trigger a new pipeline run |
| `GET` | `/api/projects/{id}/event-analysis/runs` | List recent runs |
| `GET` | `/api/projects/{id}/event-analysis/runs/{run_id}` | Get run status + progress |
| `GET` | `/api/projects/{id}/event-analysis/summaries` | List session summaries |
| `GET` | `/api/projects/{id}/event-analysis/summaries/{session_id}` | Get single summary |
| `POST` | `/api/projects/{id}/event-analysis/summaries/{session_id}/enable-replay-embed` | Enable PostHog sharing + get embed token |
| `GET` | `/api/projects/{id}/event-analysis/patterns` | List pattern reports |
| `GET` | `/api/projects/{id}/event-analysis/patterns/{report_id}` | Get single pattern report |

## Key Design Decisions

1. **CSV over JSON for LLM input** — Better quality per token. PostHog validated this empirically.
2. **No session splitting** — Full session in one LLM call preserves narrative. Splitting into parallel segments loses critical context.
3. **Exception filtering before LLM** — Drop non-API JS exceptions. Prevents the "crying wolf" effect where the LLM panics over harmless frontend errors.
4. **Video validates events, not replaces them** — Events explain *why* (HTTP 500, cached stale data). Video confirms *if* the user was actually affected. Neither alone is sufficient.
5. **1 example per session per pattern** — Prevents occurrence inflation from a single user hitting the same bug repeatedly.
6. **Failure budgets, not fail-fast** — 50% of sessions can fail and the pipeline still produces useful patterns. A report from 15 sessions is better than no report at all.
