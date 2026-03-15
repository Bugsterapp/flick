from __future__ import annotations

from typing import Any

from src.posthog_pipeline.extraction.models import DOMSnapshot, DOMTextNode
from src.posthog_pipeline.models.rrweb import ParsedBlobEvent

_SKIP_TAGS = frozenset({"script", "style", "noscript", "svg"})

_RRWEB_TYPE_FULL_SNAPSHOT = 2
_RRWEB_TYPE_INCREMENTAL = 3
_RRWEB_SOURCE_MUTATION = 0


def extract_dom_states(events: list[ParsedBlobEvent]) -> list[DOMSnapshot]:
    snapshots: list[DOMSnapshot] = []

    for ev in events:
        raw = ev.rrweb_event
        event_type = raw.get("type")
        timestamp = raw.get("timestamp", 0)

        if event_type == _RRWEB_TYPE_FULL_SNAPSHOT:
            text_nodes = _walk_full_snapshot(raw)
            if text_nodes:
                snapshots.append(
                    DOMSnapshot(
                        timestamp=timestamp,
                        window_id=ev.window_id,
                        text_nodes=text_nodes,
                    )
                )

        elif event_type == _RRWEB_TYPE_INCREMENTAL:
            data = raw.get("data") or {}
            if data.get("source") != _RRWEB_SOURCE_MUTATION:
                continue
            text_nodes = _extract_mutation_texts(data)
            if text_nodes:
                snapshots.append(
                    DOMSnapshot(
                        timestamp=timestamp,
                        window_id=ev.window_id,
                        text_nodes=text_nodes,
                    )
                )

    return snapshots


def _walk_full_snapshot(raw: dict[str, Any]) -> list[DOMTextNode]:
    data = raw.get("data")
    if not isinstance(data, dict):
        return []
    root_node = data.get("node")
    if not isinstance(root_node, dict):
        return []
    return _walk_node(root_node, parent_tag=None)


def _walk_node(
    node: dict[str, Any],
    parent_tag: str | None,
) -> list[DOMTextNode]:
    results: list[DOMTextNode] = []
    node_type = node.get("type")

    tag = (node.get("tagName") or "").lower() or parent_tag
    if tag in _SKIP_TAGS:
        return results

    # rrweb serialised node type 3 = text node
    if node_type == 3:
        text = (node.get("textContent") or "").strip()
        if text:
            results.append(
                DOMTextNode(
                    node_id=node.get("id", 0),
                    text=text,
                    tag=tag,
                    parent_tag=parent_tag,
                )
            )
        return results

    effective_tag = tag if node.get("tagName") else parent_tag
    for child in node.get("childNodes", []):
        results.extend(_walk_node(child, parent_tag=effective_tag))

    return results


def _extract_mutation_texts(data: dict[str, Any]) -> list[DOMTextNode]:
    results: list[DOMTextNode] = []

    for text_change in data.get("texts", []):
        if not isinstance(text_change, dict):
            continue
        node_id = text_change.get("id", 0)
        value = (text_change.get("value") or "").strip()
        if value:
            results.append(DOMTextNode(node_id=node_id, text=value))

    for add in data.get("adds", []):
        if not isinstance(add, dict):
            continue
        added_node = add.get("node")
        if not isinstance(added_node, dict):
            continue
        results.extend(_walk_node(added_node, parent_tag=None))

    return results
