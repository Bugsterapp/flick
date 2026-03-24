"""Event preprocessing: noise filtering, aliasing, dedup, token optimisation.

Mirrors PostHog's approach of preparing minimal, aliased event data before
sending to the LLM so the context window is used efficiently.
"""

from __future__ import annotations

import hashlib
import logging
import re
from datetime import datetime
from typing import Any, Optional
from urllib.parse import urlparse, urlunparse

from .constants import (
    EXCEPTION_API_PATTERN,
    MAX_EXCEPTION_FINGERPRINT_DEPTH,
    MAX_EVENTS_PER_SESSION,
    SESSION_EVENTS_REPLAY_CUTOFF_MS,
)
from .summary_models import PreprocessedSession

logger = logging.getLogger(__name__)

_API_RE = re.compile(EXCEPTION_API_PATTERN, re.IGNORECASE)

# Columns we pass to the LLM (order matters — documented in the prompt)
LLM_COLUMNS = [
    "event_id",
    "event_index",
    "event",
    "timestamp",
    "elements_chain_href",
    "elements_chain_texts",
    "elements_chain_elements",
    "$window_id",
    "$current_url",
    "$event_type",
    "$elements_chain_ids",
    "$exception_types",
    "$exception_values",
]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def preprocess_session_events(
    session_id: str,
    events: list[dict[str, Any]],
    session_metadata: dict[str, Any],
) -> PreprocessedSession:
    """Filter, alias and serialise events for a single session.

    Returns a ``PreprocessedSession`` ready to be inserted into an LLM prompt.
    """
    start_time = session_metadata.get("start_time")
    end_time = session_metadata.get("end_time")
    start_ms = _parse_epoch_ms(start_time)
    end_ms = _parse_epoch_ms(end_time)

    filtered = _filter_events(events, start_ms, end_ms)
    if not filtered:
        return PreprocessedSession(
            session_id=session_id,
            events_csv="",
            metadata=_build_metadata(session_metadata),
        )

    capped = filtered[:MAX_EVENTS_PER_SESSION]

    url_mapping: dict[str, str] = {}
    url_reverse: dict[str, str] = {}
    window_mapping: dict[str, str] = {}
    window_reverse: dict[str, str] = {}
    event_ids_mapping: dict[str, str] = {}
    event_id_to_timestamp_ms: dict[str, int] = {}
    event_id_to_context: dict[str, dict[str, Any]] = {}

    # Sliding-window dedup: for each content_hash, track the last timestamp.
    # If a new event has the same content within DEDUP_WINDOW_MS, it's a
    # cross-window duplicate and is dropped.
    DEDUP_WINDOW_MS = 2000
    last_seen_ts: dict[str, int] = {}  # content_hash -> last timestamp_ms

    rows: list[list[str]] = []
    dedup_skipped = 0
    for idx, event in enumerate(capped):
        row, content_hash, ts_ms = _build_row(
            event, idx, session_id,
            url_mapping, url_reverse,
            window_mapping, window_reverse,
        )

        # Sliding window dedup: skip if same content was seen within 2s
        prev_ts = last_seen_ts.get(content_hash)
        if prev_ts is not None and ts_ms is not None and abs(ts_ms - prev_ts) <= DEDUP_WINDOW_MS:
            dedup_skipped += 1
            continue
        if ts_ms is not None:
            last_seen_ts[content_hash] = ts_ms

        event_id = row[0]
        event_uuid = event.get("uuid") or event.get("properties", {}).get("$insert_id", "")
        event_ids_mapping[event_id] = _full_event_id(session_id, str(event_uuid) or str(idx))

        if ts_ms is not None:
            event_id_to_timestamp_ms[event_id] = ts_ms

        # Per-event context for pattern enrichment (URL resolved from alias)
        url_alias = row[8]  # $current_url column (aliased)
        event_id_to_context[event_id] = {
            "current_url": url_reverse.get(url_alias) if url_alias else None,
            "element_tag": row[6] or None,    # elements_chain_elements
            "element_text": row[5] or None,   # elements_chain_texts
            "element_ids": row[10] or None,   # $elements_chain_ids
            "event_type": row[9] or None,     # $event_type
        }

        rows.append(row)

    header = ",".join(LLM_COLUMNS)
    csv_lines = [header] + [",".join(_csv_escape(c) for c in r) for r in rows]
    events_csv = "\n".join(csv_lines)

    logger.info(
        "Preprocess [%s]: %d events after filter, %d after dedup (%d skipped as cross-window dupes)",
        session_id, len(capped), len(rows), dedup_skipped,
    )

    return PreprocessedSession(
        session_id=session_id,
        events_csv=events_csv,
        url_mapping=url_reverse,
        window_mapping=window_reverse,
        event_ids_mapping=event_ids_mapping,
        event_id_to_timestamp_ms=event_id_to_timestamp_ms,
        event_id_to_context=event_id_to_context,
        event_count=len(rows),
        metadata=_build_metadata(session_metadata),
    )


