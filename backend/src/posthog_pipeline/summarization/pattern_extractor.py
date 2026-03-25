"""Cross-session pattern extraction.

Two strategies:
1. **Embedding + clustering** (default): embed session summaries → UMAP + HDBSCAN
   → LLM describes each cluster → cosine + LLM assigns evidence.
2. **LLM-only** (fallback): chunk → extract → merge → assign (original approach).

The embedding strategy eliminates the monolithic merge step that breaks at scale
and reduces LLM calls from ~55 (Gemini Pro) to ~35 (Gemini Flash).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from typing import Any, Optional

from google.genai import Client as GenAIClient
from google.genai import types

from .constants import (
    ASSIGNMENT_LLM_CONCURRENCY,
    CENTROID_MERGE_THRESHOLD,
    CLUSTER_DESCRIPTION_MODEL,
    CLUSTER_LLM_CONCURRENCY,
    CLUSTER_REPRESENTATIVE_COUNT,
    COSINE_AUTO_ASSIGN_THRESHOLD,
    COSINE_LLM_ASSIGN_THRESHOLD,
    FAILED_PATTERNS_ASSIGNMENT_MIN_RATIO,
    FAILED_PATTERNS_EXTRACTION_MIN_RATIO,
    MAX_CLUSTER_SIZE_PCT,
    MAX_EXAMPLES_PER_PATTERN,
    PATTERN_MODEL,
    PATTERNS_ASSIGNMENT_CHUNK_SIZE,
    PATTERNS_EXTRACTION_MAX_TOKENS,
    SUMMARY_TEMPERATURE,
    USE_EMBEDDING_CLUSTERING,
)
from .summary_models import (
    ExtractedPattern,
    KeyAction,
    PatternExample,
    PatternReport,
    SingleSessionSummary,
)

logger = logging.getLogger(__name__)

# Rough token estimation: 1 token ≈ 4 chars for English text
_CHARS_PER_TOKEN = 4


# ---------------------------------------------------------------------------
# Prompts — LLM-only pipeline (fallback)
# ---------------------------------------------------------------------------

PATTERNS_EXTRACTION_SYSTEM = """\
Review multiple user session summaries to find recurring patterns. Each summary \
describes a single user session's timeline, key actions, issues, and outcome.

Extract cross-session patterns: recurring problems, common failure points, or \
repeated user confusion. Focus on issues that appear in MULTIPLE sessions."""

PATTERNS_EXTRACTION_PROMPT = """\
Below are session summaries. Each is a JSON object with segments, key_actions
(with exception/confusion/abandonment flags), segment_outcomes, and
session_outcome.

<session_summaries>
{summaries_json}
</session_summaries>

Extract recurring patterns. Return JSON:
```json
{{
  "patterns": [
    {{
      "pattern_id": "p1",
      "name": "[Feature Area] — [General user impact]",
      "description": "What users collectively experience, referencing actual pages and actions",
      "severity": "critical|warning|info",
      "pattern_type": "exception|confusion|abandonment|performance"
    }}
  ]
}}
```

Rules:
- Only include patterns that appear in 2+ sessions.
- Name formula: [Feature Area] — [General user impact]. Max 8 words.
  Feature Area = human-readable product area inferred from URLs and session actions.
  General user impact = what users collectively experience (not specific UI elements).
  Good: "Onboarding — Users unable to complete setup"
  Good: "Test Creation — Users drop off before saving"
  Bad: "Onboarding — Unresponsive Next button" (too specific for a pattern)
  Bad: "UI Friction in Configuration Flows" (too vague, no feature area)
- Severity: critical = blocks primary goal, warning = degraded experience, info = minor.
- Max 15 patterns.
"""

PATTERNS_MERGE_SYSTEM = """\
Merge pattern lists extracted from different chunks of session data. \
Combine duplicates, keep the best description, and unify severity ratings."""

PATTERNS_MERGE_PROMPT = """\
Below are pattern lists from separate analysis chunks. Merge them into a single
deduplicated list. If two patterns describe the same issue, keep the better
description and the higher severity.

<pattern_chunks>
{chunks_json}
</pattern_chunks>

Return a single merged JSON:
```json
{{
  "patterns": [
    {{
      "pattern_id": "p1",
      "name": "[Feature Area] — [General user impact]",
      "description": "...",
      "severity": "...",
      "pattern_type": "..."
    }}
  ]
}}
```

Rules:
- Name formula: [Feature Area] — [General user impact]. Max 8 words.
  Good: "Onboarding — Users unable to complete setup"
  Bad: "UI Friction and Navigation Issues" (vague, no feature area)
- When merging, keep the best feature area from the sources.
- Max 15 patterns after merge.
"""

PATTERNS_ASSIGNMENT_SYSTEM = """\
Map specific session events to known patterns. For each session summary, \
identify which events match which patterns. Only assign a match when there \
is clear evidence."""

PATTERNS_ASSIGNMENT_PROMPT = """\
Known patterns:
<patterns>
{patterns_json}
</patterns>

Session summaries (with event IDs):
<summaries>
{summaries_json}
</summaries>

For each pattern, list matching events. Return JSON:
```json
{{
  "assignments": [
    {{
      "pattern_id": "p1",
      "matches": [
        {{
          "session_id": "...",
          "event_id": "...",
          "description": "Issue description: [Specific symptom] in [UI element]"
        }}
      ]
    }}
  ]
}}
```

Rules:
- Max 1 match per session per pattern (no duplicates from same session).
- Only include clear matches with explicit evidence.
- Description must name the specific issue for this session. Max 8 words.
  Good: "Unresponsive Create Test button"
  Good: "Users get stuck in Role Selection"
  Good: "No feedback after clicking Save"
  Bad: "Rageclick on Create Test button" (detection jargon)
  Bad: "UI friction in settings" (vague, no specific element)
- Never use: "rageclick", "dead click", "friction", "detected".
"""

# ---------------------------------------------------------------------------
# Prompts — Embedding + clustering pipeline
# ---------------------------------------------------------------------------

CLUSTER_DESCRIPTION_SYSTEM = """\
Given representative session summaries from a cluster of similar user sessions, \
identify the specific issue or behavior they share. Each summary is a JSON with \
segments, key_actions (with exception/confusion/abandonment flags), \
segment_outcomes, and session_outcome.

