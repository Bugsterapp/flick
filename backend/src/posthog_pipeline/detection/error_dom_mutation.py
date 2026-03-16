from __future__ import annotations

import re

from src.posthog_pipeline.detection.models import Finding, FindingEvidence, ScreenshotHint
from src.posthog_pipeline.extraction.models import DOMNodeRegistry, MutationRecord

_ERROR_CLASS_PATTERN = re.compile(
    r"\b(error|alert|toast|warning|danger|fail|failure)\b", re.IGNORECASE
)
_ALERT_ROLES = frozenset({"alert", "alertdialog"})

_DETECTOR = "error_dom_mutation"


def detect_error_dom_mutations(
    mutation_log: list[MutationRecord],
    node_registry: DOMNodeRegistry | None,
) -> list[Finding]:
    findings: list[Finding] = []
    seen: set[tuple[str, int]] = set()

    for record in mutation_log:
        for node in record.added_nodes:
            signals = _check_node_error_patterns(node)
            for signal, desc in signals:
                key = (signal, node.node_id)
                if key in seen:
                    continue
                seen.add(key)

                findings.append(
                    Finding(
                        detector=_DETECTOR,
                        severity="high" if signal == "error_dom_mutation" else "medium",
                        category="visual",
                        signal=signal,
                        description=desc,
                        timestamp=record.timestamp,
                        evidence=FindingEvidence(
                            dom_node_id=node.node_id,
                            text_content=f"<{node.tag} class=\"{' '.join(node.classes)}\">",
                            screenshot_hint=ScreenshotHint(
                                from_ts=record.timestamp - 1000,
                                to_ts=record.timestamp + 3000,
                            ),
                        ),
                        confidence=0.85,
                        confidence_tier=1,
                    )
                )

        for attr in record.attribute_changes:
            if attr.attr == "aria-invalid" and attr.value == "true":
                key = ("form_validation_error", attr.node_id)
                if key in seen:
                    continue
                seen.add(key)

                tag = "unknown"
                if node_registry:
                    info = node_registry.lookup(attr.node_id)
                    if info:
                        tag = info.tag

                findings.append(
                    Finding(
                        detector=_DETECTOR,
                        severity="medium",
                        category="visual",
                        signal="form_validation_error",
                        description=f"Form field <{tag}> marked as invalid via aria-invalid",
                        timestamp=record.timestamp,
                        evidence=FindingEvidence(
                            dom_node_id=attr.node_id,
                            screenshot_hint=ScreenshotHint(
                                from_ts=record.timestamp - 1000,
                                to_ts=record.timestamp + 3000,
                            ),
                        ),
                        confidence=0.80,
                        confidence_tier=1,
                    )
                )

    return findings


def _check_node_error_patterns(node) -> list[tuple[str, str]]:
    results: list[tuple[str, str]] = []
    class_str = " ".join(node.classes)
    role = node.attributes.get("role", "").lower()

    if _ERROR_CLASS_PATTERN.search(class_str):
        results.append((
            "error_dom_mutation",
            f"Error-pattern element added: <{node.tag} class=\"{class_str}\">",
        ))

    if role in _ALERT_ROLES:
        results.append((
            "error_dom_mutation",
            f"Alert role element added: <{node.tag} role=\"{role}\">",
        ))

    return results