# ---------------------------------------------------------------------------
# Noise filtering
# ---------------------------------------------------------------------------

def _filter_events(
    events: list[dict[str, Any]],
    session_start_ms: Optional[int],
    session_end_ms: Optional[int],
) -> list[dict[str, Any]]:
    """Drop noisy or out-of-range events before LLM sees them."""
    result: list[dict[str, Any]] = []
    past_start_cutoff = False

    for event in events:
        ts = _parse_epoch_ms(event.get("timestamp"))
        if ts is None:
            continue

        # Cutoff: skip events in first/last N ms of replay
        if session_start_ms is not None and not past_start_cutoff:
            if (ts - session_start_ms) <= SESSION_EVENTS_REPLAY_CUTOFF_MS:
                continue
            past_start_cutoff = True
        if session_end_ms is not None:
            if (session_end_ms - ts) <= SESSION_EVENTS_REPLAY_CUTOFF_MS:
                continue

        event_name = event.get("event", "")
        props = event.get("properties") or {}

        # Drop feature-flag noise
        if event_name == "$feature_flag_called":
            continue

        # Exceptions: only keep API-related or deep-stack ones
        if event_name == "$exception":
            if _should_skip_exception(props):
                continue

        # Generic events with no descriptive context
        if _should_skip_contextless_event(event_name, props):
            continue

        result.append(event)

    return result


def _should_skip_exception(props: dict[str, Any]) -> bool:
    """Return True if an exception event is likely noise (non-API JS error)."""
    sources = _json_list(props.get("$exception_sources"))
    values = _json_list(props.get("$exception_values"))
    functions = _json_list(props.get("$exception_functions"))
    fingerprint = _json_list(props.get("$exception_fingerprint_record"))

    msg_preview = str(props.get("$exception_message", ""))[:80]

    has_api_signal = (
        (functions and any(_API_RE.search(fn) for fn in functions if isinstance(fn, str)))
        or (sources and any(_API_RE.search(s) for s in sources if isinstance(s, str)))
        or (values and any(_API_RE.search(v) for v in values if isinstance(v, str)))
    )

    if has_api_signal:
        logger.debug("Exception KEPT (API signal): %s", msg_preview)
        return False

    # Deep stack traces are only kept if they also have an API signal.
    # Without this guard, noisy frontend errors (e.g. Monaco editor) with
    # deep stacks would bypass the filter.
    logger.debug("Exception SKIPPED (no API signal, fingerprint=%d): %s", len(fingerprint), msg_preview)
    return True


def _should_skip_contextless_event(event_name: str, props: dict[str, Any]) -> bool:
    """Skip generic events that carry no useful text/element context."""
    if any(sep in event_name for sep in (" ", ".", "_")):
        return False
    if event_name.startswith("$") and event_name != "$autocapture":
        return False

    texts = props.get("$el_text") or props.get("elements_chain_texts")
    href = props.get("$href") or props.get("elements_chain_href")
    el_ids = props.get("$elements_chain_ids")

    if texts or href or el_ids:
        return False

    return True


# ---------------------------------------------------------------------------
# Row building with aliasing
# ---------------------------------------------------------------------------

