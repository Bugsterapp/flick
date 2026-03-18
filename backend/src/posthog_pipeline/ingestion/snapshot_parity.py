from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from typing import Any

import orjson

from src.posthog_pipeline.models.rrweb import ParsedBlobEvent

_RRWEB_TYPE_FULL_SNAPSHOT = 2
_RRWEB_TYPE_META = 4
_RRWEB_TYPE_CUSTOM = 5

_DEFAULT_META_WIDTH = 1280
_DEFAULT_META_HEIGHT = 720
_DEFAULT_META_HREF = "unknown"

_CHROME_EXTENSION_DENY_LIST: dict[str, str] = {
    "dji-sru": "snap and read",
    "mloajfnmjckfjbeeofcdaecbelnblden": "snap and read",
    "aitopia": "aitopia",
    "becfinhbfclcgokjlobojlnldbfillpf": "aitopia",
    "fnliebffpgomomjeflboommgbdnjadbh": "sublime pop-up",
    "sublime-root": "sublime pop-up",
}


@dataclass(slots=True)
class SnapshotParityDiagnostics:
    total_events: int
    total_windows: int
    total_meta: int
    total_full_snapshots: int
    synthetic_meta_added: int
    duplicate_events_dropped: int
    windows_missing_full_snapshot: list[str]
    windows_missing_meta: list[str]
    is_replayable: bool


@dataclass(slots=True)
class SnapshotParityResult:
    events: list[ParsedBlobEvent]
    diagnostics: SnapshotParityDiagnostics


@dataclass(slots=True)
class _ViewportResolution:
    width: int
    height: int
    href: str


def process_snapshots_for_replay(events: list[ParsedBlobEvent]) -> SnapshotParityResult:
    """Port of PostHog's processAllSnapshots (web path, no mobile transform)."""
    if not events:
        return SnapshotParityResult(
            events=[],
            diagnostics=SnapshotParityDiagnostics(
                total_events=0,
                total_windows=0,
                total_meta=0,
                total_full_snapshots=0,
                synthetic_meta_added=0,
                duplicate_events_dropped=0,
                windows_missing_full_snapshot=[],
                windows_missing_meta=[],
                is_replayable=False,
            ),
        )

    result: list[ParsedBlobEvent] = []
    matched_extensions: set[str] = set()
    need_to_patch_meta = False
    duplicate_events_dropped = 0

    by_source = _group_events_by_source(events)
    for source_events in by_source.values():
        saw_meta = False
        previous_timestamp = None
        previous_event = None
        seen_hashes: set[int] = set()
        
        # Sort inside source to enable timestamp-based deduplication
        source_events.sort(key=lambda parsed: _event_ts(parsed.rrweb_event))
        
        for parsed in source_events:
            event = parsed.rrweb_event
            current_timestamp = _event_ts(event)

            if current_timestamp == previous_timestamp:
                if not seen_hashes and previous_event is not None:
                    prev_delay_free = {k: v for k, v in previous_event.items() if k != "delay"}
                    seen_hashes.add(_snapshot_hash(prev_delay_free))
                
                delay_free_snapshot = {k: v for k, v in event.items() if k != "delay"}
                event_hash = _snapshot_hash(delay_free_snapshot)
                if event_hash in seen_hashes:
                    duplicate_events_dropped += 1
                    continue
                seen_hashes.add(event_hash)
            else:
                seen_hashes.clear()
                previous_timestamp = current_timestamp
                previous_event = event

            event_type = event.get("type")
            if saw_meta:
                if event_type == _RRWEB_TYPE_FULL_SNAPSHOT:
                    saw_meta = False
                else:
                    need_to_patch_meta = True
            elif event_type == _RRWEB_TYPE_META:
                saw_meta = True

            if event_type == _RRWEB_TYPE_FULL_SNAPSHOT:
                node = _full_snapshot_node(event)
                if node and _strip_chrome_extension_data_from_node(
                    node=node,
                    needles=list(_CHROME_EXTENSION_DENY_LIST.keys()),
                    matched_extensions=matched_extensions,
                ):
                    result.insert(0, _chrome_extension_custom_event(parsed, matched_extensions))

            result.append(parsed)

    result.sort(key=lambda parsed: _event_ts(parsed.rrweb_event))
    synthetic_meta_added = 0
    if need_to_patch_meta:
        result, synthetic_meta_added = _patch_meta_event_into_web_data(result)

    by_window: dict[str, list[ParsedBlobEvent]] = {}
    for parsed in result:
        by_window.setdefault(parsed.window_id, []).append(parsed)

    total_meta = 0
    total_full = 0
    windows_missing_full: list[str] = []
    windows_missing_meta: list[str] = []
    replayable = False

    for window_id, window_events in by_window.items():
        has_meta = any(ev.rrweb_event.get("type") == _RRWEB_TYPE_META for ev in window_events)
        has_full = any(ev.rrweb_event.get("type") == _RRWEB_TYPE_FULL_SNAPSHOT for ev in window_events)
        total_meta += sum(1 for ev in window_events if ev.rrweb_event.get("type") == _RRWEB_TYPE_META)
        total_full += sum(1 for ev in window_events if ev.rrweb_event.get("type") == _RRWEB_TYPE_FULL_SNAPSHOT)
        if not has_full:
            windows_missing_full.append(window_id)
        if not has_meta:
            windows_missing_meta.append(window_id)
        if has_meta and has_full:
            replayable = True

    diagnostics = SnapshotParityDiagnostics(
        total_events=len(result),
        total_windows=len(by_window),
        total_meta=total_meta,
        total_full_snapshots=total_full,
        synthetic_meta_added=synthetic_meta_added,
        duplicate_events_dropped=duplicate_events_dropped,
        windows_missing_full_snapshot=sorted(windows_missing_full),
        windows_missing_meta=sorted(windows_missing_meta),
        is_replayable=replayable,
    )
    return SnapshotParityResult(events=result, diagnostics=diagnostics)


