# Embedding + Clustering Pattern Extraction Pipeline

Replaces the LLM-only chunked pattern extraction (Phase 4 in `PIPELINE.md`) with a semantic clustering approach that scales to 500 sessions.

## Changelog

### v4 (2026-03-25) — Stricter friction session filter

The friction gate was too permissive: a single rageclick (`confusion: true`) on an otherwise successful 20-minute session qualified it as "friction." ~47% of friction sessions were actually successful sessions with one isolated flag, dragging silhouette score to ~0.095.

| Change | Before | After |
|--------|--------|-------|
| **Friction gate** | Any single `confusion`, `abandonment`, or `exception` flag | Failed segment OR 2+ flagged key_actions (`confusion`/`abandonment`) OR blocking exception |
| **Non-blocking exception** | Immediate qualifier | No longer qualifies alone (usually caught by failed segment) |
| **Threshold** | Hardcoded (1 flag) | Configurable via `MIN_FRICTION_KEY_ACTION_FLAGS` (default 2) |

### v3 (2026-03-24) — Friction-focused embedding text

The embedding text was diluting friction signals in happy-path narrative. A session with one rageclick in `/settings/info` produced an embedding 90% identical to a success session because most of the text said "user successfully navigated...".

| Change | Before | After |
|--------|--------|-------|
| **Friction detection** | Only flagged key_actions (`confusion/abandonment/exception`) | Also includes `segment_outcome.success == false` |
| **Friction text** | session_outcome + ALL segment outcomes + flagged actions | Only failed segment outcomes + segment names + flagged actions with URLs |
| **Success text** | Same | Unchanged (session_outcome + all segment outcomes) |
| **Delimiter** | Space between all parts | `\|` delimiter for friction sessions (treats each piece as distinct semantic unit) |
| **URL enrichment** | No URLs in embedding text | `event_contexts[sid][event_id]["current_url"]` resolved to path suffix when available |
| **Recursive split** | `split_large_clusters()` ran one level | Recurses up to 3 times until all clusters are under the 15% threshold |

**Friction session embedding example:**
```
User encountered friction on the Info page | Organization switch and UI friction | Rageclick on General info page | URL: /settings/info
```

**Before v3:** 4 issue patterns, largest issue cluster 26 sessions (12%), broad labels like "Persistent Configuration Friction".

**After v3:** 11 issue patterns, largest issue cluster 15 sessions (7%), specific labels: "Onboarding UI Friction", "Friction in Environment and Test Config", "Test Creation Abandonment", "Settings UI Friction", "Project Creation UI Friction".

### v2 (2026-03-24) — Quality fixes

Five issues found testing with 215 real sessions on project `c40ec4fd`:

| # | Issue | Root cause | Fix |
|---|-------|-----------|-----|
| 1 | **Fake outlier patterns** — LLM invented 5 patterns from 17 outlier sessions, all sharing the same pool | `_describe_outliers()` always invents patterns; blind nested loop assigned every outlier to every pattern | Removed outlier LLM analysis entirely. Outliers are marked as `unmatched_session_ids` in the report |
| 2 | **Giant catch-all cluster** — 61 sessions (28%) lumped together as "rage click friction" | HDBSCAN has no max-size constraint | Added `split_large_clusters()`: re-runs UMAP+HDBSCAN with tighter params on any cluster >15% of total; falls back to KMeans if still unsplittable |
| 3 | **Happy paths marked critical** — "Successful Onboarding" classified as a critical issue | Prompt only offered issue types (`exception/confusion/abandonment/performance`) | Added `success` and `exploration` pattern types. Prompt instructs: "no friction flags → success". Sort puts issues first |
| 4 | **Duplicate patterns** — 3 near-identical pattern pairs with different names | Planned centroid cosine merge, but embedding space is too dense (min pairwise similarity 0.87) | Centroid merge threshold set to 0.995 (effectively disabled). HDBSCAN clustering in UMAP-reduced space already handles separation. Original duplicates were caused by outlier invention (fixed by #1) |
| 5 | **Sessions in multiple patterns** — one session in 6 patterns, inflating metrics | Outlier loop + no cross-pattern dedup | Added `_deduplicate_assignments()`: highest cosine similarity wins. Result: `sum(affected) == unique sessions assigned` |

### v1 (2026-03-24) — Initial implementation

Replaced the LLM-only pipeline (chunk → extract → merge → assign) with embedding + clustering. Key changes:
- `embedding_clusterer.py` — new module: embedding generation via `gemini-embedding-001`, UMAP dimensionality reduction (768→5), HDBSCAN clustering with KMeans fallback
- `pattern_extractor.py` — new `_extract_patterns_embedding()` route with feature flag `USE_EMBEDDING_CLUSTERING`
- Cosine auto-assignment eliminates ~70% of LLM calls
- LLM disambiguation for ambiguous sessions (cosine 0.60-0.85)
- Outlier sessions sent to LLM for emerging pattern detection (removed in v2)

---

## Architecture

```
Session Summaries (from Phase 2)
         │
         ▼
  [Phase 2] Embed ─── build_embedding_texts() bifurcates friction vs success (v3)
         │              gemini-embedding-001, batches of 100
         │
         ▼
  [Phase 2] Cluster ── UMAP (768→5) → HDBSCAN (min_cluster_size=3)
         │              ├── Retry with min_cluster_size=2 if >50% outliers
         │              ├── KMeans fallback if <2 clusters
         │              ├── Merge smallest if >25 clusters
         │              └── Recursive split if any cluster >15% of total (v3)
         │
         ▼
  [Phase 3] Describe ── LLM per cluster (3 concurrent)
         │               LLM names the pattern, sets severity/type
         │               Outliers → unmatched (no LLM)
         │
         ▼
  [Phase 4] Assign ─── Pass 1: cosine auto-assign (>0.85, no LLM)
         │              Pass 2: LLM disambiguation (0.60-0.85)
         │              Dedup: 1 session = 1 pattern
         │
         ▼
  PatternReport ─── same schema as LLM-only pipeline
                    + unmatched_session_ids
```

## Phase 2: Embed + Cluster

### Embedding text construction (v3)

**File:** `embedding_clusterer.py` → `build_embedding_texts()`

Two paths based on whether the session has friction signals:

**Friction detection (v4):** a session qualifies as friction if at least one of: (1) any `segment_outcome.success == false`, (2) 2+ key_actions with `confusion=true` or `abandonment=true` across all segments, (3) any key_action with `exception="blocking"`. A single rageclick or non-blocking exception alone no longer qualifies. Threshold is configurable via `MIN_FRICTION_KEY_ACTION_FLAGS`.

**Friction sessions** — embed only what failed and where:
1. `segment_outcome.summary` for segments with friction (flagged actions OR `success: false`)
2. `segment.name` for those same segments (functional area context)
3. Flagged `key_action.description`, with `| URL: /path` suffix when `event_contexts` provides the URL

Parts joined with `|` delimiter so the embedding treats each piece as a distinct semantic unit.

**Success sessions** — unchanged from v1:
1. `session_outcome.description`
2. All `segment_outcomes[].summary`

Parts joined with spaces.

**Why bifurcate?** A session with one rageclick in `/settings/info` used to produce an embedding 90% identical to a success session. Now friction sessions encode *what broke and where*, making HDBSCAN naturally separate "rageclicks in test creation" from "rageclicks in environment settings".

**URL resolution:** `build_embedding_texts()` accepts optional `event_contexts: dict[str, dict[str, dict]]`. When available (live pipeline run), resolves `event_contexts[sid][action.event_id]["current_url"]` to a path suffix via `_extract_url_path()`. When unavailable (test script / DB-only), gracefully omits URLs. The `event_id_to_context` data is not persisted to the DB — it only exists in-memory during the pipeline run.

**Cost:** ~$0.005 for 500 sessions. **Time:** ~2-3 seconds.

### Clustering

**File:** `embedding_clusterer.py` → `cluster_sessions()` + `split_large_clusters()`

1. **UMAP** reduces 768→5 dimensions (`n_neighbors=15`, `min_dist=0.1`, `metric=cosine`)
2. **HDBSCAN** with `min_cluster_size=3` discovers clusters
3. **Outlier handling:** if >50% outliers, retry with `min_cluster_size=2`
4. **Fallback:** if <2 clusters, KMeans with `k=max(2, n//20)` capped at 15
5. **Merge:** if >25 clusters, merge smallest into nearest neighbor by centroid cosine
6. **Recursive split (v3):** any cluster >15% of total gets re-clustered with tighter HDBSCAN (`min_dist=0.05`, `min_cluster_size=max(2, n//10)`); KMeans fallback if still 1 cluster. Recurses up to 3 times until all clusters are within the threshold.

Expected output: 15-25 clusters + outlier group. Outlier sessions are marked unmatched — no fake patterns are generated from them.

**Time:** ~2-3 seconds.

## Phase 3: LLM-describe each cluster

**File:** `pattern_extractor.py` → `_describe_cluster()`

For each cluster:
1. Select 5 representative sessions closest to centroid (`select_representatives()`)
2. Send their full JSON summaries to the cluster description model
3. LLM returns: `pattern_id`, `name`, `description`, `severity`, `pattern_type`

### Severity rules

| Level | Criteria |
|-------|----------|
| `critical` | Affects activation/onboarding/payment OR >10% of sessions |
| `warning` | Causes task failure OR >5% of sessions |
| `info` | Minor friction, workaround exists |

### Pattern types (v2)

| Type | When |
|------|------|
| `exception` | Errors, crashes, API failures |
| `confusion` | Navigation loops, rageclicks, repeated actions |
| `abandonment` | Flows exited midway, forms abandoned |
| `performance` | Slow loading, timeouts, degraded experience |
| `success` | Task completed with no friction |
| `exploration` | Browsing without clear task, no issues |

Issues (`exception/confusion/abandonment/performance`) sort before behavioral patterns (`success/exploration`) in the final report.

**Concurrency:** `Semaphore(3)` — 3 cluster descriptions in parallel.

## Phase 4: Assign evidence

**File:** `pattern_extractor.py` → `_assign_evidence_embedding()`

### Pass 1: Cosine auto-assign

For each non-outlier session, compute cosine similarity to all cluster centroids (in original 768-dim space). If best match >= 0.85, assign automatically. Evidence is selected programmatically via `_select_evidence_action()`:

| Pattern type | Evidence priority |
|-------------|-------------------|
| `exception` | First action with `exception` flag |
| `confusion` | First action with `confusion` flag |
| `abandonment` | First action with `abandonment` flag |
| `success/exploration` | First key action (no flags to match) |
| Fallback | Any flagged action → first action in first segment |

### Pass 2: LLM disambiguation

Sessions with cosine 0.60-0.85 are batched (20 per call) with top-3 candidate patterns. LLM picks the best match or "none."

**Concurrency:** `Semaphore(5)`.

### Dedup

After both passes, `_deduplicate_assignments()` enforces 1 session = 1 pattern. If a session appears in multiple patterns, highest cosine similarity wins.

## Output

Same `PatternReport` schema as the LLM-only pipeline, plus `unmatched_session_ids`:

```json
{
  "patterns": [
    {
      "pattern_id": "p5",
      "name": "Friction and Rageclicks in Environment and Test Configuration",
      "description": "Users experience significant UI friction when configuring environments...",
      "severity": "warning",
      "pattern_type": "confusion",
      "affected_session_count": 9,
      "total_example_count": 9,
      "examples": [
        {
          "session_id": "...",
          "event_id": "abcd1234",
          "description": "Rageclick on the Integrations settings page",
          "timestamp": "2026-03-20T14:32:00+00:00",
          "replay_offset_ms": 45200,
          "current_url": "/settings/integrations",
          "replay_url": "https://us.posthog.com/replay/..."
        }
      ]
    }
  ],
  "sessions_analyzed": 215,
  "sessions_succeeded": 215,
  "unmatched_session_ids": ["sess_abc", "sess_def", "..."]
}
```

## Performance comparison

Tested on 215 sessions from project `c40ec4fd`:

| Metric | LLM-only (old) | v1 | v2 | v3 |
|--------|----------------|-----|-----|-----|
| **Time** | ~15-20 min | 66s | 48s | 36s |
| **LLM calls** | ~55 (Pro) | ~22 (Flash) | ~19 | ~21 + 2 disambiguation |
| **Total patterns** | 15 | 22 | 19 | 19 |
| **Issue patterns** | 15 | 4 | 5 | **11** |
| **Largest issue cluster** | N/A | 61 (28%) | 27 (13%) | **15 (7%)** |
| **Fake patterns** | N/A | 5 | 0 | 0 |
| **Multi-assigned** | Unknown | Yes | 0 | 0 |
| **Unmatched sessions** | 0 | 0 | 35 | 51 |

## Configuration

**File:** `constants.py`

| Constant | Default | Description |
|----------|---------|-------------|
| `USE_EMBEDDING_CLUSTERING` | `true` | Feature flag; `false` falls back to LLM-only |
| `EMBEDDING_MODEL` | `gemini-embedding-001` | Google embedding model (768 dims) |
| `EMBEDDING_BATCH_SIZE` | 100 | Sessions per embedding API call |
| `UMAP_TARGET_DIMS` | 5 | Reduced dimensions for HDBSCAN |
| `HDBSCAN_MIN_CLUSTER_SIZE` | 3 | Minimum sessions to form a cluster |
| `HDBSCAN_MIN_CLUSTER_SIZE_FALLBACK` | 2 | Retry value if too many outliers |
| `HDBSCAN_OUTLIER_THRESHOLD` | 0.50 | Re-cluster if outlier ratio exceeds this |
| `MIN_CLUSTERS` | 2 | KMeans fallback if HDBSCAN produces fewer |
| `MAX_CLUSTERS` | 25 | Merge smallest clusters above this |
| `MAX_CLUSTER_SIZE_PCT` | 0.15 | Recursive split threshold (v3: recurses up to 3 times) |
| `CLUSTER_REPRESENTATIVE_COUNT` | 5 | Sessions per cluster sent to LLM |
| `CLUSTER_DESCRIPTION_MODEL` | `SUMMARY_MODEL` | Model for cluster descriptions |
| `COSINE_AUTO_ASSIGN_THRESHOLD` | 0.85 | Auto-assign without LLM above this |
| `COSINE_LLM_ASSIGN_THRESHOLD` | 0.60 | LLM disambiguation between 0.60-0.85 |
| `MAX_EXAMPLES_PER_PATTERN` | 50 | Cap on examples stored per pattern |
| `CLUSTER_LLM_CONCURRENCY` | 3 | Parallel cluster description calls |
| `ASSIGNMENT_LLM_CONCURRENCY` | 5 | Parallel disambiguation calls |
| `CENTROID_MERGE_THRESHOLD` | 0.995 | Effectively disabled — embedding space too dense |
| `MIN_FRICTION_KEY_ACTION_FLAGS` | 2 | Minimum confusion/abandonment flags to qualify as friction (v4) |

## Files

| File | Role |
|------|------|
| `embedding_clusterer.py` | `build_embedding_texts()` (friction/success bifurcation, URL enrichment), `generate_embeddings()`, `cluster_sessions()`, `split_large_clusters()` (recursive), `select_representatives()`, `cosine_similarity_to_centroids()` |
| `pattern_extractor.py` | `_extract_patterns_embedding()` orchestration, `_describe_cluster()`, `_assign_evidence_embedding()`, `_merge_similar_patterns()`, `_deduplicate_assignments()`, `_select_evidence_action()`, prompt templates |
| `summary_models.py` | `PatternReport.unmatched_session_ids` field |
| `constants.py` | All tuning parameters |

## Known limitations

1. **Embedding space density** — All centroid pairs have cosine similarity >0.87 in original space. UMAP-reduced space provides real separation, but original-space centroid merging is unusable at any practical threshold. If true duplicates emerge in production, consider LLM-based dedup or UMAP-space distance merging.

2. **URL availability** — `event_id_to_context` (which contains per-event URLs) is only available in-memory during the pipeline run. It is NOT persisted to the DB. The test script and any post-hoc re-analysis from DB summaries will not have URL data in embedding texts. This means clustering quality is slightly better during live pipeline runs than during test script runs.

3. **Outlier rate** — The friction-focused embedding text increases outlier rate (~24% in v3 vs ~16% in v2) because friction sessions have more embedding variance. If outlier rates exceed ~30%, consider reducing `HDBSCAN_MIN_CLUSTER_SIZE` or the split threshold.

4. **Single-product bias** — All sessions are from the same product, so vocabulary overlap is high. The pipeline may produce different cluster counts for products with more diverse user flows.
