# Heuristic Detectors

## Quick Start

```bash
cd backend
export POSTHOG_API_KEY=phx_7ihhxvMdDsltgXp8DWlYIZYxXO4u0EvFpZDtpFAOtMH4B3x
export POSTHOG_HOST=https://us.posthog.com
export POSTHOG_PROJECT_ID=170048

uv run scripts/debug_pipeline.py <SESSION_ID>
```

## Active Detectors & Signals

7 detectors, each producing one or more signals. They run in sequence via `engine.py` and receive typed `SessionStreams` extracted from rrweb blob data.

### content_overflow (DOM)
Scans DOM text nodes for data that shouldn't be visible to users.

| Signal | Severity | What it catches |
|--------|----------|-----------------|
| `literal_undefined_in_dom` | high | `"undefined"` rendered in UI |
| `literal_null_in_dom` | high | `"null"` rendered in UI |
| `object_object_in_dom` | high | `"[object Object]"` rendered in UI |
| `nan_in_dom` | high | `"NaN"` rendered in UI |
| `raw_iso_datetime_in_dom` | medium | Raw `2024-03-12T00:00:00Z` shown instead of formatted date |
| `raw_json_in_dom` | medium | Raw JSON string rendered in UI |

Status: Implemented, not yet triggered in testing. Likely bottlenecked by low DOM snapshot count (see Known Issues).

### data_transformation (DOM)
Detects numbers and dates displayed without proper formatting.

| Signal | Severity | What it catches |
|--------|----------|-----------------|
| `unformatted_price` | medium | `1999` instead of `$19.99` |
| `raw_decimal_percent` | medium | `0.15` in percentage context instead of `15%` |
| `raw_epoch_timestamp` | medium | Unix epoch shown as text |

Status: Implemented, not yet triggered. Same DOM extraction bottleneck.

### scroll_position (Interactions + Navigation)
Detects scroll-related UX issues.

| Signal | Severity | What it catches |
|--------|----------|-----------------|
| `scroll_not_reset_after_navigation` | medium | Page stays scrolled after route change |
| `horizontal_overflow` | high | Document-level horizontal scrollbar |
| `scroll_oscillation` | medium | Rapid up/down scrolling (user struggling) |

Status: **Working well.** `scroll_not_reset` is the most consistently accurate signal across all sessions.

### redirect_routing (Navigation)
Detects navigation anomalies in SPA apps.

| Signal | Severity | What it catches |
|--------|----------|-----------------|
| `url_loop` | high | A -> B -> A within 30s (excluding drill-down) |
| `rapid_same_url_reload` | medium | Same URL loaded twice within 200ms-2s |
| `redirect_chain` | high | 4+ rapid navigations (excluding SPA tab routing) |

Status: Working but noisy. SPA frameworks generate many patterns that resemble bugs. Multiple filters added (see changelog).

### payload_bloat (Network + Navigation)
Flags oversized responses and request floods.

| Signal | Severity | What it catches |
|--------|----------|-----------------|
| `oversized_response` | high | API response >1MB (excluding downloads) |
| `request_flood_on_load` | high | 50+ requests within 3s of page load |
| `oversized_base64_image` | medium | Inline base64 image >75KB |

Status: Implemented, not yet triggered. May need to verify `response_size` extraction from rrweb.

### waterfall_delay (Network)
Detects network performance problems.

| Signal | Severity | What it catches |
|--------|----------|-----------------|
| `sequential_request_chain` | medium | 3+ sequential requests >500ms total (excluding framework chunks) |
| `slow_blocking_request` | high | Cross-origin request blocking for >2s |

Status: **Best detector by value.** `slow_blocking_request` consistently finds real API performance issues (5-6s calls). Evidence now includes full request chain with individual URLs and durations.

### asset_loading (Network + Console)
Detects broken or slow asset loading.

| Signal | Severity | What it catches |
|--------|----------|-----------------|
| `net_err_console` | high | `net::ERR_*` errors in console |
| `failed_image_load` | medium | Image request with status 0 or 4xx+ |
| `failed_font_load` | high | Font request with status 0 or 4xx+ |
| `slow_font_load` | medium | Font taking >3s to load |

Status: Implemented. Tracking pixel filter added to avoid false positives from ad blockers.

## Known Issues & Next Steps

**DOM extraction bottleneck:** Only 2-10 DOM snapshots per session in most cases, despite sessions having hundreds of rrweb incremental mutation events. The `content_overflow` and `data_transformation` detectors have 0 findings across all tested sessions -- not because the logic is wrong, but because there aren't enough text nodes being extracted. Investigating why `extract_dom_states` produces so few snapshots is the highest-impact next step.