Focus on concrete actions, error states, and affected pages — not vague categories."""

CLUSTER_DESCRIPTION_PROMPT = """\
These {cluster_size} sessions were grouped by behavioral similarity.
Below are {rep_count} representative summaries from this cluster. Each is a \
JSON with segments (user flow steps), key_actions (with exception, confusion, \
and abandonment flags), segment_outcomes (success/failure per step), and \
session_outcome (overall result).

<representative_sessions>
{summaries_json}
</representative_sessions>

Name and describe the shared pattern. Return JSON:
```json
{{
  "pattern_id": "p{cluster_id}",
  "name": "[Feature Area] — [General user impact]",
  "description": "What users collectively experience, referencing actual pages and actions",
  "severity": "critical|warning|info",
  "pattern_type": "exception|confusion|abandonment|performance|success|exploration"
}}
```

Rules:
- Name formula: [Feature Area] — [General user impact]. Max 8 words.
  Feature Area = human-readable product area inferred from URLs and session actions.
  General user impact = what users collectively experience (not specific UI elements).
  Good: "Onboarding — Users unable to complete setup"
  Good: "Test Creation — Users drop off before saving"
  Good: "Credentials Settings — Users abandon configuration"
  Bad: "Onboarding — Unresponsive Next button" (too specific for a pattern)
  Bad: "UI Friction in Configuration Flows" (too vague, no feature area)
  Bad: "Onboarding UI Friction and Navigation Loops" (buzzword soup)
- Description must reference the actual pages, buttons, or actions from the session data.
- Severity: critical = blocks activation/onboarding/payment OR hits >{critical_pct}% of \
sessions, warning = causes task failure OR hits >{warning_pct}% of sessions, \
info = minor friction with workaround.
- If sessions completed their primary task with no friction flags, use \
pattern_type="success" and severity="info".
- "exploration" = users browsed without a clear task and had no issues.
- Only use exception/confusion/abandonment/performance when the session data shows \
clear friction signals (flagged key_actions or failed segment_outcomes).

Total sessions analyzed: {total_sessions}. This cluster contains {cluster_size} \
sessions ({pct:.0f}%).
"""

COSINE_DISAMBIGUATION_SYSTEM = """\
Map user sessions to known UX patterns. For each session, pick the best \
matching pattern from the candidates or respond "none" if no pattern fits. \
Identify the specific event that provides evidence for the match."""

COSINE_DISAMBIGUATION_PROMPT = """\
Candidate patterns (with one example each):
<candidate_patterns>
{patterns_json}
</candidate_patterns>

Sessions to classify:
<sessions>
{sessions_json}
</sessions>

For each session, pick the best matching pattern or "none". Return JSON:
```json
{{
  "assignments": [
    {{
      "session_id": "...",
      "pattern_id": "p1",
      "event_id": "the event_id from the session that provides evidence",
      "description": "Issue description: [Specific symptom] in [UI element]"
    }}
  ]
}}
```

Rules:
- Use "none" as pattern_id if no pattern genuinely matches.
- The event_id MUST be a real event_id from the session summary.
- Max 1 assignment per session.
- Description must name the specific issue for this session. Max 8 words.
  Good: "Unresponsive Create Test button"
  Good: "Users get stuck in Role Selection"
  Good: "No feedback after clicking Save"
  Bad: "Rageclick on Create Test button" (detection jargon)
  Bad: "UI friction in settings" (vague, no specific element)
- Never use: "rageclick", "dead click", "friction", "detected".
"""

PATTERN_REVIEW_SYSTEM = """\
Merge and deduplicate a list of UX patterns extracted from user session \
clusters. Each pattern has a name, description, severity, type, affected \
session count, and example_sessions (truncated session summaries showing \
what actually happened). Combine duplicates while keeping the most specific, \
actionable name."""

PATTERN_REVIEW_PROMPT = """\
Review these {pattern_count} patterns extracted from {total_sessions} user sessions. \
Each pattern includes example_sessions — short excerpts from real session summaries \
that show the concrete user actions behind the pattern.

<patterns>
{patterns_json}
</patterns>

Merge rules:
1. MERGE patterns that describe the same friction in the same functional area \
(e.g., two patterns about rageclicks during onboarding with similar signals).
2. MERGE patterns with the same behavior type at the same severity with only \
cosmetic description differences (e.g., "Rageclicks on settings page" and \
"Settings buttons unresponsive" should become one pattern).
3. CONSOLIDATE success/exploration patterns into max 3-4 groups by lifecycle \
stage: onboarding, configuration, execution/review, admin.
4. DO NOT merge patterns that describe genuinely different issues, even if they \
share a severity level.

Naming rules for merged patterns:
- Use formula: [Feature Area] — [General user impact]. Max 8 words.
  Good: "Onboarding — Users unable to complete setup"
  Good: "Test Creation — Users drop off before saving"
  Bad: "UI Friction and Navigation Issues" (vague, no feature area)
  Bad: "Onboarding — Unresponsive Next button" (too specific for a pattern)
- When merging, keep the best feature area from the sources. \
Never generalize into vague terms like "Configuration Friction" or "Navigation Loops".

Return JSON:
```json
{{
  "merge_actions": [
    {{
      "source_pattern_ids": ["p5", "p9"],
      "merged_name": "[Feature Area] — [General user impact]",
      "merged_description": "Combined description referencing actual pages and actions",
      "merged_severity": "warning",
      "merged_pattern_type": "abandonment"
    }}
  ],
  "keep_as_is": ["p1", "p3"]
}}
```

