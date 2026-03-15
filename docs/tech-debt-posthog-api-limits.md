# Tech Debt: PostHog API Rate Limits & Resilience

## Problem

We're hitting PostHog API limits during analysis runs. Observed errors in production:

- **429 Too Many Requests** on `/api/environments/{id}/query/` (HogQL queries)
- **504 Gateway Timeout** on `/api/environments/{id}/query/` (query too slow or overloaded)
- **ReadTimeout** on `/api/environments/{id}/session_recordings/{id}/snapshots` (blob download)

These cause sessions to be silently skipped (blob_events=0, query_events=0) since the orchestrator catches exceptions and falls back to empty data.

## Current API Call Volume

For a single analysis run of N sessions:

| Phase | API Call | Per session | Concurrency | Total for 25 sessions |
|-------|----------|-------------|-------------|----------------------|
| Discovery | `GET /session_recordings/` (list) | 1-10 pages | Sequential | 1-10 |
| Ingestion | `GET /session_recordings/{id}/snapshots?blob_v2=true` (sources) | 1 | 5 concurrent | 25 |
| Ingestion | `GET /session_recordings/{id}/snapshots?source=blob_v2&start_blob_key=...` (blobs) | 2-3 batches | 5 concurrent | 50-75 |
| Ingestion | `POST /query/` (HogQL events) | 1 | 5 concurrent | 25 |
| Sharing | `GET /session_recordings/{id}/sharing/` | 1 | 5 concurrent | 25 |
| Sharing | `PATCH /session_recordings/{id}/sharing/` | 0-1 | 5 concurrent | 0-25 |

**Worst case for 25 sessions: ~175-185 API calls**, with up to 5 sessions processed in parallel (each making ~7 calls simultaneously).

The burst pattern is the main issue: 5 concurrent sessions each firing 3-4 requests at once = 15-20 simultaneous requests to PostHog.

## Current Retry Behavior

In `PipelinePostHogClient` (`posthog_client.py`):

```
_RETRY_MAX = 3
_RETRY_BASE_DELAY = 2.0
```

- Retries on: `TimeoutException`, HTTP 5xx
- Does NOT retry on: **429 (rate limit)** -- this is a bug
- Backoff: exponential (2s, 4s, 8s) but without jitter
- Only `fetch_blob_range` and `query_session_events` have retry logic
- `get_snapshot_sources`, `get_recording`, `list_recordings`, `get_sharing`, `patch_sharing` have **no retry at all**

## Specific Issues to Fix

### 1. 429 Not Retried (Critical)

`_is_retryable` only checks for `TimeoutException` and status >= 500. A 429 response is a 4xx, so it's not retried. The session fails immediately instead of backing off and trying again.

**Fix:** Add `429` to `_is_retryable`. When retrying a 429, use the `Retry-After` header if present, otherwise use exponential backoff with jitter.

### 2. No Global Rate Limiter (High)

Each session is processed independently with no awareness of other in-flight requests. When 5 sessions run in parallel, each one fires blob + query requests simultaneously, creating a burst of 15-20 requests.

**Fix options:**
- **Semaphore:** Add an `asyncio.Semaphore` to `PipelinePostHogClient` that limits total concurrent requests (e.g., max 5 at a time across all sessions).
- **Token bucket:** More sophisticated. Limit to X requests per second with burst allowance.
- **Reduce batch concurrency:** Lower `batch_size` in `replay_processor.py` from 5 to 2-3 concurrent sessions.

The simplest first step is reducing `batch_size` from 5 to 3 and adding a semaphore.

### 3. Blob Timeout on Large Sessions (Medium)

The default `timeout_seconds = 30.0` is not enough for large blob ranges. When fetching 20 blobs at once with `decompress=true`, the server needs to decompress all of them before responding. Long sessions with large blobs can easily exceed 30s.

**Fix:** Increase timeout for blob range fetches specifically (e.g., 60-90s), or add a per-request timeout that scales with the number of blobs in the range.

### 4. Missing Retry on Non-Batch Endpoints (Medium)

Only `fetch_blob_range` and `query_session_events` have retry logic. These endpoints have no retries:
- `get_snapshot_sources` -- called once per session, critical for ingestion
- `get_recording` -- called once per session, critical for metadata
- `list_recordings` -- called during discovery, critical for finding sessions
- `get_sharing` / `patch_sharing` -- less critical but still worth retrying

**Fix:** Extract retry logic into a shared `_request_with_retry` method and use it for all endpoints.

### 5. No Backoff Between Session Batches (Low)

After processing a batch of 5 sessions, the worker sleeps only 0.5s before starting the next batch:

```python
await asyncio.sleep(0.5)  # replay_processor.py line 262
```

This is not enough to recover from rate limits if PostHog is already throttling us.

**Fix:** After encountering any 429 or 5xx in a batch, increase the inter-batch delay (e.g., 5-10s adaptive backoff).

### 6. Silent Data Loss (Low but Important)

When blob ingestion or query fetch fails, the orchestrator logs a warning and continues with empty data. The session still gets processed but with no rrweb data, so heuristic detectors find nothing. The session is then marked "success" with 0 issues -- hiding the fact that we never actually analyzed it.

Current behavior in `orchestrator.py`:
```python
if isinstance(blob_result, BaseException):
    logger.warning(...)
    blob_events = []  # silently empty
```

**Fix:** Track whether ingestion actually produced data. If both blob_events and query_events are empty due to errors (not because the session genuinely has no data), mark the session as `failed_ingestion` rather than `success` with 0 findings.

## Priority Order

1. **Add 429 to retry logic** -- quick fix, prevents most failures
2. **Reduce concurrent batch size** from 5 to 3 -- one-line change, reduces burst
3. **Add semaphore** to client -- limits total in-flight requests
4. **Increase blob timeout** -- prevents ReadTimeout on large sessions
5. **Shared retry for all endpoints** -- more robust, but more refactoring
6. **Adaptive inter-batch delay** -- helps sustained runs
7. **Track failed ingestion** -- better observability
