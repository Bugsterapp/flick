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

    timestamp = req.get("timestamp") or req.get("startTime") or fallback_timestamp
    if isinstance(timestamp, float):
        timestamp = int(timestamp)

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
