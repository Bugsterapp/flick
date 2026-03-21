# Heuristic Detectors

This document tracks the detectors currently enabled in `backend/app/config.py`
and executed by `backend/src/posthog_pipeline/detection/engine.py`.

## Quick Start

```bash
cd backend
export POSTHOG_API_KEY="<your_api_key>"
export POSTHOG_HOST="https://us.posthog.com"
export POSTHOG_PROJECT_ID="<your_project_id>"

uv run scripts/debug_pipeline.py <SESSION_ID>
```

## Active Detectors (Production Pipeline)

The production detector runner currently includes:

- `redirect_routing`
- `payload_bloat`
- `silent_failure`
- `inactivity_gap`
- `form_state_corruption`
- `error_page_text`
- `posthog_event_signals`

These are wired in `backend/src/posthog_pipeline/detection/engine.py` and gated
by corresponding `ENABLE_DETECTOR_*` settings in `backend/app/config.py`.

## Debug Script Coverage

`backend/scripts/debug_pipeline.py` currently runs a smaller subset:

- `redirect_routing`
- `payload_bloat`

Use the production worker path (`app/workers/replay_processor.py`) to exercise
the full enabled detector set.
