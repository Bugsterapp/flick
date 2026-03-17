from __future__ import annotations

import re

from src.posthog_pipeline.detection.models import Finding, FindingEvidence, ScreenshotHint
from src.posthog_pipeline.extraction.models import DOMSnapshot, DOMTextNode

_CODE_TAGS = frozenset({"code", "pre", "kbd", "samp", "var", "textarea", "input"})

# Matches numbers that look like prices (X.XX with 2 decimal places).
# Currency context is checked separately via _CURRENCY_CONTEXT_RE.
_BARE_PRICE_RE = re.compile(r"\b\d{1,7}\.\d{2}\b")
_CURRENCY_CONTEXT_RE = re.compile(r"[\$€£¥₹]|USD|EUR|GBP|price|cost|amount|total|subtotal", re.IGNORECASE)

# Raw decimal that likely should be a percentage (0.XX without %).
_RAW_DECIMAL_PERCENT_RE = re.compile(r"\b0\.\d{1,4}\b")
_PERCENT_CONTEXT_RE = re.compile(r"%|percent|rate|ratio|probability|chance", re.IGNORECASE)

# Unix epoch in milliseconds (13 digits) or seconds (10 digits) appearing as text.
_EPOCH_MS_RE = re.compile(r"\b1[5-9]\d{11}\b")
_EPOCH_S_RE = re.compile(r"\b1[5-9]\d{8}\b")

_ID_CONTEXT_RE = re.compile(
    r"\b(id|key|project|session|token|ref|commit|hash|uuid|slug)\b",
    re.IGNORECASE,
)
_TECHNICAL_CONTEXT_RE = re.compile(
    r"\b(id|key|token|hash|code|version|runs|tests|count|total|session)\b",
    re.IGNORECASE,
)


def detect_data_transformation(dom_snapshots: list[DOMSnapshot]) -> list[Finding]:
    findings: list[Finding] = []
    seen: set[tuple[str, int]] = set()

    for snap in dom_snapshots:
        for node in snap.text_nodes:
            if _is_code_context(node):
                continue

            _check_unformatted_price(node, snap, findings, seen)
            _check_raw_decimal_percent(node, snap, findings, seen)
            _check_raw_epoch(node, snap, findings, seen)

    return findings


def _check_unformatted_price(
    node: DOMTextNode,
    snap: DOMSnapshot,
    findings: list[Finding],
    seen: set[tuple[str, int]],
) -> None:
    match = _BARE_PRICE_RE.search(node.text)
    if not match:
        return
    if float(match.group(0)) == 0.0:
        return
    if _CURRENCY_CONTEXT_RE.search(node.text):
        return
    if _TECHNICAL_CONTEXT_RE.search(node.text):
        return
    key = ("unformatted_price", node.node_id)
    if key in seen:
        return
    seen.add(key)
    findings.append(
        Finding(
            detector="data_transformation",
            severity="medium",
            category="visual",
            signal="unformatted_price",
            description="Number resembling a price displayed without currency formatting",
            timestamp=snap.timestamp,
            evidence=FindingEvidence(
                dom_node_id=node.node_id,
                text_content=node.text[:300],
                screenshot_hint=ScreenshotHint(
                    from_ts=snap.timestamp - 1_000,
                    to_ts=snap.timestamp + 2_000,
                ),
            ),
            confidence=0.5,
            confidence_tier=2,
        )
    )


def _check_raw_decimal_percent(
    node: DOMTextNode,
    snap: DOMSnapshot,
    findings: list[Finding],
    seen: set[tuple[str, int]],
) -> None:
    if not _RAW_DECIMAL_PERCENT_RE.search(node.text):
        return
    if not _PERCENT_CONTEXT_RE.search(node.text):
        return
    if "%" in node.text:
        return
    key = ("raw_decimal_percent", node.node_id)
    if key in seen:
        return
    seen.add(key)
    findings.append(
        Finding(
            detector="data_transformation",
            severity="medium",
            category="visual",
            signal="raw_decimal_percent",
            description="Raw decimal value displayed in percentage context without % formatting",
            timestamp=snap.timestamp,
            evidence=FindingEvidence(
                dom_node_id=node.node_id,
                text_content=node.text[:300],
                screenshot_hint=ScreenshotHint(
                    from_ts=snap.timestamp - 1_000,
                    to_ts=snap.timestamp + 2_000,
                ),
            ),
            confidence=0.6,
        )
    )


def _check_raw_epoch(
    node: DOMTextNode,
    snap: DOMSnapshot,
    findings: list[Finding],
    seen: set[tuple[str, int]],
) -> None:
    has_epoch = _EPOCH_MS_RE.search(node.text) or _EPOCH_S_RE.search(node.text)
    if not has_epoch:
        return
    if _ID_CONTEXT_RE.search(node.text):
        return
    key = ("raw_epoch_timestamp", node.node_id)
    if key in seen:
        return
    seen.add(key)
    findings.append(
        Finding(
            detector="data_transformation",
            severity="medium",
            category="visual",
            signal="raw_epoch_timestamp",
            description="Raw Unix epoch timestamp displayed instead of formatted date/time",
            timestamp=snap.timestamp,
            evidence=FindingEvidence(
                dom_node_id=node.node_id,
                text_content=node.text[:300],
                screenshot_hint=ScreenshotHint(
                    from_ts=snap.timestamp - 1_000,
                    to_ts=snap.timestamp + 2_000,
                ),
            ),
            confidence=0.7,
            confidence_tier=2,
        )
    )


def _is_code_context(node: DOMTextNode) -> bool:
    return (node.tag in _CODE_TAGS) or (node.parent_tag in _CODE_TAGS)
