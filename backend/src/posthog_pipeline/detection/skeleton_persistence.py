from __future__ import annotations

import re

from src.posthog_pipeline.detection.models import Finding, FindingEvidence, ScreenshotHint
from src.posthog_pipeline.extraction.models import DOMNodeRegistry, MutationRecord

_SKELETON_CLASS_PATTERN = re.compile(
    r"\b(skeleton|shimmer|placeholder-glow|placeholder-wave|loading-pulse)\b",
    re.IGNORECASE,
)
_PERSISTENCE_THRESHOLD_MS = 10000

_DETECTOR = "skeleton_persistence"


def detect_skeleton_persistence(
    mutation_log: list[MutationRecord],
    node_registry: DOMNodeRegistry | None,
) -> list[Finding]:
    findings: list[Finding] = []
    skeleton_appeared: dict[int, int] = {}
    skeleton_removed: set[int] = set()

    for record in mutation_log:
        for node in record.added_nodes:
            if _is_skeleton(node.classes, node.attributes):
                if node.node_id not in skeleton_appeared:
                    skeleton_appeared[node.node_id] = record.timestamp

        for nid in record.removed_node_ids:
            skeleton_removed.add(nid)

        for attr in record.attribute_changes:
            if attr.attr == "aria-busy" and attr.value != "true":
                skeleton_removed.add(attr.node_id)
            if attr.attr == "class" and attr.value is not None:
                if not _SKELETON_CLASS_PATTERN.search(attr.value):
                    skeleton_removed.add(attr.node_id)

    last_ts = mutation_log[-1].timestamp if mutation_log else 0
    seen: set[int] = set()

    for nid, appeared_ts in skeleton_appeared.items():
        if nid in skeleton_removed:
            continue
        if nid in seen:
            continue

        duration_ms = last_ts - appeared_ts
        if duration_ms < _PERSISTENCE_THRESHOLD_MS:
            continue

        seen.add(nid)
        tag = "div"
        if node_registry:
            info = node_registry.lookup(nid)
            if info:
                tag = info.tag

        findings.append(
            Finding(
                detector=_DETECTOR,
                severity="medium",
                category="performance",
                signal="skeleton_persistence",
                description=(
                    f"Loading skeleton <{tag}> persisted for {duration_ms / 1000:.1f}s without being removed"
                ),
                timestamp=appeared_ts,
                evidence=FindingEvidence(
                    dom_node_id=nid,
                    screenshot_hint=ScreenshotHint(
                        from_ts=appeared_ts,
                        to_ts=appeared_ts + duration_ms,
                    ),
                ),
                confidence=0.65,
                confidence_tier=2,
            )
        )

    return findings


def _is_skeleton(classes: list[str], attributes: dict[str, str]) -> bool:
    if attributes.get("aria-busy") == "true":
        return True
    class_str = " ".join(classes)
    return bool(_SKELETON_CLASS_PATTERN.search(class_str))
