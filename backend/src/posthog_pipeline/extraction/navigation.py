from __future__ import annotations

from src.posthog_pipeline.extraction.models import NavigationEvent
from src.posthog_pipeline.models.rrweb import ParsedBlobEvent

_RRWEB_TYPE_META = 4
_RRWEB_TYPE_CUSTOM = 5

_ROUTE_CHANGE_TAGS = frozenset({
    "$pageview",
    "$screen",
    "posthog-navigation",
    "$pageleave",
})


def extract_navigation(events: list[ParsedBlobEvent]) -> list[NavigationEvent]:
    result: list[NavigationEvent] = []

    for ev in events:
        raw = ev.rrweb_event
        event_type = raw.get("type")
        timestamp = raw.get("timestamp", 0)
        data = raw.get("data") if isinstance(raw.get("data"), dict) else {}

        if event_type == _RRWEB_TYPE_META:
            href = data.get("href")
            if not href:
                continue
            result.append(
                NavigationEvent(
                    timestamp=timestamp,
                    url=href,
                    viewport_width=data.get("width"),
                    viewport_height=data.get("height"),
                    window_id=ev.window_id,
                )
            )

        elif event_type == _RRWEB_TYPE_CUSTOM:
            tag = data.get("tag", "")
            if tag not in _ROUTE_CHANGE_TAGS:
                continue
            payload = data.get("payload") if isinstance(data.get("payload"), dict) else {}
            href = payload.get("href") or payload.get("$current_url") or payload.get("url")
            if not href:
                continue
            result.append(
                NavigationEvent(
                    timestamp=timestamp,
                    url=href,
                    window_id=ev.window_id,
                )
            )

    return result
