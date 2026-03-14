from __future__ import annotations

from typing import Any

from src.posthog_pipeline.extraction.models import ConsoleEntry, ErrorEvent

_DEDUP_WINDOW_MS = 2_000


def extract_errors(
    console_entries: list[ConsoleEntry],
    query_events: list[dict[str, Any]] | None = None,
) -> list[ErrorEvent]:
    raw: list[ErrorEvent] = []

    for entry in console_entries:
        if entry.level != "error":
            continue
        raw.append(
            ErrorEvent(
                timestamp=entry.timestamp,
                error_type="console_error",
                message=entry.message,
                stack=entry.trace,
            )
        )

    for ev in query_events or []:
        if ev.get("event") != "$exception":
            continue
        props = ev.get("properties") or {}
        message = props.get("$exception_message", "")
        if not message:
            continue
        raw.append(
            ErrorEvent(
                timestamp=_parse_ts(ev.get("timestamp")),
                error_type="exception",
                message=message,
                stack=props.get("$exception_stack_trace_raw") or props.get("$exception_source"),
                source=props.get("$exception_source"),
            )
        )

    raw.sort(key=lambda e: e.timestamp)
    return _dedup(raw)


def _dedup(errors: list[ErrorEvent]) -> list[ErrorEvent]:
    if not errors:
        return errors

    result: list[ErrorEvent] = [errors[0]]
    for err in errors[1:]:
        prev = result[-1]
        same_message = err.message == prev.message
        close_in_time = abs(err.timestamp - prev.timestamp) < _DEDUP_WINDOW_MS
        if same_message and close_in_time:
            continue
        result.append(err)
    return result


def _parse_ts(raw: Any) -> int:
    if isinstance(raw, int):
        return raw
    if isinstance(raw, float):
        return int(raw)
    if isinstance(raw, str):
        try:
            from datetime import datetime, timezone

            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            return int(dt.replace(tzinfo=timezone.utc).timestamp() * 1000)
        except (ValueError, TypeError):
            pass
    return 0
