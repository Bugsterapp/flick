from __future__ import annotations

from typing import Any

from src.posthog_pipeline.extraction.console import extract_console
from src.posthog_pipeline.extraction.dom import extract_dom_states
from src.posthog_pipeline.extraction.error import extract_errors
from src.posthog_pipeline.extraction.interaction import extract_interactions
from src.posthog_pipeline.extraction.models import SessionStreams
from src.posthog_pipeline.extraction.mutation_log import extract_mutation_log
from src.posthog_pipeline.extraction.navigation import extract_navigation
from src.posthog_pipeline.extraction.network import extract_network
from src.posthog_pipeline.extraction.node_registry import build_node_registry
from src.posthog_pipeline.models.rrweb import ParsedBlobEvent


def extract_all_streams(
    blob_events: list[ParsedBlobEvent],
    query_events: list[dict[str, Any]] | None = None,
) -> SessionStreams:
    console_entries = extract_console(blob_events)

    return SessionStreams(
        dom_snapshots=extract_dom_states(blob_events),
        navigation=extract_navigation(blob_events),
        interactions=extract_interactions(blob_events),
        network=extract_network(blob_events),
        console=console_entries,
        errors=extract_errors(console_entries, query_events),
        node_registry=build_node_registry(blob_events),
        mutation_log=extract_mutation_log(blob_events),
    )
