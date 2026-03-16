from __future__ import annotations

from typing import Any

from src.posthog_pipeline.extraction.models import (
    AttrChange,
    MutationRecord,
    NodeInfo,
    TextChange,
)
from src.posthog_pipeline.extraction.node_registry import (
    _SKIP_TAGS,
    _check_interactive,
    _parse_classes,
)
from src.posthog_pipeline.models.rrweb import ParsedBlobEvent

_RRWEB_TYPE_INCREMENTAL = 3
_RRWEB_SOURCE_MUTATION = 0


def extract_mutation_log(events: list[ParsedBlobEvent]) -> list[MutationRecord]:
    records: list[MutationRecord] = []

    for ev in events:
        raw = ev.rrweb_event
        if raw.get("type") != _RRWEB_TYPE_INCREMENTAL:
            continue
        data = raw.get("data") or {}
        if data.get("source") != _RRWEB_SOURCE_MUTATION:
            continue

        timestamp = raw.get("timestamp", 0)
        record = _parse_mutation(data, timestamp, ev.window_id)
        if record.added_nodes or record.removed_node_ids or record.text_changes or record.attribute_changes:
            records.append(record)

    return records


def _parse_mutation(data: dict[str, Any], timestamp: int, window_id: str) -> MutationRecord:
    added_nodes: list[NodeInfo] = []
    for add in data.get("adds", []):
        if not isinstance(add, dict):
            continue
        node = add.get("node")
        if not isinstance(node, dict):
            continue
        parent_id = add.get("parentId")
        _collect_added_nodes(node, parent_id, added_nodes)

    removed_ids: list[int] = []
    for remove in data.get("removes", []):
        if not isinstance(remove, dict):
            continue
        nid = remove.get("id", 0)
        if nid:
            removed_ids.append(nid)

    text_changes: list[TextChange] = []
    for tc in data.get("texts", []):
        if not isinstance(tc, dict):
            continue
        nid = tc.get("id", 0)
        value = tc.get("value") or ""
        if nid:
            text_changes.append(TextChange(node_id=nid, value=value))

    attr_changes: list[AttrChange] = []
    for ac in data.get("attributes", []):
        if not isinstance(ac, dict):
            continue
        nid = ac.get("id", 0)
        attrs = ac.get("attributes") or {}
        for key, value in attrs.items():
            attr_changes.append(
                AttrChange(node_id=nid, attr=str(key), value=str(value) if value is not None else None)
            )

    return MutationRecord(
        timestamp=timestamp,
        window_id=window_id,
        added_nodes=added_nodes,
        removed_node_ids=removed_ids,
        text_changes=text_changes,
        attribute_changes=attr_changes,
    )


def _collect_added_nodes(
    node: dict[str, Any],
    parent_id: int | None,
    result: list[NodeInfo],
) -> None:
    node_type = node.get("type")
    node_id = node.get("id", 0)
    tag = (node.get("tagName") or "").lower()

    if tag in _SKIP_TAGS:
        return

    if node_type == 2 and tag:
        attrs = node.get("attributes") or {}
        str_attrs = {str(k): str(v) for k, v in attrs.items() if v is not None}
        classes = _parse_classes(str_attrs.get("class", ""))
        result.append(
            NodeInfo(
                node_id=node_id,
                tag=tag,
                classes=classes,
                attributes=str_attrs,
                parent_id=parent_id,
                is_interactive=_check_interactive(tag, str_attrs),
            )
        )

    for child in node.get("childNodes", []):
        if isinstance(child, dict):
            _collect_added_nodes(child, parent_id=node_id, result=result)