def _group_events_by_source(events: list[ParsedBlobEvent]) -> OrderedDict[tuple[str, str], list[ParsedBlobEvent]]:
    grouped: OrderedDict[tuple[str, str], list[ParsedBlobEvent]] = OrderedDict()
    for event in events:
        key = (event.source_type or "", event.blob_key or "")
        grouped.setdefault(key, []).append(event)
    return grouped


def _patch_meta_event_into_web_data(
    snapshots: list[ParsedBlobEvent],
) -> tuple[list[ParsedBlobEvent], int]:
    patched = list(snapshots)
    inserted = 0
    meta_viewports = _collect_meta_viewports(patched)

    for i in range(len(patched) - 1, -1, -1):
        snapshot = patched[i]
        if snapshot.rrweb_event.get("type") != _RRWEB_TYPE_FULL_SNAPSHOT:
            continue

        previous_event = patched[i - 1] if i > 0 else None
        if previous_event and previous_event.rrweb_event.get("type") == _RRWEB_TYPE_META:
            continue

        full_ts = _event_ts(snapshot.rrweb_event)
        viewport = _viewport_for_timestamp(meta_viewports, full_ts)
        
        width = _DEFAULT_META_WIDTH
        height = _DEFAULT_META_HEIGHT
        href = _DEFAULT_META_HREF
        
        if viewport is not None:
            width = viewport.width
            height = viewport.height
            href = viewport.href or _DEFAULT_META_HREF
        else:
            node = _full_snapshot_node(snapshot.rrweb_event)
            if node:
                if isinstance(node.get("width"), (int, float)):
                    width = int(node["width"])
                if isinstance(node.get("height"), (int, float)):
                    height = int(node["height"])

        meta_event = ParsedBlobEvent(
            window_id=snapshot.window_id,
            rrweb_event={
                "type": _RRWEB_TYPE_META,
                "timestamp": full_ts,
                "data": {
                    "width": width,
                    "height": height,
                    "href": href,
                },
            },
            source_type=snapshot.source_type,
            blob_key=snapshot.blob_key,
        )
        patched.insert(i, meta_event)
        inserted += 1

    return patched, inserted


def _collect_meta_viewports(snapshots: list[ParsedBlobEvent]) -> list[tuple[int, _ViewportResolution]]:
    viewports: list[tuple[int, _ViewportResolution]] = []
    for snapshot in snapshots:
        event = snapshot.rrweb_event
        if event.get("type") != _RRWEB_TYPE_META:
            continue
        data = event.get("data")
        if not isinstance(data, dict):
            continue
        width = _coerce_int(data.get("width"))
        height = _coerce_int(data.get("height"))
        href = _coerce_str(data.get("href")) or _coerce_str(_get_href_from_snapshot(event)) or _DEFAULT_META_HREF
        if width is None:
            width = _DEFAULT_META_WIDTH
        if height is None:
            height = _DEFAULT_META_HEIGHT
        viewports.append(( _event_ts(event), _ViewportResolution(width=width, height=height, href=href)))
    viewports.sort(key=lambda pair: pair[0])
    return viewports


def _viewport_for_timestamp(
    viewports: list[tuple[int, _ViewportResolution]],
    timestamp: int,
) -> _ViewportResolution | None:
    for ts, viewport in reversed(viewports):
        if ts <= timestamp:
            return viewport
    return None


def _get_href_from_snapshot(snapshot: dict[str, Any]) -> str | None:
    data = snapshot.get("data")
    if not isinstance(data, dict):
        return None
    href = data.get("href")
    if isinstance(href, str) and href:
        return href
    payload = data.get("payload")
    if isinstance(payload, dict):
        payload_href = payload.get("href")
        if isinstance(payload_href, str) and payload_href:
            return payload_href
    return None


