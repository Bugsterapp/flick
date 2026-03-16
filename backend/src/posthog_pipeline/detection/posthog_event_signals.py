from __future__ import annotations

from typing import Any

from src.posthog_pipeline.detection.models import Finding, FindingEvidence, ScreenshotHint

_EVENT_MAP: dict[str, dict[str, Any]] = {
    "$rageclick": {
        "signal": "rage_click",
        "severity": "high",
        "category": "visual",
        "confidence_tier": 2,
        "confidence": 0.7,
        "description_template": "Rage click detected on {element}",
    },
    "$dead_click": {
        "signal": "dead_click",
        "severity": "medium",
        "category": "visual",
        "confidence_tier": 2,
        "confidence": 0.6,
        "description_template": "Dead click detected on {element}",
    },
}

_DETECTOR_NAME = "posthog_event_signals"


def extract_posthog_event_signals(query_events: list[dict[str, Any]]) -> list[Finding]:
    findings: list[Finding] = []
    seen: set[tuple[str, int]] = set()

    for event in query_events:
        event_name = event.get("event", "")
        mapping = _EVENT_MAP.get(event_name)
        if mapping is None:
            continue

        props = event.get("properties") or {}
        timestamp = _parse_timestamp(event.get("timestamp"))
        if not timestamp:
            continue

        dedup_key = (event_name, timestamp)
        if dedup_key in seen:
            continue
        seen.add(dedup_key)

        element = _extract_element_desc(props)

        findings.append(
            Finding(
                detector=_DETECTOR_NAME,
                severity=mapping["severity"],
                category=mapping["category"],
                signal=mapping["signal"],
                description=mapping["description_template"].format(element=element),
                timestamp=timestamp,
                evidence=FindingEvidence(
                    dom_node_id=_safe_int(props.get("$el_node_id")),
                    url=props.get("$current_url"),
                    text_content=element,
                    screenshot_hint=ScreenshotHint(
                        from_ts=timestamp - 2000,
                        to_ts=timestamp + 3000,
                    ),
                ),
                confidence=mapping["confidence"],
                confidence_tier=mapping["confidence_tier"],
            )
        )

    return findings


def _extract_element_desc(props: dict[str, Any]) -> str:
    el_text = props.get("$el_text", "")
    if el_text:
        return el_text[:120]
    tag = props.get("tag_name", "")
    selector = props.get("$element_selector", "")
    if selector:
        return selector[:120]
    return tag or "unknown element"


def _parse_timestamp(value: Any) -> int:
    if isinstance(value, (int, float)):
        ts = int(value)
        if ts < 1e12:
            return ts * 1000
        return ts
    if isinstance(value, str):
        try:
            from datetime import datetime, timezone

            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return int(dt.timestamp() * 1000)
        except (ValueError, TypeError):
            return 0
    return 0


def _safe_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (ValueError, TypeError):
        return None
