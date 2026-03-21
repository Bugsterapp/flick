from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from src.posthog_pipeline.extraction.console import extract_console
from src.posthog_pipeline.extraction.dom import extract_dom_states
from src.posthog_pipeline.extraction.error import extract_errors
from src.posthog_pipeline.extraction.interaction import extract_interactions
from src.posthog_pipeline.extraction.models import ConsoleEntry, NetworkRequest, SessionStreams
from src.posthog_pipeline.extraction.mutation_log import extract_mutation_log
from src.posthog_pipeline.extraction.navigation import extract_navigation
from src.posthog_pipeline.extraction.network import extract_network
from src.posthog_pipeline.extraction.node_registry import build_node_registry
from src.posthog_pipeline.models.rrweb import ParsedBlobEvent

logger = logging.getLogger(__name__)

_NETWORK_TS_TOLERANCE_MS = 60_000


def _rrweb_timeline_bounds(
    blob_events: list[ParsedBlobEvent],
) -> tuple[int, int] | None:
    """Compute (first_ts, last_ts) from rrweb event timestamps."""
    timestamps = [
        ev.rrweb_event.get("timestamp")
        for ev in blob_events
        if isinstance(ev.rrweb_event.get("timestamp"), int)
    ]
    if not timestamps:
        return None
    return min(timestamps), max(timestamps)


def _filter_network_by_timeline(
    network: list[NetworkRequest],
    bounds: tuple[int, int],
    tolerance_ms: int = _NETWORK_TS_TOLERANCE_MS,
) -> list[NetworkRequest]:
    """Drop network requests whose timestamps fall outside the rrweb window."""
    lo = bounds[0] - tolerance_ms
    hi = bounds[1] + tolerance_ms
    kept: list[NetworkRequest] = []
    dropped = 0
    for req in network:
        if lo <= req.timestamp <= hi:
            kept.append(req)
        else:
            dropped += 1
    if dropped:
        logger.warning(
            "Filtered %d/%d network requests with timestamps outside rrweb range "
            "[%d, %d] (tolerance=%dms)",
            dropped, len(network), bounds[0], bounds[1], tolerance_ms,
        )
    return kept


def _parse_event_epoch_ms(ts: Any) -> int | None:
    """Convert a query-event timestamp (ISO string or epoch) to epoch ms."""
    if isinstance(ts, (int, float)):
        return int(ts)
    if not isinstance(ts, str):
        return None
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        return int(dt.timestamp() * 1000)
    except (ValueError, AttributeError, TypeError):
        return None


def _console_from_query_events(events: list[dict[str, Any]]) -> list[ConsoleEntry]:
    """Extract console entries from HogQL query events as a fallback."""
    result: list[ConsoleEntry] = []
    for ev in events:
        event_name = ev.get("event", "")
        props = ev.get("properties") or {}
        ts = _parse_event_epoch_ms(ev.get("timestamp"))
        if ts is None:
            continue

        if event_name == "$exception":
            msg = props.get("$exception_message", "")
            if not msg:
                continue
            source = props.get("$exception_source", "")
            message = f"{msg} (source: {source})" if source else msg
            result.append(ConsoleEntry(
                timestamp=ts,
                level="error",
                message=message[:500],
                trace=props.get("$exception_stack_trace_raw") or props.get("$exception_stacktrace"),
            ))

        elif event_name == "$console_log":
            level = props.get("level", "log")
            payload = props.get("payload", "")
            if isinstance(payload, list):
                message = " ".join(str(p) for p in payload if p is not None)
            else:
                message = str(payload) if payload else ""
            if not message:
                continue
            result.append(ConsoleEntry(
                timestamp=ts,
                level=level,
                message=message[:500],
            ))

    return result


def _network_from_query_events(events: list[dict[str, Any]]) -> list[NetworkRequest]:
    """Extract network requests from HogQL query events as a fallback."""
    result: list[NetworkRequest] = []
    for ev in events:
        event_name = ev.get("event", "")
        if event_name not in ("$network_request", "$performance_event"):
            continue
        props = ev.get("properties") or {}
        ts = _parse_event_epoch_ms(ev.get("timestamp"))
        if ts is None:
            continue

        url = props.get("$url") or props.get("name") or props.get("$current_url", "")
        if not url:
            continue

        status = props.get("$status_code") or props.get("status")
        duration = props.get("$duration") or props.get("duration")

        try:
            status_int = int(status) if status is not None else None
        except (TypeError, ValueError):
            status_int = None
        try:
            duration_float = float(duration) if duration is not None else None
        except (TypeError, ValueError):
            duration_float = None

        result.append(NetworkRequest(
            timestamp=ts,
            url=url,
            method=(props.get("$method") or props.get("method") or "GET").upper(),
            status=status_int,
            duration_ms=duration_float,
            is_fetch=True,
        ))

    return result


def extract_all_streams(
    blob_events: list[ParsedBlobEvent],
    query_events: list[dict[str, Any]] | None = None,
) -> SessionStreams:
    console_entries = extract_console(blob_events)
    network = extract_network(blob_events)

    blob_console_count = len(console_entries)
    blob_network_count = len(network)

    if not console_entries and query_events:
        console_entries = _console_from_query_events(query_events)
        if console_entries:
            logger.debug(
                "Console: 0 from blobs, %d from query events (fallback)",
                len(console_entries),
            )

    if not network and query_events:
        network = _network_from_query_events(query_events)
        if network:
            logger.debug(
                "Network: 0 from blobs, %d from query events (fallback)",
                len(network),
            )

    if blob_console_count or blob_network_count:
        logger.debug(
            "Extraction: %d console entries, %d network requests from blobs",
            blob_console_count, blob_network_count,
        )

    bounds = _rrweb_timeline_bounds(blob_events)
    if bounds is not None:
        network = _filter_network_by_timeline(network, bounds)

    return SessionStreams(
        dom_snapshots=extract_dom_states(blob_events),
        navigation=extract_navigation(blob_events),
        interactions=extract_interactions(blob_events),
        network=network,
        console=console_entries,
        errors=extract_errors(console_entries, query_events),
        node_registry=build_node_registry(blob_events),
        mutation_log=extract_mutation_log(blob_events),
    )
