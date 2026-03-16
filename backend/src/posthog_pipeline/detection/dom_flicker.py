from __future__ import annotations

from collections import defaultdict

from src.posthog_pipeline.detection.models import Finding, FindingEvidence, ScreenshotHint
from src.posthog_pipeline.extraction.models import MutationRecord

_FLICKER_COUNT_THRESHOLD = 3
_FLICKER_WINDOW_MS = 1000

_DETECTOR = "dom_flicker"


def detect_dom_flicker(mutation_log: list[MutationRecord]) -> list[Finding]:
    text_events: dict[int, list[int]] = defaultdict(list)

    for record in mutation_log:
        for tc in record.text_changes:
            text_events[tc.node_id].append(record.timestamp)

    findings: list[Finding] = []
    seen: set[int] = set()

    for node_id, timestamps in text_events.items():
        if len(timestamps) < _FLICKER_COUNT_THRESHOLD:
            continue

        timestamps.sort()
        flicker_ts = _find_flicker_window(timestamps)
        if flicker_ts is not None and node_id not in seen:
            seen.add(node_id)
            findings.append(
                Finding(
                    detector=_DETECTOR,
                    severity="medium",
                    category="logic",
                    signal="dom_flicker",
                    description=(
                        f"Text content of node {node_id} changed "
                        f"{_count_in_window(timestamps, flicker_ts)}+ times within 1 second "
                        f"(possible async race condition)"
                    ),
                    timestamp=flicker_ts,
                    evidence=FindingEvidence(
                        dom_node_id=node_id,
                        screenshot_hint=ScreenshotHint(
                            from_ts=flicker_ts - 500,
                            to_ts=flicker_ts + 1500,
                        ),
                    ),
                    confidence=0.60,
                    confidence_tier=2,
                )
            )

    return findings


def _find_flicker_window(timestamps: list[int]) -> int | None:
    for i in range(len(timestamps) - _FLICKER_COUNT_THRESHOLD + 1):
        window_end = timestamps[i] + _FLICKER_WINDOW_MS
        count = 0
        for j in range(i, len(timestamps)):
            if timestamps[j] <= window_end:
                count += 1
            else:
                break
        if count >= _FLICKER_COUNT_THRESHOLD:
            return timestamps[i]
    return None


def _count_in_window(timestamps: list[int], start: int) -> int:
    end = start + _FLICKER_WINDOW_MS
    return sum(1 for t in timestamps if start <= t <= end)
