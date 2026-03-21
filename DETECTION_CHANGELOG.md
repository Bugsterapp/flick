# Detection System Overview

> Note: this document includes historical detector coverage and legacy modes.
> Some detectors listed below have been retired from the current pipeline.

## How It Works

The system has **15 heuristic detectors** (all rule-based, no AI) and an **optional LLM verification step** that uses screenshots. The core idea:

1. Heuristic detectors always run first — they look for known bug patterns in parsed session data (DOM, network, console, navigation, etc.)
2. The LLM is only used to **verify** findings that heuristics can't confirm with certainty, or as a **fallback** when heuristics find nothing.

---

## Detection Modes

The `detection_mode` setting defines the overall flow:

| Mode | Behavior |
|------|----------|
| **`heuristic_first`** (default) | Runs all heuristic detectors. If findings exist, uses them directly without LLM. If **nothing** is found, falls back to a text-only LLM analysis. |
| **`vision_pipeline`** | Runs all heuristics, but low-confidence findings go through **visual LLM verification** (screenshots). High-confidence findings are accepted directly. |
| **`llm_only`** | Skips heuristics entirely. Sends session events (timeline, errors, network) to a text-only LLM. |

---

## Heuristic Detectors (all rule-based, no LLM)

Every detector uses regex, thresholds, timestamps, and structural checks — none use AI.

| Detector | What it finds |
|----------|---------------|
| **content_overflow** | `undefined`, `null`, `[object Object]`, `NaN`, raw JSON, raw ISO dates rendered in the DOM |
| **error_dom_mutation** | Same leaked values but detected via real-time DOM mutations |
| **data_transformation** | Unformatted prices, raw decimal percentages, epoch timestamps visible to users |
| **error_page_text** | Known error page text (500, hydration error, chunk load failed, etc.) |
| **uncaught_exception** | Uncaught JS exceptions and fatal console errors |
| **asset_loading** | Broken images, failed fonts, network errors in console |
| **redirect_routing** | URL loops, rapid same-URL reloads, redirect chains |
| **payload_bloat** | Oversized API responses, request floods on page load, huge base64 images |
| **waterfall_delay** | Sequential request chains, slow blocking requests |
| **skeleton_persistence** | Loading skeletons/spinners visible for too long |
| **dom_flicker** | Text changing rapidly within < 1 second (race conditions) |
| **silent_failure** | 5xx server response with no visible error in the UI |
| **inactivity_gap** | Long gaps between user interactions (possible confusion/frustration) |
| **form_state_corruption** | Form state lost after navigation |
| **posthog_event_signals** | Rage clicks and dead clicks (from PostHog `$rageclick` / `$dead_click` events) |

---

## Confidence Tiers

Each finding has a `confidence_tier` that determines whether it needs visual verification:

| Tier | Meaning | LLM Verification | Detectors |
|------|---------|-------------------|-----------|
| **Tier 1** | High confidence, direct DOM evidence | **No** — auto-accepted | `error_dom_mutation`, `content_overflow`, `uncaught_exception`, `error_page_text`, `asset_loading`, `redirect_routing`, `payload_bloat` |
| **Tier 2** | Medium confidence, needs visual context | **Yes** — verified with screenshots | `dom_flicker`, `silent_failure`, `skeleton_persistence`, `waterfall_delay`, `data_transformation`, `posthog_event_signals` (rage/dead click) |
| **Tier 3** | Low confidence, ambiguous signal | **Yes** — verified with screenshots | `form_state_corruption`, `inactivity_gap` |

> **Note:** Tiers only matter in `vision_pipeline` mode. In `heuristic_first`, all findings are accepted without LLM verification.

---

## Visual Verification (Vision Pipeline)

When Tier 2/3 findings exist in `vision_pipeline` mode:

1. **Frame capture** — Playwright replays the rrweb recording and takes screenshots around the exact moment of each finding.
2. **Grouping** — Findings with overlapping time windows (≥ 50%) are batched into a single LLM call (max 3 signals per batch) to reduce cost.
3. **LLM call with images** — Screenshots + a signal-specific prompt are sent to the model (Gemini or Claude) asking "is this a real bug?"
4. **Verdict** — The LLM responds with one of:
   - **CONFIRMED** → finding is kept
   - **FALSE_POSITIVE** → finding is discarded
   - **UNCLEAR** → finding is kept (treated as a possible issue)

---

## Text-Only LLM (Fallback / llm_only Mode)

This is a completely separate path — no screenshots or rrweb, only:
- Session event timeline
- Console errors
- Network failures
- General metadata

Used in two cases:
1. Directly in `llm_only` mode
2. As a fallback in `heuristic_first` when heuristics find nothing

There is also a lightweight text LLM that generates **user journeys** (narrative summaries of what the user did) optionally attached to issues.

---

## End-to-End Flow

```
PostHog Session
       │
       ▼
  Ingestion + Stream Extraction
       │
       ▼
  16 Heuristic Detectors (no LLM)
       │
       ▼
  ┌─────────────────────────────────────────────┐
  │  heuristic_first mode:                      │
  │    Found something? → Issues directly        │
  │    Found nothing?   → Text-only LLM fallback │
  │                                              │
  │  vision_pipeline mode:                       │
  │    Tier 1  → Issues directly                 │
  │    Tier 2/3 → Screenshots → Visual LLM       │
  │      → CONFIRMED / UNCLEAR → Issue           │
  │      → FALSE_POSITIVE      → Discarded       │
  │                                              │
  │  llm_only mode:                              │
  │    Skip heuristics → Text-only LLM           │
  └─────────────────────────────────────────────┘
       │
       ▼
  Deduplication by fingerprint
       │
       ▼
  Issues saved to DB
```

---

## Key Files

| Purpose | Path |
|---------|------|
| Detection engine | `backend/src/posthog_pipeline/detection/engine.py` |
| Finding models | `backend/src/posthog_pipeline/detection/models.py` |
| Vision verifier | `backend/src/posthog_pipeline/verification/vision_verifier.py` |
| Prompt templates | `backend/src/posthog_pipeline/verification/prompt_templates.py` |
| Frame capture | `backend/src/posthog_pipeline/rendering/frame_capture.py` |
| Pipeline orchestration | `backend/app/workers/replay_processor.py` |
| Stream extraction | `backend/src/posthog_pipeline/extraction/pipeline.py` |
| Ingestion orchestrator | `backend/src/posthog_pipeline/ingestion/orchestrator.py` |
| Feedback filter | `backend/src/posthog_pipeline/filtering/feedback_filter.py` |
| Text-only LLM analyzer | `backend/app/services/analyzer.py` |
| Individual detectors | `backend/src/posthog_pipeline/detection/*.py` |