def _build_row(
    event: dict[str, Any],
    index: int,
    session_id: str,
    url_mapping: dict[str, str],
    url_reverse: dict[str, str],
    window_mapping: dict[str, str],
    window_reverse: dict[str, str],
) -> tuple[list[str], str, Optional[int]]:
    """Build a CSV row for one event. Returns (row, content_hash, ts_ms)."""
    props = event.get("properties") or {}
    event_name = event.get("event", "")
    timestamp_raw = event.get("timestamp", "")

    if isinstance(timestamp_raw, datetime):
        timestamp_str = timestamp_raw.isoformat()
    else:
        timestamp_str = str(timestamp_raw)

    current_url = props.get("$current_url") or ""
    window_id = props.get("$window_id") or ""

    url_alias = _alias(current_url, "url", url_mapping, url_reverse) if current_url else ""
    win_alias = _alias(window_id, "window", window_mapping, window_reverse) if window_id else ""

    exception_types = props.get("$exception_types", "")
    exception_values = props.get("$exception_message") or props.get("$exception_values", "")
    if isinstance(exception_values, list):
        exception_values = "; ".join(str(v) for v in exception_values[:3])
    elif not isinstance(exception_values, str):
        exception_values = str(exception_values) if exception_values else ""

    el_text = str(props.get("$el_text") or props.get("elements_chain_texts") or "")
    el_href = str(props.get("$href") or props.get("elements_chain_href") or "")
    el_tag = str(props.get("tag_name") or props.get("elements_chain_elements") or "")
    event_type = str(props.get("$event_type", ""))
    el_ids = str(props.get("$elements_chain_ids", ""))
    exc_types_str = str(exception_types) if exception_types else ""
    exc_values_str = str(exception_values)[:300] if exception_values else ""

    row_content = [
        "",  # placeholder for event_id
        str(index),
        event_name,
        timestamp_str,
        el_href,
        el_text,
        el_tag,
        win_alias,
        url_alias,
        event_type,
        el_ids,
        exc_types_str,
        exc_values_str,
    ]

    # Content hash for dedup: excludes window_id, event_index, and timestamp.
    # Timestamp-based dedup happens separately via sliding window in the caller.
    content_parts = [
        event_name,
        el_href,
        el_text,
        el_tag,
        url_alias,
        event_type,
        el_ids,
        exc_types_str,
        exc_values_str,
    ]
    content_hash = _deterministic_hex(content_parts)
    row_content[0] = content_hash[:8]

    ts_ms = _parse_epoch_ms(timestamp_raw)
    return row_content, content_hash, ts_ms


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _alias(
    value: str,
    prefix: str,
    forward: dict[str, str],
    reverse: dict[str, str],
) -> str:
    if value in forward:
        return forward[value]
    alias = f"{prefix}_{len(forward) + 1}"
    forward[value] = alias
    reverse[alias] = value
    return alias


def _deterministic_hex(parts: list[str]) -> str:
    joined = "|".join(parts)
    return hashlib.sha256(joined.encode()).hexdigest()[:16]


def _full_event_id(session_id: str, event_uuid: str) -> str:
    return hashlib.sha256(f"{session_id}:{event_uuid}".encode()).hexdigest()[:16]


def _csv_escape(value: str) -> str:
    if not value:
        return ""
    if any(c in value for c in (",", '"', "\n", "\r")):
        return '"' + value.replace('"', '""') + '"'
    return value


def _parse_epoch_ms(ts: Any) -> Optional[int]:
    if isinstance(ts, (int, float)):
        return int(ts)
    if not isinstance(ts, str):
        return None
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        return int(dt.timestamp() * 1000)
    except (ValueError, AttributeError, TypeError):
        return None


def _json_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        import json
        try:
            parsed = json.loads(value)
            if isinstance(parsed, list):
                return parsed
        except Exception:
            pass
    return []


def _shorten_url(url: str) -> str:
    try:
        parsed = urlparse(url)
        return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))
    except Exception:
        return url


def _build_metadata(session_metadata: dict[str, Any]) -> dict[str, Any]:
    return {
        "duration": session_metadata.get("duration") or session_metadata.get("recording_duration"),
        "start_time": str(session_metadata.get("start_time", "")),
        "active_seconds": session_metadata.get("active_seconds"),
        "click_count": session_metadata.get("click_count"),
        "keypress_count": session_metadata.get("keypress_count"),
        "console_error_count": session_metadata.get("console_error_count"),
        "start_url": _shorten_url(str(session_metadata.get("start_url", ""))),
    }