def _chrome_extension_custom_event(parsed: ParsedBlobEvent, matched_extensions: set[str]) -> ParsedBlobEvent:
    return ParsedBlobEvent(
        window_id=parsed.window_id,
        rrweb_event={
            "type": _RRWEB_TYPE_CUSTOM,
            "timestamp": _event_ts(parsed.rrweb_event),
            "data": {
                "tag": "chrome-extension-stripped",
                "payload": {"extensions": sorted(matched_extensions)},
            },
        },
        source_type=parsed.source_type,
        blob_key=parsed.blob_key,
    )


def _full_snapshot_node(event: dict[str, Any]) -> dict[str, Any] | None:
    data = event.get("data")
    if not isinstance(data, dict):
        return None
    node = data.get("node")
    return node if isinstance(node, dict) else None


def _strip_chrome_extension_data_from_node(
    node: dict[str, Any],
    needles: list[str],
    matched_extensions: set[str],
) -> bool:
    stripped = False

    if _safely_check_css_attribute(node, "textContent", needles, matched_extensions):
        node["textContent"] = ""
        stripped = True

    if _safely_check_css_attribute(node, "_cssText", needles, matched_extensions):
        attrs = _get_attributes(node)
        if attrs is not None:
            attrs["_cssText"] = ""
            stripped = True

    if _safely_check_id_attribute(node, needles, matched_extensions):
        node["childNodes"] = []
        stripped = True

    for needle in needles:
        if _safely_check_class_attribute(node, needle, matched_extensions):
            attrs = _get_attributes(node)
            if attrs is None:
                continue
            cls = attrs.get("class")
            if isinstance(cls, str):
                attrs["class"] = cls.replace(needle, "")
                stripped = True

    if _safely_check_div_node(node, needles, matched_extensions):
        node["childNodes"] = []
        stripped = True

    if _safely_check_tag_name(node, needles, matched_extensions):
        node["childNodes"] = []
        stripped = True

    child_nodes = node.get("childNodes")
    if isinstance(child_nodes, list):
        for child in child_nodes:
            if isinstance(child, dict) and _strip_chrome_extension_data_from_node(child, needles, matched_extensions):
                stripped = True

    return stripped


def _safely_check_css_attribute(
    node: dict[str, Any],
    attribute: str,
    needles: list[str],
    matched_extensions: set[str],
) -> bool:
    attribute_value: str | None = None
    if attribute == "textContent":
        value = node.get("textContent")
        if isinstance(value, str):
            attribute_value = value
    else:
        attrs = _get_attributes(node)
        if attrs is not None:
            value = attrs.get(attribute)
            if isinstance(value, str):
                attribute_value = value

    if not attribute_value or "chrome-extension://" not in attribute_value:
        return False

    for needle in needles:
        if needle in attribute_value:
            matched_extensions.add(_CHROME_EXTENSION_DENY_LIST.get(needle, needle))
            return True
    return False


def _safely_check_class_attribute(
    node: dict[str, Any],
    needle: str,
    matched_extensions: set[str],
) -> bool:
    attrs = _get_attributes(node)
    if attrs is None:
        return False
    class_value = attrs.get("class")
    if not isinstance(class_value, str):
        return False
    if needle in class_value:
        matched_extensions.add(_CHROME_EXTENSION_DENY_LIST.get(needle, needle))
        return True
    return False


def _safely_check_tag_name(
    node: dict[str, Any],
    needles: list[str],
    matched_extensions: set[str],
) -> bool:
    tag_name = node.get("tagName")
    if not isinstance(tag_name, str):
        return False
    for needle in needles:
        if needle in tag_name:
            matched_extensions.add(_CHROME_EXTENSION_DENY_LIST.get(needle, needle))
            return True
    return False


def _safely_check_div_node(
    node: dict[str, Any],
    needles: list[str],
    matched_extensions: set[str],
) -> bool:
    tag_name = node.get("tagName")
    if tag_name != "DIV":
        return False
    for needle in needles:
        if _safely_check_class_attribute(node, needle, matched_extensions):
            return True
    return False


def _safely_check_id_attribute(
    node: dict[str, Any],
    needles: list[str],
    matched_extensions: set[str],
) -> bool:
    attrs = _get_attributes(node)
    if attrs is None:
        return False
    id_value = attrs.get("id")
    if not isinstance(id_value, str):
        return False
    for needle in needles:
        if needle in id_value:
            matched_extensions.add(_CHROME_EXTENSION_DENY_LIST.get(needle, needle))
            return True
    return False


def _get_attributes(node: dict[str, Any]) -> dict[str, Any] | None:
    attrs = node.get("attributes")
    return attrs if isinstance(attrs, dict) else None


def _coerce_int(value: Any) -> int | None:
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return None
    return None


def _coerce_str(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _snapshot_hash(snapshot: dict[str, Any]) -> int:
    try:
        payload = orjson.dumps(snapshot, option=orjson.OPT_SORT_KEYS)
    except Exception:
        payload = str(snapshot).encode("utf-8", errors="ignore")
    return hash(payload)


def _event_ts(event: dict[str, Any]) -> int:
    ts = event.get("timestamp")
    return ts if isinstance(ts, int) else 0
