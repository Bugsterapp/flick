from __future__ import annotations

import bisect

from src.posthog_pipeline.detection.models import Finding, FindingEvidence, ScreenshotHint
from src.posthog_pipeline.extraction.models import InteractionEvent, NavigationEvent

_SCROLL_AFTER_NAV_WINDOW_MS = 500
_OSCILLATION_WINDOW_MS = 2_000
_OSCILLATION_MIN_REVERSALS = 3

# rrweb uses node id 1 for the document element in most recordings.
_DOCUMENT_NODE_IDS = frozenset({1, 2})


def detect_scroll_issues(
    interactions: list[InteractionEvent],
    navigation: list[NavigationEvent],
) -> list[Finding]:
    findings: list[Finding] = []
    scrolls = [e for e in interactions if e.interaction_type == "scroll"]
    if not scrolls:
        return findings

    sorted_nav = sorted(navigation, key=lambda n: n.timestamp)
    nav_timestamps = [n.timestamp for n in sorted_nav]

    _check_scroll_after_navigation(scrolls, sorted_nav, nav_timestamps, findings)
    _check_horizontal_overflow(scrolls, findings)
    _check_scroll_oscillation(scrolls, findings)

    return findings


def _check_scroll_after_navigation(
    scrolls: list[InteractionEvent],
    sorted_nav: list[NavigationEvent],
    nav_timestamps: list[int],
    findings: list[Finding],
) -> None:
    reported_navs: set[int] = set()

    for scroll in scrolls:
        if not scroll.scroll_y or scroll.scroll_y <= 0:
            continue

        idx = bisect.bisect_right(nav_timestamps, scroll.timestamp) - 1
        if idx < 0:
            continue
        nav_ts = nav_timestamps[idx]
        delta = scroll.timestamp - nav_ts
        if 0 < delta <= _SCROLL_AFTER_NAV_WINDOW_MS and nav_ts not in reported_navs:
            reported_navs.add(nav_ts)
            nav_url = sorted_nav[idx].url
            findings.append(
                Finding(
                    detector="scroll_position",
                    severity="medium",
                    category="navigation",
                    signal="scroll_not_reset_after_navigation",
                    description=f"Page did not scroll to top after navigating to {nav_url}",
                    timestamp=scroll.timestamp,
                    evidence=FindingEvidence(
                        url=nav_url,
                        screenshot_hint=ScreenshotHint(
                            from_ts=nav_ts - 500,
                            to_ts=scroll.timestamp + 1_000,
                        ),
                    ),
                    confidence=0.8,
                )
            )


def _check_horizontal_overflow(
    scrolls: list[InteractionEvent],
    findings: list[Finding],
) -> None:
    reported = False
    for scroll in scrolls:
        if reported:
            break
        if scroll.node_id not in _DOCUMENT_NODE_IDS:
            continue
        if scroll.scroll_x and scroll.scroll_x > 0:
            reported = True
            findings.append(
                Finding(
                    detector="scroll_position",
                    severity="high",
                    category="visual",
                    signal="horizontal_overflow",
                    description="Horizontal scrollbar detected on the document body, content overflows viewport",
                    timestamp=scroll.timestamp,
                    evidence=FindingEvidence(
                        screenshot_hint=ScreenshotHint(
                            from_ts=scroll.timestamp - 1_000,
                            to_ts=scroll.timestamp + 2_000,
                        ),
                    ),
                    confidence=0.85,
                )
            )


def _check_scroll_oscillation(
    scrolls: list[InteractionEvent],
    findings: list[Finding],
) -> None:
    if len(scrolls) < _OSCILLATION_MIN_REVERSALS + 1:
        return

    for i in range(len(scrolls)):
        window_end_ts = scrolls[i].timestamp + _OSCILLATION_WINDOW_MS
        reversals = 0
        prev_direction: int | None = None

        for j in range(i + 1, len(scrolls)):
            if scrolls[j].timestamp > window_end_ts:
                break
            cur_y = scrolls[j].scroll_y or 0
            prev_y = scrolls[j - 1].scroll_y or 0
            diff = cur_y - prev_y
            if diff == 0:
                continue
            direction = 1 if diff > 0 else -1
            if prev_direction is not None and direction != prev_direction:
                reversals += 1
            prev_direction = direction

        if reversals >= _OSCILLATION_MIN_REVERSALS:
            findings.append(
                Finding(
                    detector="scroll_position",
                    severity="medium",
                    category="navigation",
                    signal="scroll_oscillation",
                    description="Rapid scroll direction changes suggest user is struggling to find content",
                    timestamp=scrolls[i].timestamp,
                    evidence=FindingEvidence(
                        screenshot_hint=ScreenshotHint(
                            from_ts=scrolls[i].timestamp,
                            to_ts=window_end_ts,
                        ),
                    ),
                    confidence=0.65,
                )
            )
            return
