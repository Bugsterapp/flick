from __future__ import annotations

import re

from src.posthog_pipeline.detection.models import Finding, FindingEvidence, ScreenshotHint
from src.posthog_pipeline.extraction.models import DOMSnapshot, DOMTextNode

_CODE_TAGS = frozenset({"code", "pre", "kbd", "samp", "var", "textarea"})

_LITERAL_PATTERNS: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"\bundefined\b", re.IGNORECASE), "literal_undefined_in_dom", "Literal \"undefined\" rendered in the UI"),
    (re.compile(r"\bnull\b", re.IGNORECASE), "literal_null_in_dom", "Literal \"null\" rendered in the UI"),
    (re.compile(r"\[object Object\]"), "object_object_in_dom", "\"[object Object]\" rendered in the UI"),
    (re.compile(r"\bNaN\b"), "nan_in_dom", "\"NaN\" rendered in the UI"),
]

_ISO_DATETIME_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}")
_RAW_JSON_RE = re.compile(r'^[\{\[].*[\}\]]$', re.DOTALL)

_SEVERITY_MAP: dict[str, str] = {
    "literal_undefined_in_dom": "high",
    "literal_null_in_dom": "high",
    "object_object_in_dom": "high",
    "nan_in_dom": "high",
    "raw_iso_datetime_in_dom": "medium",
    "raw_json_in_dom": "medium",
}


def detect_content_overflow(dom_snapshots: list[DOMSnapshot]) -> list[Finding]:
    findings: list[Finding] = []
    seen: set[tuple[str, int]] = set()

    for snap in dom_snapshots:
        for node in snap.text_nodes:
            if _is_code_context(node):
                continue

            for pattern, signal, desc in _LITERAL_PATTERNS:
                if pattern.search(node.text):
                    key = (signal, node.node_id)
                    if key in seen:
                        continue
                    seen.add(key)
                    findings.append(_make_finding(signal, desc, snap, node))

            if _ISO_DATETIME_RE.search(node.text) and not _is_code_context(node):
                key = ("raw_iso_datetime_in_dom", node.node_id)
                if key not in seen:
                    seen.add(key)
                    findings.append(
                        _make_finding(
                            "raw_iso_datetime_in_dom",
                            "Raw ISO timestamp displayed to user instead of formatted date",
                            snap,
                            node,
                        )
                    )

            text_stripped = node.text.strip()
            if len(text_stripped) > 10 and _RAW_JSON_RE.match(text_stripped):
                key = ("raw_json_in_dom", node.node_id)
                if key not in seen:
                    seen.add(key)
                    findings.append(
                        _make_finding(
                            "raw_json_in_dom",
                            "Raw JSON string rendered in the UI",
                            snap,
                            node,
                        )
                    )

    return findings


def _is_code_context(node: DOMTextNode) -> bool:
    return (node.tag in _CODE_TAGS) or (node.parent_tag in _CODE_TAGS)


def _make_finding(
    signal: str,
    description: str,
    snap: DOMSnapshot,
    node: DOMTextNode,
) -> Finding:
    return Finding(
        detector="content_overflow",
        severity=_SEVERITY_MAP.get(signal, "medium"),
        category="visual",
        signal=signal,
        description=description,
        timestamp=snap.timestamp,
        evidence=FindingEvidence(
            dom_node_id=node.node_id,
            text_content=node.text[:500],
            screenshot_hint=ScreenshotHint(
                from_ts=snap.timestamp - 1_000,
                to_ts=snap.timestamp + 2_000,
            ),
        ),
        confidence=0.9 if signal.startswith("literal_") or signal == "object_object_in_dom" else 0.7,
    )
