from __future__ import annotations

import logging
from typing import Any

from src.posthog_pipeline.extraction.console import extract_console
from src.posthog_pipeline.extraction.dom import extract_dom_states
from src.posthog_pipeline.extraction.error import extract_errors
from src.posthog_pipeline.extraction.interaction import extract_interactions
from src.posthog_pipeline.extraction.models import NetworkRequest, SessionStreams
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


def extract_all_streams(
    blob_events: list[ParsedBlobEvent],
    query_events: list[dict[str, Any]] | None = None,
) -> SessionStreams:
    console_entries = extract_console(blob_events)
    network = extract_network(blob_events)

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
