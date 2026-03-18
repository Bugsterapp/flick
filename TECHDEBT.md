# Tech Debt — Unified Pipeline Migration

Items left behind after migrating from the three-mode detection system
(heuristic_first / llm_only / vision_pipeline) to the single unified pipeline.
None of these block production, but they should be cleaned up.

---

## Dead code in `replay_processor.py`

### `_findings_to_issue_dicts()`
- **File**: `backend/app/workers/replay_processor.py` (line ~1114)
- **Why it's dead**: Replaced by `_llm_issues_to_issue_dicts()`. No callers remain.
- **Action**: Delete the function.

### `_session_start_epoch_ms()`
- **File**: `backend/app/workers/replay_processor.py` (line ~1102)
- **Why it's dead**: Only called by `_findings_to_issue_dicts()` above.
- **Action**: Delete the function.

### `compute_severity_boost` import
- **File**: `backend/app/workers/replay_processor.py` (line 54)
- **Why it's dead**: Only used inside `_findings_to_issue_dicts()`.
- **Action**: Remove the import once the function is deleted.

---

## Legacy files (no longer called from main flow)

### `backend/app/services/analyzer.py`
- `SessionAnalyzer.analyze_session()` — no longer called. Was the `llm_only` text-only entry point.
- `SessionAnalyzer.generate_user_journeys()` — no longer called. The unified pipeline's LLM output now includes user journeys directly.
- **Keep**: `format_events_timeline()`, `extract_console_errors()`, `extract_network_failures()` — still used by `replay_processor.py` to build LLM context.
- **Action**: Delete `analyze_session()` and `generate_user_journeys()`. The helper methods can stay or be moved to a utility module.

### `backend/src/posthog_pipeline/verification/vision_verifier.py`
- **Why it's dead**: Replaced entirely by `unified_analyzer.py`. No callers in the main flow.
- **Action**: Delete the file.

### `backend/src/posthog_pipeline/verification/prompt_templates.py`
- **Why it's dead**: Per-signal CONFIRMED/FALSE_POSITIVE templates replaced by `unified_prompt.py`. Only imported by `vision_verifier.py` (also dead).
- **Action**: Delete the file.

---

## Debug script using old pipeline

### `backend/scripts/debug_vision_pipeline.py`
- Imports `vision_verifier.verify_findings` directly.
- **Action**: Update to use `unified_analyzer.analyze_clusters()` or delete if no longer useful.

---

## `confidence_tier` field in detectors

The `confidence_tier` field on `Finding` (and all per-detector assignments like tier 1/2/3) was used to route findings through the old vision verification pipeline. In the unified pipeline, **all** findings go through LLM analysis regardless of tier.

### Files that set `confidence_tier`
- `backend/src/posthog_pipeline/detection/silent_failure.py`
- `backend/src/posthog_pipeline/detection/waterfall_delay.py`
- `backend/src/posthog_pipeline/detection/posthog_event_signals.py`
- `backend/src/posthog_pipeline/detection/skeleton_persistence.py`
- `backend/src/posthog_pipeline/detection/inactivity_gap.py`
- `backend/src/posthog_pipeline/detection/dom_flicker.py`
- `backend/src/posthog_pipeline/detection/form_state_corruption.py`
- `backend/src/posthog_pipeline/detection/error_dom_mutation.py`
- `backend/src/posthog_pipeline/detection/data_transformation.py`

### Model field
- `backend/src/posthog_pipeline/detection/models.py` — `Finding.confidence_tier`
- Also `Finding.verification_status` and `Finding.verification_explanation` which were set by `vision_verifier.py`.

**Action**: These fields are harmless but no longer serve a routing purpose. They can be removed from the model and from all detectors once the old code paths are fully deleted. Low priority.

---

## Frontend: `detectionMode` parameter vestige

- `frontend/src/lib/api.ts` — The `detectionMode` parameter is still accepted by `analysis.start()` but always sends `"unified"`. The parameter can be removed entirely from the function signature.
- `frontend/src/app/dashboard/page.tsx` — `const detectionMode = "unified"` is a dead constant. Remove it and stop passing it to the API call.

---

## Config: `ENABLE_HEURISTIC_USER_JOURNEY`

- **File**: `backend/app/config.py` (if present)
- **Why it's dead**: The setting controlled whether a separate LLM call generated user journeys for heuristic findings. The unified pipeline's LLM now produces journeys as part of its structured output.
- **Action**: Remove the setting.
