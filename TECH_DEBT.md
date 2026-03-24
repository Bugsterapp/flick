# Tech Debt: Event Summary Pipeline

## Quick Wins

### 1. Persist pipeline progress to DB
**Files**: `backend/app/models/analysis_run.py`, `backend/app/services/analysis_progress.py`, `backend/app/workers/event_summary_pipeline.py`

`analysis_progress.py` uses an in-memory dict (`_RUN_PROGRESS`) for phase tracking. Lost on restart, incompatible with multi-worker. Add `current_phase` and `phase_message` columns to `analysis_runs` table and remove the in-memory dict.

### 2. Detect/recover orphaned runs on startup
**Files**: `backend/app/main.py`, `backend/app/routers/event_analysis.py`

If the server restarts mid-pipeline, `AnalysisRun` stays `status="running"` forever. Add a startup task that marks `running` runs older than 30 min as `failed`. Expose a "Retry" button in the UI.

### 3. Frontend TypeScript interfaces
**Files**: `frontend/src/lib/api.ts`, `frontend/src/types/event-analysis.ts` (new), patterns page files

All `eventAnalysis` API methods return `any`. Backend has well-defined Pydantic models (`PatternReportResponse`, `SessionSummaryResponse`) — mirror them in TypeScript so schema changes break at compile time.

### 4. Parallelize pattern extraction chunks
**Files**: `backend/src/posthog_pipeline/summarization/pattern_extractor.py`

Phase B extraction and Phase D assignment process chunks sequentially (each chunk = 5-15s LLM call). Replace with `asyncio.gather()` — same pattern already used in session batch processing.

## Medium Priority

### 5. LLM rate limit handling + concurrency control
**Files**: `backend/src/posthog_pipeline/summarization/pattern_extractor.py`, `backend/src/posthog_pipeline/summarization/session_summarizer.py`

No retry on 429/503 from Gemini. No concurrency cap on LLM calls. Add `asyncio.Semaphore(10)` shared across LLM calls and retry-with-backoff for rate limit errors.

## Future (when scaling)

### 6. Persistent task queue
`FastAPI BackgroundTasks` runs in-process — no retry on crash, no dead letter, no separate worker scaling. Move to `arq` (Redis-backed) or Celery when you have concurrent users or need zero-downtime deploys.
