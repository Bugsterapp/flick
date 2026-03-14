from __future__ import annotations

from typing import Any

from src.posthog_pipeline.extraction.models import ConsoleEntry
from src.posthog_pipeline.models.rrweb import ParsedBlobEvent

_RRWEB_TYPE_INCREMENTAL = 3
_RRWEB_TYPE_PLUGIN = 6

_SOURCE_LOG = 11

_CONSOLE_PLUGINS = frozenset({
    "rrweb/console@1",
    "posthog/console@1",
})


def extract_console(events: list[ParsedBlobEvent]) -> list[ConsoleEntry]:
    result: list[ConsoleEntry] = []

    for ev in events:
        raw = ev.rrweb_event
        event_type = raw.get("type")
        timestamp = raw.get("timestamp", 0)
        data = raw.get("data") if isinstance(raw.get("data"), dict) else {}

        if event_type == _RRWEB_TYPE_PLUGIN:
            plugin = data.get("plugin", "")
            if plugin not in _CONSOLE_PLUGINS:
                continue
            payload = data.get("payload") if isinstance(data.get("payload"), dict) else {}
            entry = _parse_console_plugin(payload, timestamp)
            if entry:
                result.append(entry)

        elif event_type == _RRWEB_TYPE_INCREMENTAL:
            if data.get("source") != _SOURCE_LOG:
                continue
            entry = _parse_incremental_log(data, timestamp)
            if entry:
                result.append(entry)

    return result


def _parse_console_plugin(
    payload: dict[str, Any],
    timestamp: int,
) -> ConsoleEntry | None:
    level = payload.get("level", "log")
    raw_messages = payload.get("payload", [])
    message = _stringify_payload(raw_messages)
    if not message:
        return None

    trace = payload.get("trace")
    trace_str = "\n".join(trace) if isinstance(trace, list) else (trace if isinstance(trace, str) else None)

    return ConsoleEntry(
        timestamp=timestamp,
        level=level,
        message=message,
        trace=trace_str,
    )


def _parse_incremental_log(
    data: dict[str, Any],
    timestamp: int,
) -> ConsoleEntry | None:
    level = data.get("level", "log")
    raw_messages = data.get("payload", [])
    message = _stringify_payload(raw_messages)
    if not message:
        return None

    trace = data.get("trace")
    trace_str = "\n".join(trace) if isinstance(trace, list) else (trace if isinstance(trace, str) else None)

    return ConsoleEntry(
        timestamp=timestamp,
        level=level,
        message=message,
        trace=trace_str,
    )


def _stringify_payload(raw: Any) -> str:
    if isinstance(raw, list):
        parts = []
        for item in raw:
            if isinstance(item, str):
                parts.append(item)
            elif item is not None:
                parts.append(str(item))
        return " ".join(parts)
    if isinstance(raw, str):
        return raw
    return str(raw) if raw is not None else ""