Every pattern_id must appear exactly once — either in a merge_actions.source_pattern_ids \
or in keep_as_is. If no merges are needed, return empty merge_actions."""


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

async def extract_patterns(
    gemini_client: GenAIClient,
    session_summaries: dict[str, SingleSessionSummary],
    session_metadata: dict[str, dict[str, Any]],
    model: str = PATTERN_MODEL,
    event_timestamps: Optional[dict[str, dict[str, int]]] = None,
    event_urls: Optional[dict[str, dict[str, str]]] = None,
    event_contexts: Optional[dict[str, dict[str, dict]]] = None,
    execution_mode: Optional[str] = None,
) -> PatternReport:
    """Run cross-session pattern extraction.

    Uses embedding + clustering by default. Falls back to LLM-only if the
    embedding pipeline fails or is disabled.
    """
    total = len(session_summaries)
    if total == 0:
        return PatternReport(sessions_analyzed=0, sessions_succeeded=0)

    use_embeddings = USE_EMBEDDING_CLUSTERING
    if execution_mode == "embeddings":
        use_embeddings = True
    elif execution_mode == "event_summary":
        use_embeddings = False

    if use_embeddings:
        try:
            return await _extract_patterns_embedding(
                gemini_client, session_summaries, session_metadata,
                event_timestamps=event_timestamps,
                event_urls=event_urls,
                event_contexts=event_contexts,
            )
        except Exception as exc:
            logger.warning(
                "Embedding pipeline failed, falling back to LLM-only: %s", exc,
                exc_info=True,
            )

    return await _extract_patterns_llm_only(
        gemini_client, session_summaries, session_metadata,
        model=model,
        event_timestamps=event_timestamps,
        event_urls=event_urls,
        event_contexts=event_contexts,
    )


# ===================================================================
# Strategy 1: Embedding + Clustering (default)
# ===================================================================

async def _extract_patterns_embedding(
    gemini_client: GenAIClient,
    session_summaries: dict[str, SingleSessionSummary],
    session_metadata: dict[str, dict[str, Any]],
    event_timestamps: Optional[dict[str, dict[str, int]]] = None,
    event_urls: Optional[dict[str, dict[str, str]]] = None,
    event_contexts: Optional[dict[str, dict[str, dict]]] = None,
) -> PatternReport:
    """Embedding-based pattern extraction: embed → cluster → describe → assign."""
    from .embedding_clusterer import (
        build_embedding_texts,
        cluster_sessions,
        filter_friction_sessions,
        generate_embeddings,
        select_representatives,
        split_large_clusters,
    )

    total = len(session_summaries)

    friction_summaries, success_ids = filter_friction_sessions(session_summaries)
    logger.info(
        "Embedding pipeline: %d friction / %d success sessions (success excluded)",
        len(friction_summaries), len(success_ids),
    )

    if not friction_summaries:
        return PatternReport(
            sessions_analyzed=total, sessions_succeeded=total,
            unmatched_session_ids=success_ids,
        )

    summary_strings = _summaries_to_strings(friction_summaries)

    # --- Phase 2: Embed + Cluster ---
    friction_count = len(friction_summaries)
    logger.info("Embedding pipeline: generating embeddings for %d sessions", friction_count)
    texts = build_embedding_texts(friction_summaries, event_contexts=event_contexts)
    embeddings = await generate_embeddings(gemini_client, texts)

    logger.info("Embedding pipeline: clustering %d sessions", friction_count)
    cluster_result = cluster_sessions(embeddings)

    # Issue 2: split oversized clusters
    cluster_result = split_large_clusters(cluster_result, MAX_CLUSTER_SIZE_PCT)

    # --- Phase 3: LLM-describe each cluster ---
    logger.info(
        "Embedding pipeline: describing %d clusters (%d outliers unmatched)",
        len(cluster_result.clusters),
        len(cluster_result.outliers),
    )

    # Map cluster_id → pattern dict (from LLM)
    cluster_patterns: dict[int, dict] = {}
    sem = asyncio.Semaphore(CLUSTER_LLM_CONCURRENCY)

    async def _describe_cluster(cid: int, sids: list[str]) -> tuple[int, Optional[dict]]:
        async with sem:
            try:
                reps = select_representatives(
                    sids, cluster_result.embeddings,
                    cluster_result.centroids[cid],
                    count=min(CLUSTER_REPRESENTATIVE_COUNT, len(sids)),
                )
                rep_summaries = {sid: summary_strings[sid] for sid in reps if sid in summary_strings}
                pct = (len(sids) / friction_count) * 100

                prompt = CLUSTER_DESCRIPTION_PROMPT.format(
                    cluster_size=len(sids),
                    rep_count=len(reps),
                    summaries_json=json.dumps(list(rep_summaries.values()), indent=2),
                    cluster_id=cid,
                    total_sessions=friction_count,
                    pct=pct,
                    critical_pct=10,
                    warning_pct=5,
                )
                raw = await _call_llm(
                    gemini_client, prompt, CLUSTER_DESCRIPTION_SYSTEM,
                    CLUSTER_DESCRIPTION_MODEL, span_name=f"describe_cluster_{cid}",
                )
                pattern = _parse_json(raw)
                if not pattern.get("pattern_id"):
                    pattern["pattern_id"] = f"p{cid}"
                return cid, pattern
            except Exception as exc:
                logger.warning("Failed to describe cluster %d: %s", cid, exc)
                return cid, None

    describe_tasks = [
        _describe_cluster(cid, sids)
        for cid, sids in cluster_result.clusters.items()
    ]
    describe_results = await asyncio.gather(*describe_tasks)
    for cid, pattern in describe_results:
        if pattern:
            cluster_patterns[cid] = pattern

    if not cluster_patterns:
        return PatternReport(
            sessions_analyzed=total, sessions_succeeded=total,
            unmatched_session_ids=cluster_result.outliers + success_ids,
        )

    # LLM reviewer consolidates duplicate/similar patterns
    cluster_patterns, cluster_result = await _review_patterns(
        gemini_client, cluster_patterns, cluster_result,
        texts, friction_count,
    )

    # Issue 4: merge duplicate patterns by centroid similarity
    cluster_patterns, cluster_result = _merge_similar_patterns(
        cluster_patterns, cluster_result, CENTROID_MERGE_THRESHOLD,
    )

    # Build pattern_id → cluster_id mapping
    pattern_to_cluster: dict[str, int] = {}
    all_patterns: list[dict] = []
    for cid, pattern in cluster_patterns.items():
        pid = pattern.get("pattern_id", f"p{cid}")
        pattern_to_cluster[pid] = cid
        all_patterns.append(pattern)

    # --- Phase 4: Assign evidence ---
    logger.info("Embedding pipeline: assigning evidence to %d patterns", len(all_patterns))
    assignments = await _assign_evidence_embedding(
        gemini_client=gemini_client,
        cluster_result=cluster_result,
        cluster_patterns=cluster_patterns,
        session_summaries=friction_summaries,
        summary_strings=summary_strings,
        pattern_to_cluster=pattern_to_cluster,
    )

    # Issue 5: enforce 1 session = 1 pattern
    assignments = _deduplicate_assignments(
        assignments, cluster_result.centroids, cluster_result.embeddings,
        pattern_to_cluster,
    )

    # Build final report using the shared builder
    patterns = _build_final_patterns(
        all_patterns, assignments, session_metadata,
        event_timestamps=event_timestamps,
        event_urls=event_urls,
        event_contexts=event_contexts,
    )
    return PatternReport(
        patterns=patterns,
        sessions_analyzed=total,
        sessions_succeeded=total,
        unmatched_session_ids=cluster_result.outliers + success_ids,
    )


async def _review_patterns(
    client: GenAIClient,
    cluster_patterns: dict[int, dict],
    cluster_result: "ClusterResult",
    embedding_texts: dict[str, str],
    total_sessions: int,
) -> tuple[dict[int, dict], "ClusterResult"]:
    """LLM reviewer consolidates duplicate/similar patterns in a single call."""
    import numpy as np
    from .embedding_clusterer import ClusterResult, select_representatives

    if len(cluster_patterns) <= 1:
        return cluster_patterns, cluster_result

    # Build pattern summaries for the reviewer
    pid_to_cid: dict[str, int] = {}
    review_input: list[dict] = []
    for cid, pattern in cluster_patterns.items():
        pid = pattern.get("pattern_id", f"p{cid}")
        pid_to_cid[pid] = cid
        sids = cluster_result.clusters.get(cid, [])

        reps = select_representatives(
            sids, cluster_result.embeddings,
            cluster_result.centroids[cid],
            count=min(4, len(sids)),
        ) if cid in cluster_result.centroids else sids[:4]
        examples = [embedding_texts[s] for s in reps if s in embedding_texts]

        review_input.append({
            "pattern_id": pid,
            "name": pattern.get("name", ""),
            "description": pattern.get("description", ""),
            "pattern_type": pattern.get("pattern_type", ""),
            "severity": pattern.get("severity", ""),
            "affected_session_count": len(sids),
            "example_sessions": examples,
        })

    try:
        prompt = PATTERN_REVIEW_PROMPT.format(
            pattern_count=len(review_input),
            total_sessions=total_sessions,
            patterns_json=json.dumps(review_input, indent=2),
        )
        raw = await _call_llm(
            client, prompt, PATTERN_REVIEW_SYSTEM,
            CLUSTER_DESCRIPTION_MODEL, span_name="review_patterns",
        )
        data = _parse_json(raw)
    except Exception as exc:
        logger.warning("Pattern review failed, skipping: %s", exc)
        return cluster_patterns, cluster_result

    merge_actions = data.get("merge_actions", [])
    if not merge_actions:
        logger.info("Pattern reviewer: no merges needed")
        return cluster_patterns, cluster_result

    # Execute merges
    new_cluster_patterns = dict(cluster_patterns)
    new_clusters = dict(cluster_result.clusters)
    merged_count = 0

    for action in merge_actions:
        source_pids = action.get("source_pattern_ids", [])
        if len(source_pids) < 2:
            continue

        # Resolve to cluster IDs
        source_cids = [pid_to_cid[p] for p in source_pids if p in pid_to_cid]
        if len(source_cids) < 2:
            continue

        # Pick largest cluster as target
        target_cid = max(source_cids, key=lambda c: len(new_clusters.get(c, [])))
        absorbed_cids = [c for c in source_cids if c != target_cid]

        # Combine session lists
        for ac in absorbed_cids:
            new_clusters.setdefault(target_cid, []).extend(new_clusters.pop(ac, []))
            new_cluster_patterns.pop(ac, None)

        # Update pattern with reviewer's merged name/description
        target_pattern = new_cluster_patterns.get(target_cid, {})
        target_pattern["name"] = action.get("merged_name", target_pattern.get("name", ""))
        target_pattern["description"] = action.get("merged_description", target_pattern.get("description", ""))
        if action.get("merged_severity"):
            target_pattern["severity"] = action["merged_severity"]
        if action.get("merged_pattern_type"):
            target_pattern["pattern_type"] = action["merged_pattern_type"]
        new_cluster_patterns[target_cid] = target_pattern

        merged_count += 1

    # Recompute centroids for merged clusters
    new_centroids: dict[int, np.ndarray] = {}
    for cid, sids in new_clusters.items():
        vecs = [cluster_result.embeddings[s] for s in sids if s in cluster_result.embeddings]
        if vecs:
            new_centroids[cid] = np.mean(vecs, axis=0)

    logger.info(
        "Pattern reviewer: %d merges → %d patterns (was %d)",
        merged_count, len(new_cluster_patterns), len(cluster_patterns),
    )

    return new_cluster_patterns, ClusterResult(
        clusters=new_clusters,
        outliers=cluster_result.outliers,
        centroids=new_centroids,
        embeddings=cluster_result.embeddings,
    )


async def _assign_evidence_embedding(
    gemini_client: GenAIClient,
    cluster_result: "ClusterResult",
    cluster_patterns: dict[int, dict],
    session_summaries: dict[str, SingleSessionSummary],
    summary_strings: dict[str, str],
    pattern_to_cluster: dict[str, int],
) -> dict[str, list[dict]]:
    """Assign every session to a pattern with event-level evidence.

    Two passes:
    1. Cosine auto-assign (> 0.85 similarity to centroid)
    2. LLM disambiguation (0.60 - 0.85 similarity)
    Outliers are left unmatched (no fake pattern invention).
    """
    from .embedding_clusterer import cosine_similarity_to_centroids

    assignments: dict[str, list[dict]] = {}
    ambiguous_sessions: list[tuple[str, list[tuple[int, float]]]] = []
    outlier_set = set(cluster_result.outliers)

    # --- Pass 1: Cosine auto-assign ---
    for sid in session_summaries:
        if sid not in cluster_result.embeddings or sid in outlier_set:
            continue

        ranked = cosine_similarity_to_centroids(
            cluster_result.embeddings[sid],
            cluster_result.centroids,
        )
        if not ranked:
            continue

        best_cid, best_score = ranked[0]

        if best_score >= COSINE_AUTO_ASSIGN_THRESHOLD and best_cid in cluster_patterns:
            pattern = cluster_patterns[best_cid]
            pid = pattern.get("pattern_id", f"p{best_cid}")
            ptype = pattern.get("pattern_type", "exception")
            summary = session_summaries[sid]

            evidence = _select_evidence_action(summary, ptype)
            if evidence:
                _seg_idx, action = evidence
                assignments.setdefault(pid, []).append({
                    "session_id": sid,
                    "event_id": action.event_id,
                    "description": action.description,
                })
        elif best_score >= COSINE_LLM_ASSIGN_THRESHOLD:
            top_3 = [(cid, score) for cid, score in ranked[:3] if cid in cluster_patterns]
            if top_3:
                ambiguous_sessions.append((sid, top_3))

    auto_count = sum(len(v) for v in assignments.values())
    logger.info(
        "Embedding pipeline: auto-assigned %d sessions, %d ambiguous, %d outliers (unmatched)",
        auto_count,
        len(ambiguous_sessions),
        len(cluster_result.outliers),
    )

    # --- Pass 2: LLM disambiguation for ambiguous sessions ---
    if ambiguous_sessions:
        llm_assignments = await _disambiguate_with_llm(
            gemini_client, ambiguous_sessions, cluster_patterns,
            summary_strings, session_summaries,
            cid_to_sids=cluster_result.clusters,
        )
        for pid, matches in llm_assignments.items():
            existing_sids = {m["session_id"] for m in assignments.get(pid, [])}
            for m in matches:
                if m["session_id"] not in existing_sids:
                    assignments.setdefault(pid, []).append(m)
                    existing_sids.add(m["session_id"])

    return assignments


async def _disambiguate_with_llm(
    client: GenAIClient,
    ambiguous_sessions: list[tuple[str, list[tuple[int, float]]]],
    cluster_patterns: dict[int, dict],
    summary_strings: dict[str, str],
    session_summaries: dict[str, SingleSessionSummary],
    cid_to_sids: Optional[dict[int, list[str]]] = None,
) -> dict[str, list[dict]]:
    """LLM disambiguation for sessions with cosine 0.60-0.85."""
    sem = asyncio.Semaphore(ASSIGNMENT_LLM_CONCURRENCY)
    all_assignments: dict[str, list[dict]] = {}
    chunk_size = 20  # sessions per LLM call

    async def _disambiguate_chunk(chunk: list[tuple[str, list[tuple[int, float]]]]) -> dict[str, list[dict]]:
        async with sem:
            # Build candidate patterns with one example summary each
            candidate_cids: set[int] = set()
            for _sid, candidates in chunk:
                for cid, _score in candidates:
                    candidate_cids.add(cid)

            patterns_for_prompt = []
            for cid in candidate_cids:
                if cid not in cluster_patterns:
                    continue
                p = dict(cluster_patterns[cid])
                cluster_sids = cid_to_sids.get(cid, []) if cid_to_sids else []
                example_sids = [s for s in cluster_sids if s in summary_strings][:1]
                if example_sids:
                    p["example_summary"] = summary_strings[example_sids[0]][:500]
                patterns_for_prompt.append(p)

            sessions_for_prompt = []
            for sid, _candidates in chunk:
                if sid in summary_strings:
                    sessions_for_prompt.append(summary_strings[sid])

            try:
                prompt = COSINE_DISAMBIGUATION_PROMPT.format(
                    patterns_json=json.dumps(patterns_for_prompt, indent=2),
                    sessions_json=json.dumps(sessions_for_prompt, indent=2),
                )
                raw = await _call_llm(
                    client, prompt, COSINE_DISAMBIGUATION_SYSTEM,
                    CLUSTER_DESCRIPTION_MODEL, span_name="disambiguate_sessions",
                )
                data = _parse_json(raw)
                result: dict[str, list[dict]] = {}
                for a in data.get("assignments", []):
                    pid = a.get("pattern_id", "")
                    if pid and pid != "none":
                        result.setdefault(pid, []).append({
                            "session_id": a.get("session_id", ""),
                            "event_id": a.get("event_id", ""),
                            "description": a.get("description", ""),
                        })
                return result
            except Exception as exc:
                logger.warning("Disambiguation chunk failed: %s", exc)
                return {}

    # Split into chunks and run in parallel
    chunks = [
        ambiguous_sessions[i:i + chunk_size]
        for i in range(0, len(ambiguous_sessions), chunk_size)
    ]
    results = await asyncio.gather(*[_disambiguate_chunk(c) for c in chunks])

    for chunk_result in results:
        for pid, matches in chunk_result.items():
            seen = {m["session_id"] for m in all_assignments.get(pid, [])}
            for m in matches:
                if m["session_id"] not in seen:
                    all_assignments.setdefault(pid, []).append(m)
                    seen.add(m["session_id"])

    return all_assignments


def _merge_similar_patterns(
    cluster_patterns: dict[int, dict],
    cluster_result: "ClusterResult",
    threshold: float,
) -> tuple[dict[int, dict], "ClusterResult"]:
    """Merge clusters whose centroids exceed cosine similarity threshold.

    Keeps the larger cluster's description. Combines session lists and
    recomputes centroids.
    """
    import numpy as np
    from sklearn.metrics.pairwise import cosine_similarity
    from .embedding_clusterer import ClusterResult

    cids = list(cluster_patterns.keys())
    if len(cids) < 2:
        return cluster_patterns, cluster_result

    # Build centroid matrix
    centroid_matrix = np.stack([cluster_result.centroids[c] for c in cids])
    sim_matrix = cosine_similarity(centroid_matrix)

    # Union-find for transitive merges
    parent: dict[int, int] = {c: c for c in cids}

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i in range(len(cids)):
        for j in range(i + 1, len(cids)):
            if sim_matrix[i][j] >= threshold:
                ri, rj = find(cids[i]), find(cids[j])
                if ri != rj:
                    # Merge smaller into larger
                    size_i = len(cluster_result.clusters.get(ri, []))
                    size_j = len(cluster_result.clusters.get(rj, []))
                    if size_i >= size_j:
                        parent[rj] = ri
                    else:
                        parent[ri] = rj

    # Group clusters by root
    groups: dict[int, list[int]] = {}
    for c in cids:
        root = find(c)
        groups.setdefault(root, []).append(c)

    merged_count = sum(1 for g in groups.values() if len(g) > 1)
    if merged_count == 0:
        return cluster_patterns, cluster_result

    new_cluster_patterns: dict[int, dict] = {}
    new_clusters: dict[int, list[str]] = {}

    for root, members in groups.items():
        # Keep the largest member's description
        largest = max(members, key=lambda c: len(cluster_result.clusters.get(c, [])))
        new_cluster_patterns[root] = cluster_patterns[largest]

        # Combine session lists
        combined_sids: list[str] = []
        for c in members:
            combined_sids.extend(cluster_result.clusters.get(c, []))
        new_clusters[root] = combined_sids

    # Recompute centroids
    new_centroids: dict[int, np.ndarray] = {}
    for cid, sids in new_clusters.items():
        vecs = [cluster_result.embeddings[s] for s in sids if s in cluster_result.embeddings]
        if vecs:
            new_centroids[cid] = np.mean(vecs, axis=0)

    logger.info("Merged %d cluster pairs → %d patterns", merged_count, len(new_cluster_patterns))

    new_result = ClusterResult(
        clusters=new_clusters,
        outliers=cluster_result.outliers,
        centroids=new_centroids,
        embeddings=cluster_result.embeddings,
    )
    return new_cluster_patterns, new_result


def _deduplicate_assignments(
    assignments: dict[str, list[dict]],
    centroids: dict[int, "NDArray"],
    embeddings: dict[str, "NDArray"],
    pattern_to_cluster: dict[str, int],
) -> dict[str, list[dict]]:
    """Enforce 1 session = 1 pattern. Highest cosine similarity wins."""
    from .embedding_clusterer import cosine_similarity_to_centroids

    # Build session → [(pid, match_dict)] index
    session_patterns: dict[str, list[tuple[str, dict]]] = {}
    for pid, matches in assignments.items():
        for m in matches:
            sid = m.get("session_id", "")
            if sid:
                session_patterns.setdefault(sid, []).append((pid, m))

    # Find sessions in multiple patterns
    multi = {sid: pms for sid, pms in session_patterns.items() if len(pms) > 1}
    if not multi:
        return assignments

    # For each multi-assigned session, keep best cosine match
    to_remove: dict[str, set[str]] = {}  # pid → {session_ids to remove}
    for sid, pms in multi.items():
        if sid not in embeddings:
            continue
        ranked = cosine_similarity_to_centroids(embeddings[sid], centroids)
        cid_scores = {cid: score for cid, score in ranked}

        best_pid = None
        best_score = -1.0
        for pid, _ in pms:
            cid = pattern_to_cluster.get(pid)
            score = cid_scores.get(cid, 0.0) if cid is not None else 0.0
            if score > best_score:
                best_score = score
                best_pid = pid

        for pid, _ in pms:
            if pid != best_pid:
                to_remove.setdefault(pid, set()).add(sid)

    if not to_remove:
        return assignments

    deduped: dict[str, list[dict]] = {}
    removed = 0
    for pid, matches in assignments.items():
        remove_sids = to_remove.get(pid, set())
        filtered = [m for m in matches if m.get("session_id", "") not in remove_sids]
        removed += len(matches) - len(filtered)
        if filtered:
            deduped[pid] = filtered

    logger.info("Deduplicated assignments: removed %d cross-pattern duplicates", removed)
    return deduped


def _select_evidence_action(
    summary: SingleSessionSummary,
    pattern_type: str,
) -> Optional[tuple[int, KeyAction]]:
    """Pick the most relevant key_action as evidence for a pattern type."""
    # Success/exploration patterns have no friction flags — skip to first action
    if pattern_type in ("success", "exploration"):
        for seg in summary.segments:
            if seg.key_actions:
                return (seg.index, seg.key_actions[0])
        return None

    # Priority 1: matching flag
    for seg in summary.segments:
        for action in seg.key_actions:
            if pattern_type == "exception" and action.exception:
                return (seg.index, action)
            if pattern_type == "confusion" and action.confusion:
                return (seg.index, action)
            if pattern_type == "abandonment" and action.abandonment:
                return (seg.index, action)

    # Priority 2: any flagged action
    for seg in summary.segments:
        for action in seg.key_actions:
            if action.exception or action.confusion or action.abandonment:
                return (seg.index, action)

    # Priority 3: first action
    for seg in summary.segments:
        if seg.key_actions:
            return (seg.index, seg.key_actions[0])

    return None


# ===================================================================
# Strategy 2: LLM-only (fallback)
# ===================================================================

async def _extract_patterns_llm_only(
    gemini_client: GenAIClient,
    session_summaries: dict[str, SingleSessionSummary],
    session_metadata: dict[str, dict[str, Any]],
    model: str = PATTERN_MODEL,
    event_timestamps: Optional[dict[str, dict[str, int]]] = None,
    event_urls: Optional[dict[str, dict[str, str]]] = None,
    event_contexts: Optional[dict[str, dict[str, dict]]] = None,
) -> PatternReport:
    """Original LLM-only pattern extraction (phases B/C/D)."""
    session_ids = list(session_summaries.keys())
    total = len(session_ids)

    # Phase B: extract patterns from chunks
    summary_strings = _summaries_to_strings(session_summaries)
    chunks = _split_into_token_chunks(summary_strings, session_ids)
    logger.info("LLM-only pattern extraction: %d sessions split into %d chunks", total, len(chunks))

    chunk_patterns: list[list[dict]] = []
    for i, (chunk_ids, chunk_strs) in enumerate(chunks):
        try:
            patterns = await _extract_patterns_from_chunk(
                gemini_client, chunk_strs, model,
            )
            chunk_patterns.append(patterns)
            logger.info("Chunk %d/%d: extracted %d patterns", i + 1, len(chunks), len(patterns))
        except Exception as exc:
            logger.warning("Chunk %d/%d: extraction failed — %s", i + 1, len(chunks), exc)

    success_ratio = len(chunk_patterns) / len(chunks) if chunks else 0
    if success_ratio < FAILED_PATTERNS_EXTRACTION_MIN_RATIO:
        logger.error(
            "Pattern extraction: too many chunks failed (%.0f%% < %.0f%% threshold)",
            success_ratio * 100, FAILED_PATTERNS_EXTRACTION_MIN_RATIO * 100,
        )
        return PatternReport(sessions_analyzed=total, sessions_succeeded=0)

    # Phase C: merge patterns across chunks
    if len(chunk_patterns) > 1:
        merged_patterns = await _merge_patterns(gemini_client, chunk_patterns, model)
    elif chunk_patterns:
        merged_patterns = chunk_patterns[0]
    else:
        merged_patterns = []

    if not merged_patterns:
        return PatternReport(sessions_analyzed=total, sessions_succeeded=total)

    # Phase D: assign examples to patterns
    assignments = await _assign_examples(
        gemini_client, merged_patterns, summary_strings, session_ids, model,
    )

    # Build final report
    patterns = _build_final_patterns(
        merged_patterns, assignments, session_metadata,
        event_timestamps=event_timestamps,
        event_urls=event_urls,
        event_contexts=event_contexts,
    )
    return PatternReport(
        patterns=patterns,
        sessions_analyzed=total,
        sessions_succeeded=total,
    )


# ---------------------------------------------------------------------------
# LLM-only helpers (Phases B, C, D)
# ---------------------------------------------------------------------------

def _summaries_to_strings(
    summaries: dict[str, SingleSessionSummary],
) -> dict[str, str]:
    result: dict[str, str] = {}
    for sid, summary in summaries.items():
        data = summary.model_dump(mode="json", exclude_none=True)
        data["session_id"] = sid
        result[sid] = json.dumps(data)
    return result


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // _CHARS_PER_TOKEN)


def _split_into_token_chunks(
    summary_strings: dict[str, str],
    session_ids: list[str],
) -> list[tuple[list[str], list[str]]]:
    """Split session summaries into chunks that fit within token budget."""
    base_tokens = _estimate_tokens(PATTERNS_EXTRACTION_PROMPT + PATTERNS_EXTRACTION_SYSTEM)
    chunks: list[tuple[list[str], list[str]]] = []
    current_ids: list[str] = []
    current_strs: list[str] = []
    current_tokens = base_tokens

    for sid in session_ids:
        s = summary_strings.get(sid, "")
        tokens = _estimate_tokens(s)
        if current_tokens + tokens > PATTERNS_EXTRACTION_MAX_TOKENS and current_ids:
            chunks.append((current_ids, current_strs))
            current_ids = []
            current_strs = []
            current_tokens = base_tokens
        current_ids.append(sid)
        current_strs.append(s)
        current_tokens += tokens

    if current_ids:
        chunks.append((current_ids, current_strs))
    return chunks


async def _extract_patterns_from_chunk(
    client: GenAIClient,
    summary_strings: list[str],
    model: str,
) -> list[dict]:
    prompt = PATTERNS_EXTRACTION_PROMPT.format(
        summaries_json="\n".join(summary_strings),
    )
    raw = await _call_llm(client, prompt, PATTERNS_EXTRACTION_SYSTEM, model, span_name="extract_patterns_chunk")
    data = _parse_json(raw)
    return data.get("patterns", [])


async def _merge_patterns(
    client: GenAIClient,
    chunk_patterns: list[list[dict]],
    model: str,
) -> list[dict]:
    prompt = PATTERNS_MERGE_PROMPT.format(
        chunks_json=json.dumps(chunk_patterns, indent=2),
    )
    raw = await _call_llm(client, prompt, PATTERNS_MERGE_SYSTEM, model, span_name="merge_patterns")
    data = _parse_json(raw)
    return data.get("patterns", [])


async def _assign_examples(
    client: GenAIClient,
    patterns: list[dict],
    summary_strings: dict[str, str],
    session_ids: list[str],
    model: str,
) -> dict[str, list[dict]]:
    """Assign events to patterns in chunks of PATTERNS_ASSIGNMENT_CHUNK_SIZE."""
    all_assignments: dict[str, list[dict]] = {}

    id_chunks = [
        session_ids[i:i + PATTERNS_ASSIGNMENT_CHUNK_SIZE]
        for i in range(0, len(session_ids), PATTERNS_ASSIGNMENT_CHUNK_SIZE)
    ]

    success_count = 0
    for chunk_ids in id_chunks:
        chunk_strs = [summary_strings[sid] for sid in chunk_ids if sid in summary_strings]
        try:
            result = await _assign_chunk(client, patterns, chunk_strs, model)
            for assignment in result:
                pid = assignment.get("pattern_id", "")
                matches = assignment.get("matches", [])
                if pid not in all_assignments:
                    all_assignments[pid] = []
                # Enforce 1 example per session per pattern
                seen_sessions: set[str] = {
                    m.get("session_id", "") for m in all_assignments[pid]
                }
                for match in matches:
                    sid = match.get("session_id", "")
                    if sid and sid not in seen_sessions:
                        all_assignments[pid].append(match)
                        seen_sessions.add(sid)
            success_count += 1
        except Exception as exc:
            logger.warning("Pattern assignment chunk failed: %s", exc)

    if id_chunks:
        ratio = success_count / len(id_chunks)
        if ratio < FAILED_PATTERNS_ASSIGNMENT_MIN_RATIO:
            logger.warning(
                "Pattern assignment: %.0f%% chunks failed (threshold %.0f%%)",
                (1 - ratio) * 100, (1 - FAILED_PATTERNS_ASSIGNMENT_MIN_RATIO) * 100,
            )

    return all_assignments


async def _assign_chunk(
    client: GenAIClient,
    patterns: list[dict],
    summary_strings: list[str],
    model: str,
) -> list[dict]:
    prompt = PATTERNS_ASSIGNMENT_PROMPT.format(
        patterns_json=json.dumps(patterns, indent=2),
        summaries_json="\n".join(summary_strings),
    )
    raw = await _call_llm(client, prompt, PATTERNS_ASSIGNMENT_SYSTEM, model, span_name="assign_pattern_examples")
    data = _parse_json(raw)
    return data.get("assignments", [])


# ---------------------------------------------------------------------------
# Shared: Build final patterns
# ---------------------------------------------------------------------------

def _build_final_patterns(
    raw_patterns: list[dict],
    assignments: dict[str, list[dict]],
    session_metadata: dict[str, dict[str, Any]],
    event_timestamps: Optional[dict[str, dict[str, int]]] = None,
    event_urls: Optional[dict[str, dict[str, str]]] = None,
    event_contexts: Optional[dict[str, dict[str, dict]]] = None,
) -> list[ExtractedPattern]:
    from datetime import datetime, timezone

    result: list[ExtractedPattern] = []
    for rp in raw_patterns:
        pid = rp.get("pattern_id", "")
        matches = assignments.get(pid, [])
        affected_sessions = {m.get("session_id") for m in matches if m.get("session_id")}

        examples: list[PatternExample] = []
        for m in matches:
            sid = m.get("session_id", "")
            eid = m.get("event_id", "")
            meta = session_metadata.get(sid, {})
            ctx = (event_contexts or {}).get(sid, {}).get(eid, {})

            # Resolve timestamp from preprocessed data
            ts_ms = (event_timestamps or {}).get(sid, {}).get(eid)
            timestamp_str = (
                datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc).isoformat()
                if ts_ms else None
            )

            # Compute replay_offset_ms
            session_start = meta.get("start_time")
            replay_offset_ms = None
            if ts_ms and session_start:
                try:
                    if isinstance(session_start, str):
                        dt = datetime.fromisoformat(session_start.replace("Z", "+00:00"))
                        start_ms = int(dt.timestamp() * 1000)
                    elif hasattr(session_start, "timestamp"):
                        start_ms = int(session_start.timestamp() * 1000)
                    else:
                        start_ms = None
                    if start_ms is not None:
                        replay_offset_ms = max(0, ts_ms - start_ms)
                except Exception:
                    pass

            # Per-event URL (fall back to session start_url)
            current_url = ctx.get("current_url") or meta.get("start_url")

            session_start_str = session_start if isinstance(session_start, str) else None

            examples.append(PatternExample(
                session_id=sid,
                event_id=eid,
                description=m.get("description", ""),
                timestamp=timestamp_str or session_start_str,
                session_start_time=session_start_str,
                replay_offset_ms=replay_offset_ms,
                current_url=current_url,
                element_tag=ctx.get("element_tag"),
                element_text=ctx.get("element_text"),
                element_ids=ctx.get("element_ids"),
                event_type=ctx.get("event_type"),
                distinct_id=meta.get("distinct_id"),
                person_display=meta.get("person_display"),
                replay_url=meta.get("replay_url"),
            ))

        # Cap examples per pattern
        examples = examples[:MAX_EXAMPLES_PER_PATTERN]

        result.append(ExtractedPattern(
            pattern_id=pid or hashlib.sha256(rp.get("name", "").encode()).hexdigest()[:8],
            name=rp.get("name", "Unknown pattern"),
            description=rp.get("description", ""),
            severity=rp.get("severity", "warning"),
            pattern_type=rp.get("pattern_type", "exception"),
            affected_session_count=len(affected_sessions),
            total_example_count=len(examples),
            examples=examples,
        ))

    # Sort: issues first (by severity desc), then success/exploration
    result.sort(key=lambda p: (_type_rank(p.pattern_type), _severity_rank(p.severity)), reverse=True)
    return result


_SEVERITY_ORDER = {"critical": 3, "warning": 2, "info": 1}
_TYPE_ORDER = {
    "exception": 1, "confusion": 1, "abandonment": 1, "performance": 1,
    "success": 0, "exploration": 0,
}


def _severity_rank(s: str) -> int:
    return _SEVERITY_ORDER.get(s, 0)


def _type_rank(t: str) -> int:
    return _TYPE_ORDER.get(t, 0)


# ---------------------------------------------------------------------------
# LLM helpers
# ---------------------------------------------------------------------------

_LLM_MAX_RETRIES = 3


async def _call_llm(
    client: GenAIClient,
    prompt: str,
    system: str,
    model: str,
    span_name: str = "llm_call",
) -> str:
    from app.services.llm_client import start_span

    with start_span(name=span_name):
        for attempt in range(_LLM_MAX_RETRIES):
            try:
                response = await asyncio.to_thread(
                    client.models.generate_content,
                    model=model,
                    contents=[prompt],
                    config=types.GenerateContentConfig(
                        temperature=SUMMARY_TEMPERATURE,
                        system_instruction=system,
                        response_mime_type="application/json",
                    ),
                )
                return response.text or ""
            except Exception:
                if attempt == _LLM_MAX_RETRIES - 1:
                    raise
                delay = 2 ** attempt
                logger.warning(
                    "%s: attempt %d/%d failed, retrying in %ds",
                    span_name, attempt + 1, _LLM_MAX_RETRIES, delay,
                )
                await asyncio.sleep(delay)
        raise RuntimeError("unreachable")


def _parse_json(raw: str) -> dict:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[-1].rsplit("```", 1)[0]
    return json.loads(cleaned)
