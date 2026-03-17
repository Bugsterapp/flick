# Issue Feedback System

This document explains how to give feedback on detected issues and how to export that feedback for iterating on detection rules.

## Giving Feedback (UI)

### From the Issue Detail Page

1. Open any issue from the dashboard.
2. In the top action bar, click the **Feedback** button (between Resolve and the Linear/Slack icons).
3. Choose one of:
   - **False Positive** — the detector raised this but it's not a real bug, or not something a user would actually experience.
   - **Not Relevant** — there is a minor issue, but it's not important enough to act on.
4. Optionally add a **note** explaining why (e.g., "This API error is expected during logout" or "Loading skeleton shows for <200ms, not a real problem"). The note is the most valuable part for tuning rules later.
5. Click **Save**. The issue will show a colored badge (orange for false positive, gray for not relevant) both on the detail page and in the issue list.

To change or remove feedback, click the Feedback button again and pick a different option or **Clear Feedback**.

### From the Dashboard

Use the **Feedback** filter dropdown to view:
- All issues
- Only false positives
- Only not relevant
- Only issues with no feedback yet

This helps you work through issues systematically — e.g., filter to "No Feedback" to review untagged issues.

## Exporting Feedback for Rule Iteration

### API Endpoint

```
GET /api/projects/{project_id}/issue-groups/feedback-export
```

Optional query param: `?feedback=false_positive` or `?feedback=not_relevant` to filter.

Requires authentication (same Bearer token as all other API calls).

### What the Export Returns

Each item in the JSON array contains:

| Field | Description |
|---|---|
| `group_id` | UUID of the issue group |
| `fingerprint` | Dedup fingerprint |
| `type` | Detector name (e.g. `silent_failure`, `rage_click`) |
| `severity` | `critical` / `high` / `medium` / `low` |
| `title` | Human-readable issue title |
| `description` | Issue description |
| `feedback` | `false_positive` or `not_relevant` |
| `feedback_note` | Your explanation of why this isn't a real issue |
| `source` | Pipeline path (e.g. `vision:silent_failure`, `heuristic:dom_flicker`) |
| `occurrence_count` | How many times this was seen |
| `session_count` | Across how many sessions |
| `detection_context.signal` | The signal name that fired |
| `detection_context.category` | `visual` / `performance` / `logic` / `navigation` |
| `detection_context.confidence` | Float 0–1 confidence score |
| `detection_context.confidence_tier` | `1` (auto-accept), `2` or `3` (vision-verified) |
| `detection_context.verification_status` | `confirmed` / `false_positive` / `unclear` / `null` |
| `detection_context.verification_explanation` | LLM's one-sentence reasoning |
| `detection_context.prompt_template` | Template key in `prompt_templates.py` (same as signal name) |
| `detection_context.evidence` | Raw evidence payload (URL, DOM text, network request, etc.) |

### Example: Fetch All False Positives

```bash
curl -s -H "Authorization: Bearer $TOKEN" \
  "http://localhost:8000/api/projects/$PROJECT_ID/issue-groups/feedback-export?feedback=false_positive" \
  | python3 -m json.tool
```

### Example: Save Export to File

```bash
curl -s -H "Authorization: Bearer $TOKEN" \
  "http://localhost:8000/api/projects/$PROJECT_ID/issue-groups/feedback-export" \
  > feedback_export.json
```

## Using Feedback to Improve Detection

### Feeding to a Coding Agent

Pass the exported JSON to your coding agent with a prompt like:

> Here is `feedback_export.json` — a list of issues our detectors raised that I've reviewed.
> Items with `"feedback": "false_positive"` are not real bugs. Items with `"feedback": "not_relevant"` are too minor to care about.
>
> For each false positive, look at:
> - `detection_context.signal` — which signal fired
> - `detection_context.prompt_template` — look up the corresponding template in `backend/src/posthog_pipeline/verification/prompt_templates.py`
> - `detection_context.evidence` — what evidence the detector saw
> - `feedback_note` — my explanation of why this is wrong
>
> Suggest changes to the detector heuristics or the LLM prompt templates to reduce these false positives.

### Key Files to Reference

| What | File |
|---|---|
| Heuristic detectors | `backend/src/posthog_pipeline/detection/` (one file per detector) |
| Signal → Finding model | `backend/src/posthog_pipeline/detection/models.py` |
| Detection engine | `backend/src/posthog_pipeline/detection/engine.py` |
| Vision LLM prompt templates | `backend/src/posthog_pipeline/verification/prompt_templates.py` |
| Vision verifier | `backend/src/posthog_pipeline/verification/vision_verifier.py` |
| Finding → Issue serialization | `backend/app/workers/replay_processor.py` (`_findings_to_issue_dicts`) |

### Common Iteration Patterns

**Detector is too sensitive (many false positives for a signal):**
- Tighten the threshold in the detector file (e.g., require more clicks for `rage_click`, longer duration for `skeleton_persistence`)
- Add exclusion rules (e.g., ignore errors on specific URL patterns)

**Vision LLM confirms things it shouldn't:**
- Edit the prompt template in `prompt_templates.py` for that signal
- Add more specific "What to look for" criteria
- Add examples of what FALSE_POSITIVE looks like for this signal

**A signal category is generally not relevant:**
- Adjust the `confidence_tier` assignment in the detector so it requires vision verification (tier 2/3) instead of auto-accepting (tier 1)
- Or lower the severity so it's deprioritized

### Data Available Per Occurrence

Each individual issue occurrence stores the full detection context in `technical_details` (JSONB):

```json
{
  "signal": "silent_failure",
  "category": "logic",
  "confidence": 0.82,
  "confidence_tier": 2,
  "verification_status": "confirmed",
  "verification_explanation": "No error feedback visible in post-T+0s frames",
  "evidence": {
    "url": "/api/users",
    "network_request": { "status": 500, "method": "GET" }
  },
  "source": "vision",
  "blob_events_count": 142,
  "occurrence_count": 1,
  "replay_timestamp_ms": 45200,
  "replay_timestamp": "0m 45s"
}
```

Note: `confidence_tier`, `verification_status`, and `verification_explanation` are only present on issues created after the feedback system was deployed. Older issues will have `null` for these fields.
