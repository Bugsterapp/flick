from __future__ import annotations

from src.posthog_pipeline.detection.models import Finding, FindingEvidence, ScreenshotHint
from src.posthog_pipeline.extraction.models import InteractionEvent

_GAP_THRESHOLD_MS = 30_000
_GAP_MAX_MS = 120_000
_USER_INTERACTION_TYPES = frozenset({"click", "scroll", "input"})

_DETECTOR = "inactivity_gap"


def detect_inactivity_gaps(interactions: list[InteractionEvent]) -> list[Finding]:
    user_interactions = [
        ev for ev in interactions if ev.interaction_type in _USER_INTERACTION_TYPES
    ]
    if len(user_interactions) < 2:
        return []

    user_interactions.sort(key=lambda e: e.timestamp)
    findings: list[Finding] = []

    for i in range(1, len(user_interactions)):
        gap_ms = user_interactions[i].timestamp - user_interactions[i - 1].timestamp
        if _GAP_THRESHOLD_MS <= gap_ms <= _GAP_MAX_MS:
            ts = user_interactions[i - 1].timestamp
            findings.append(
                Finding(
                    detector=_DETECTOR,
                    severity="low",
                    category="navigation",
                    signal="inactivity_gap",
                    description=(
                        f"User inactive for {gap_ms / 1000:.1f}s between interactions "
                        f"(possible confusion or distraction)"
                    ),
                    timestamp=ts,
                    evidence=FindingEvidence(
                        screenshot_hint=ScreenshotHint(
                            from_ts=ts,
                            to_ts=ts + gap_ms,
                        ),
                    ),
                    confidence=0.40,
                    confidence_tier=3,
                )
            )

    return findings
