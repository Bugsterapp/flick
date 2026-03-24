"""Cross-session pattern extraction (4-phase chunked pipeline).

Phase A — Individual session summaries (already produced by session_summarizer)
Phase B — Extract patterns from summary chunks (token-budget aware)
Phase C — Merge / deduplicate patterns across chunks
Phase D — Assign concrete session examples back to each pattern
         (1 example per session per pattern to avoid inflation)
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
    FAILED_PATTERNS_ASSIGNMENT_MIN_RATIO,
    FAILED_PATTERNS_EXTRACTION_MIN_RATIO,
    PATTERN_MODEL,
    PATTERNS_ASSIGNMENT_CHUNK_SIZE,
    PATTERNS_EXTRACTION_MAX_TOKENS,
    SUMMARY_TEMPERATURE,
)
from .summary_models import (
    ExtractedPattern,
    PatternExample,
    PatternReport,
    SingleSessionSummary,
)

logger = logging.getLogger(__name__)

# Rough token estimation: 1 token ≈ 4 chars for English text
_CHARS_PER_TOKEN = 4


# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------

PATTERNS_EXTRACTION_SYSTEM = """\
You are a senior QA analyst reviewing multiple user session summaries to find
recurring patterns. Each summary describes a single user session's timeline,
key actions, issues, and outcome.

Extract cross-session patterns: recurring problems, common failure points, or
repeated user confusion. Focus on issues that appear in MULTIPLE sessions.
"""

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
      "name": "Short descriptive name",
      "description": "What the pattern is and its impact",
      "severity": "critical|warning|info",
      "pattern_type": "exception|confusion|abandonment|performance"
    }}
  ]
}}
```

Rules:
- Only include patterns that appear in 2+ sessions.
- Be specific: "Checkout payment form timeout" not "Users had errors".
- Severity: critical = blocks primary goal, warning = degraded experience, info = minor.
- Max 15 patterns.
"""

PATTERNS_MERGE_SYSTEM = """\
You are merging pattern lists extracted from different chunks of session data.
Combine duplicates, keep the best description, and unify severity ratings.
"""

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
      "name": "...",
      "description": "...",
      "severity": "...",
      "pattern_type": "..."
    }}
  ]
}}
```

Max 15 patterns after merge.
"""

PATTERNS_ASSIGNMENT_SYSTEM = """\
You are mapping specific session events to known patterns. For each session
summary, identify which events match which patterns. Only assign a match when
there is clear evidence.
"""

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
          "description": "Brief description of what happened"
        }}
      ]
    }}
  ]
}}
```

Rules:
- Max 1 match per session per pattern (no duplicates from same session).
- Only include clear matches with explicit evidence.
"""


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
) -> PatternReport:
    """Run the full 4-phase pattern extraction pipeline.

    ``session_summaries``: mapping of session_id -> SingleSessionSummary
    ``session_metadata``: mapping of session_id -> {replay_url, distinct_id, ...}
    ``event_timestamps``: mapping of session_id -> {event_id -> epoch_ms}
    ``event_urls``: mapping of session_id -> {url_alias -> real_url}
    ``event_contexts``: mapping of session_id -> {event_id -> {url, tag, text, ids, event_type}}
    """
    session_ids = list(session_summaries.keys())
    total = len(session_ids)

    if total == 0:
        return PatternReport(sessions_analyzed=0, sessions_succeeded=0)

    # Phase B: extract patterns from chunks
    summary_strings = _summaries_to_strings(session_summaries)
    chunks = _split_into_token_chunks(summary_strings, session_ids)
    logger.info("Pattern extraction: %d sessions split into %d chunks", total, len(chunks))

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
# Phase B: Extract from chunks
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


# ---------------------------------------------------------------------------
# Phase C: Merge
# ---------------------------------------------------------------------------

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


# ---------------------------------------------------------------------------
# Phase D: Assign examples
# ---------------------------------------------------------------------------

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
# Build final patterns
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

            examples.append(PatternExample(
                session_id=sid,
                event_id=eid,
                description=m.get("description", ""),
                timestamp=timestamp_str,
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

    result.sort(key=lambda p: _severity_rank(p.severity), reverse=True)
    return result


_SEVERITY_ORDER = {"critical": 3, "warning": 2, "info": 1}


def _severity_rank(s: str) -> int:
    return _SEVERITY_ORDER.get(s, 0)


# ---------------------------------------------------------------------------
# LLM helpers
# ---------------------------------------------------------------------------

async def _call_llm(
    client: GenAIClient,
    prompt: str,
    system: str,
    model: str,
    span_name: str = "llm_call",
) -> str:
    from app.services.llm_client import start_span

    with start_span(name=span_name):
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


def _parse_json(raw: str) -> dict:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[-1].rsplit("```", 1)[0]
    return json.loads(cleaned)
