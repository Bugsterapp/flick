from __future__ import annotations

from collections import defaultdict
from urllib.parse import urlparse

from src.posthog_pipeline.detection.models import Finding, FindingEvidence, ScreenshotHint
from src.posthog_pipeline.extraction.models import InteractionEvent, NavigationEvent

_DETECTOR = "form_state_corruption"


def detect_form_state_corruption(
    interactions: list[InteractionEvent],
    navigation: list[NavigationEvent],
) -> list[Finding]:
    if not navigation or not interactions:
        return []

    nav_sorted = sorted(navigation, key=lambda n: n.timestamp)
    input_events = sorted(
        [ev for ev in interactions if ev.interaction_type == "input" and ev.node_id],
        key=lambda e: e.timestamp,
    )
    if not input_events:
        return []

    page_visits = _build_page_visits(nav_sorted)
    findings: list[Finding] = []
    seen: set[int] = set()

    for path, visits in page_visits.items():
        if len(visits) < 2:
            continue

        for i in range(len(visits) - 1):
            first_start, first_end = visits[i]
            second_start, second_end = visits[i + 1]

            inputs_before = _inputs_in_range(input_events, first_start, first_end)
            if not inputs_before:
                continue

            inputs_after = _inputs_in_range(input_events, second_start, second_end)
            nodes_with_input_before = {ev.node_id for ev in inputs_before if ev.text}
            nodes_with_input_after = {ev.node_id for ev in inputs_after if ev.text}

            lost_nodes = nodes_with_input_before - nodes_with_input_after
            for node_id in lost_nodes:
                if node_id in seen:
                    continue
                seen.add(node_id)

                findings.append(
                    Finding(
                        detector=_DETECTOR,
                        severity="medium",
                        category="logic",
                        signal="form_state_corruption",
                        description=(
                            f"Input on node {node_id} had content on {path} before navigation, "
                            f"but was empty when user returned"
                        ),
                        timestamp=second_start,
                        evidence=FindingEvidence(
                            dom_node_id=node_id,
                            url=path,
                            screenshot_hint=ScreenshotHint(
                                from_ts=second_start - 1000,
                                to_ts=second_start + 3000,
                            ),
                        ),
                        confidence=0.55,
                        confidence_tier=3,
                    )
                )

    return findings


def _normalise_path(url: str) -> str:
    try:
        parsed = urlparse(url)
        return parsed.path or "/"
    except Exception:
        return url


def _build_page_visits(
    nav_sorted: list[NavigationEvent],
) -> dict[str, list[tuple[int, int]]]:
    visits: dict[str, list[tuple[int, int]]] = defaultdict(list)

    for i, nav in enumerate(nav_sorted):
        path = _normalise_path(nav.url)
        end_ts = nav_sorted[i + 1].timestamp if i + 1 < len(nav_sorted) else nav.timestamp + 60_000
        visits[path].append((nav.timestamp, end_ts))

    return visits


def _inputs_in_range(
    input_events: list[InteractionEvent],
    start: int,
    end: int,
) -> list[InteractionEvent]:
    return [ev for ev in input_events if start <= ev.timestamp <= end]
