from __future__ import annotations

from typing import Any

from src.posthog_pipeline.extraction.models import NetworkRequest
from src.posthog_pipeline.models.rrweb import ParsedBlobEvent

_RRWEB_TYPE_CUSTOM = 5
_RRWEB_TYPE_PLUGIN = 6

_NETWORK_TAGS = frozenset({
    "performanceObserver",
    "posthog-network",
    "$network_request",
})

_NETWORK_PLUGINS = frozenset({
    "posthog/network@1",
    "rrweb/network@1",
})

_EPOCH_MS_MIN = 946_684_800_000   # 2000-01-01
_EPOCH_MS_MAX = 4_102_444_800_000  # 2100-01-01


def extract_network(events: list[ParsedBlobEvent]) -> list[NetworkRequest]:
    result: list[NetworkRequest] = []

    for ev in events:
        raw = ev.rrweb_event
        event_type = raw.get("type")
        timestamp = raw.get("timestamp", 0)
        data = raw.get("data") if isinstance(raw.get("data"), dict) else {}

        if event_type == _RRWEB_TYPE_CUSTOM:
            tag = data.get("tag", "")
            if tag not in _NETWORK_TAGS:
                continue
            payload = data.get("payload") if isinstance(data.get("payload"), dict) else {}
            result.extend(_parse_network_payload(payload, timestamp))

        elif event_type == _RRWEB_TYPE_PLUGIN:
            plugin = data.get("plugin", "")
            if plugin not in _NETWORK_PLUGINS:
                continue
            payload = data.get("payload") if isinstance(data.get("payload"), dict) else {}
            result.extend(_parse_network_payload(payload, timestamp))

    return result


def _parse_network_payload(
    payload: dict[str, Any],
    fallback_timestamp: int,
) -> list[NetworkRequest]:
    results: list[NetworkRequest] = []

    requests = payload.get("requests", [])
    if isinstance(requests, list):
        for req in requests:
            if not isinstance(req, dict):
                continue
            parsed = _parse_single_request(req, fallback_timestamp)
            if parsed:
                results.append(parsed)

    if not requests:
        parsed = _parse_single_request(payload, fallback_timestamp)
        if parsed:
            results.append(parsed)

    return results


def _parse_single_request(
    req: dict[str, Any],
    fallback_timestamp: int,
) -> NetworkRequest | None:
    url = req.get("name") or req.get("url") or req.get("entry", {}).get("name", "")
    if not url:
        return None

    timestamp = _resolve_request_timestamp(req, fallback_timestamp)

    status = req.get("status") or req.get("responseStatus")
    duration = req.get("duration") or req.get("time")
    transfer_size = req.get("transferSize") or req.get("encodedBodySize")
    decoded_size = req.get("decodedBodySize") or req.get("responseBodySize")

    return NetworkRequest(
        timestamp=timestamp,
        url=url,
        method=(req.get("method") or "GET").upper(),
        status=_safe_int(status),
        duration_ms=_safe_float(duration),
        request_size=_safe_int(req.get("requestBodySize")),
        response_size=_safe_int(transfer_size) or _safe_int(decoded_size),
        is_fetch=req.get("initiatorType", "fetch") in ("fetch", "xmlhttprequest"),
    )


def _resolve_request_timestamp(req: dict[str, Any], fallback_timestamp: int) -> int:
    """
    Resolve request timestamp as epoch-ms.

    Rules:
    - Accept epoch-looking values directly.
    - Treat startTime as relative unless a valid epoch base is present.
    - Fall back to the rrweb event timestamp when uncertain.
    """
    direct_ts = _coerce_epoch_ms(req.get("timestamp"))
    if direct_ts is not None:
        return direct_ts

    entry = req.get("entry") if isinstance(req.get("entry"), dict) else {}
    direct_entry_ts = _coerce_epoch_ms(entry.get("timestamp"))
    if direct_entry_ts is not None:
        return direct_entry_ts

    epoch_base = _resolve_epoch_base(req, entry)
    start_time = _safe_float(req.get("startTime"))
    if start_time is None:
        start_time = _safe_float(entry.get("startTime"))
    if epoch_base is not None and start_time is not None:
        return int(epoch_base + start_time)

    return fallback_timestamp


def _resolve_epoch_base(req: dict[str, Any], entry: dict[str, Any]) -> int | None:
    for candidate in (
        req.get("timeOrigin"),
        req.get("navigationStart"),
        req.get("epochMs"),
        entry.get("timeOrigin"),
        entry.get("navigationStart"),
    ):
        epoch = _coerce_epoch_ms(candidate)
        if epoch is not None:
            return epoch
    return None


def _coerce_epoch_ms(val: Any) -> int | None:
    num = _safe_float(val)
    if num is None:
        return None
    as_int = int(num)
    if _EPOCH_MS_MIN <= as_int <= _EPOCH_MS_MAX:
        return as_int
    return None


def _safe_int(val: Any) -> int | None:
    if val is None:
        return None
    try:
        return int(val)
    except (TypeError, ValueError):
        return None


def _safe_float(val: Any) -> float | None:
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None