**`response_size` extraction:** The `payload_bloat` detector's `oversized_response` signal has never triggered. Need to verify whether `response_size` is actually being extracted from rrweb network performance events (type 6).

**SPA navigation noise:** The `redirect_routing` detector remains the noisiest. SPA frameworks (Next.js, React Router) generate navigation patterns that look like bugs but are intentional routing. Current filters handle the most common patterns (drill-down, tab routing, sibling navigation) but edge cases remain.

---

## Changelog

### v0.3 [03-15-2026]
**Session tested:** `019ceae6-e5cc-773f-b18e-00cc37235556` (72min, 1959 interactions, 784 network requests)

**Results:** 6 findings reported, 2 false positives identified and fixed.

| # | Finding | Verdict | Action |
|---|---------|---------|--------|
| 1 | `sequential_request_chain` 2219ms (Next.js JS chunks) | Questionable | Added framework chunk filter |
| 2 | `redirect_chain` 4 hops (tests -> settings -> settings/info -> settings/credentials) | False positive | Replaced `_is_nesting_pattern` with `_is_spa_routing_pattern` |
| 3 | `rapid_same_url_reload` 995ms | Uncertain | No change (borderline) |
| 4 | `url_loop` (tests -> tests/{uuid} -> tests) | False positive | Added drill-down navigation exclusion |
| 5 | `slow_blocking_request` 5920ms to api.bugster.app | Real | -- |
| 6 | `scroll_not_reset` on /tests/new | Possibly real | -- |

**Fixes applied:**
- `url_loop`: Skips A -> B -> A when B is a child route of A (list -> detail -> back).
- `redirect_chain`: New `_is_spa_routing_pattern` detects both pure nesting AND sibling + nesting tab routing.
- `sequential_request_chain`: Skips chains where all URLs are framework JS/CSS chunks (`_next/static/`, `.chunk.js`, etc.).

### v0.2 [03-14-2026]
**Sessions tested:** `019ce3cd` (36min) and `019ce874` (15min)

**Results:** 7 findings in first session (6 false positives), 2 findings in second session (2 real). After fixes, precision improved to 100% on session 2.

| # | Finding | Verdict | Action |
|---|---------|---------|--------|
| 1 | `slow_total_waterfall` 1.4M ms | False positive (measured entire session) | Removed detector entirely |
| 2 | `serial_request_chain` 6ms | False positive (trivial duration) | Added 500ms minimum total duration |
| 3-4 | `failed_image_load` Reddit tracking pixel | False positive (ad blocker) | Added tracking domain deny list (16 domains) |
| 5 | `rapid_same_url_reload` 43ms | False positive (SPA soft nav) | Added 200ms minimum delta |
| 6 | `redirect_chain` 3 hops (nesting) | False positive (default tab routing) | Raised minimum to 4 hops, added nesting filter |
| 7 | `scroll_not_reset` | Possibly real | Added URL context to evidence |

**Other changes:**
- Signal `third_party_blocking` renamed to `slow_blocking_request` (fires on first-party subdomains too).
- Signal `serial_request_chain` renamed to `sequential_request_chain` (neutral, doesn't imply parallelization).
- Evidence now includes full chain URLs with individual durations.
- Debug script shows human-readable timestamps (UTC).
- Technical tab in frontend now renders evidence, source badge, and "Jump to replay" link.

### v0.1 [03-14-2026]
**First run.** Fixed critical infrastructure bugs that prevented the pipeline from working at all:

- **Blob parsing broken:** PostHog returns blobs with 4-byte length prefix before snappy-compressed data. Parser couldn't decompress. Fixed by switching to `decompress=true` (server-side decompression).
- **Batch fetching:** Changed from 1-blob-per-request (33 HTTP calls, ~57s) to batched `start_blob_key/end_blob_key` (2 HTTP calls, ~2s).
- **JSONL format support:** Added support for both `[windowId, event]` and `{windowId, data: [events]}` formats.
- **rrweb data types:** Fixed `InteractionEvent.x/y` from `int` to `float` (rrweb uses subpixel coordinates). Fixed DOM mutation extractor crash on partially compressed string entries.
- **PostHog model:** Fixed `SessionRecordingMetadata.ongoing` to accept `null` from API.

**Precision:** 7 findings, 6 false positives (~14% precision). All 6 false positives addressed in v0.2.


cd backend && .venv/bin/python scripts/debug_vision_pipeline.py 019cc434-81a0-7a7e-85a4-9575451179f8 \
  --api-key "phx_7ihhxvMdDsltgXp8DWlYIZYxXO4u0EvFpZDtpFAOtMH4B3x" \
  --host "https://us.posthog.com" \
  --project-id "170048"