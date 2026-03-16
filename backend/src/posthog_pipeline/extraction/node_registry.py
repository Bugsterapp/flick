from __future__ import annotations

from typing import Any

from src.posthog_pipeline.extraction.models import DOMNodeRegistry, NodeInfo
from src.posthog_pipeline.models.rrweb import ParsedBlobEvent

_RRWEB_TYPE_FULL_SNAPSHOT = 2
_RRWEB_TYPE_INCREMENTAL = 3
_RRWEB_SOURCE_MUTATION = 0

_SKIP_TAGS = frozenset({"script", "style", "noscript", "svg"})

_INTERACTIVE_TAGS = frozenset({"button", "a", "input", "select", "textarea", "details", "summary"})
_INTERACTIVE_ROLES = frozenset({"button", "link", "checkbox", "radio", "tab", "switch", "menuitem"})


def build_node_registry(events: list[ParsedBlobEvent]) -> DOMNodeRegistry:
    registry = DOMNodeRegistry()

    for ev in events:
        raw = ev.rrweb_event
        event_type = raw.get("type")

        if event_type == _RRWEB_TYPE_FULL_SNAPSHOT:
            registry.nodes.clear()
            data = raw.get("data")
            if isinstance(data, dict):
                root = data.get("node")
                if isinstance(root, dict):
                    _walk_snapshot(root, parent_id=None, registry=registry)

        elif event_type == _RRWEB_TYPE_INCREMENTAL:
            data = raw.get("data") or {}
            if data.get("source") != _RRWEB_SOURCE_MUTATION:
                continue
            _apply_mutation(data, registry)

    return registry


def _walk_snapshot(
    node: dict[str, Any],
    parent_id: int | None,
    registry: DOMNodeRegistry,
) -> None:
    node_type = node.get("type")
    node_id = node.get("id", 0)
    tag = (node.get("tagName") or "").lower()

    if tag in _SKIP_TAGS:
        return

    # rrweb element node type 2
    if node_type == 2 and tag:
        attrs = node.get("attributes") or {}
        str_attrs = {str(k): str(v) for k, v in attrs.items() if v is not None}
        classes = _parse_classes(str_attrs.get("class", ""))
        info = NodeInfo(
            node_id=node_id,
            tag=tag,
            classes=classes,
            attributes=str_attrs,
            parent_id=parent_id,
            is_interactive=_check_interactive(tag, str_attrs),
        )
        registry.nodes[node_id] = info

    for child in node.get("childNodes", []):
        if isinstance(child, dict):
            _walk_snapshot(child, parent_id=node_id, registry=registry)


def _apply_mutation(data: dict[str, Any], registry: DOMNodeRegistry) -> None:
    for add in data.get("adds", []):
        if not isinstance(add, dict):
            continue
        added_node = add.get("node")
        if not isinstance(added_node, dict):
            continue
        parent_id = add.get("parentId")
        _walk_snapshot(added_node, parent_id=parent_id, registry=registry)

    for remove in data.get("removes", []):
        if not isinstance(remove, dict):
            continue
        node_id = remove.get("id", 0)
        registry.nodes.pop(node_id, None)

    for attr_change in data.get("attributes", []):
        if not isinstance(attr_change, dict):
            continue
        node_id = attr_change.get("id", 0)
        new_attrs = attr_change.get("attributes") or {}
        info = registry.nodes.get(node_id)
        if info is None:
            continue
        for key, value in new_attrs.items():
            if value is None:
                info.attributes.pop(str(key), None)
            else:
                info.attributes[str(key)] = str(value)
        if "class" in new_attrs:
            info.classes = _parse_classes(info.attributes.get("class", ""))
        info.is_interactive = _check_interactive(info.tag, info.attributes)


def _parse_classes(class_str: str) -> list[str]:
    return [c for c in class_str.split() if c]


def _check_interactive(tag: str, attrs: dict[str, str]) -> bool:
    if tag in _INTERACTIVE_TAGS:
        return True
    role = attrs.get("role", "").lower()
    if role in _INTERACTIVE_ROLES:
        return True
    if attrs.get("tabindex", "") not in ("", "-1"):
        return True
    if attrs.get("onclick") or attrs.get("data-action"):
        return True
    return False
