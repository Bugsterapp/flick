from __future__ import annotations

import bisect
import re

from src.posthog_pipeline.detection.models import Finding, FindingEvidence, ScreenshotHint
from src.posthog_pipeline.extraction.models import DOMSnapshot, DOMTextNode, NavigationEvent

_CODE_TAGS = frozenset({"code", "pre", "kbd", "samp", "var", "textarea"})

_DETECTOR = "error_page_text"

_FULL_PAGE_TEXT_NODE_THRESHOLD = 5

_ERROR_PAGE_PATTERNS: list[tuple[re.Pattern[str], str, str]] = [
    # --- Error boundaries (all frameworks) ---
    (re.compile(r"application error.*client-side exception", re.IGNORECASE),
     "error_boundary", "Error boundary page displayed to user"),
    (re.compile(r"something went wrong", re.IGNORECASE),
     "error_boundary", "Error boundary: 'Something went wrong'"),
    (re.compile(r"an (unexpected )?error (has )?occurred", re.IGNORECASE),
     "error_boundary", "Error boundary: unexpected error occurred"),
    (re.compile(r"error occurred while rendering", re.IGNORECASE),
     "error_boundary", "Error boundary: render error"),
    (re.compile(r"an error occurred in a server component", re.IGNORECASE),
     "error_boundary", "Server component error boundary"),

    # --- Server error pages ---
    (re.compile(r"500\s*[-:|]?\s*internal server error", re.IGNORECASE),
     "server_error_page", "500 Internal Server Error page"),
    (re.compile(r"502\s*[-:|]?\s*bad gateway", re.IGNORECASE),
     "server_error_page", "502 Bad Gateway page"),
    (re.compile(r"503\s*[-:|]?\s*service unavailable", re.IGNORECASE),
     "server_error_page", "503 Service Unavailable page"),

    # --- Runtime / hydration errors ---
    (re.compile(r"unhandled runtime error", re.IGNORECASE),
     "runtime_error_page", "Unhandled runtime error page (dev mode)"),
    (re.compile(r"hydration (failed|error|mismatch)", re.IGNORECASE),
     "hydration_error", "Hydration error displayed to user"),

    # --- Asset / chunk loading failures ---
    (re.compile(r"loading chunk \S+ failed", re.IGNORECASE),
     "chunk_load_error", "Chunk loading failure displayed to user"),
    (re.compile(r"failed to load (resource|module|script)", re.IGNORECASE),
     "asset_load_error_page", "Asset load failure displayed to user"),

    # --- Browser error pages ---
    (re.compile(r"this page (isn.t|is not) working", re.IGNORECASE),
     "browser_error_page", "Browser error page shown to user"),
    (re.compile(r"this site can.t be reached", re.IGNORECASE),
     "browser_error_page", "Browser connectivity error page"),
]


def detect_error_page_text(
    dom_snapshots: list[DOMSnapshot],
    navigation: list[NavigationEvent],
) -> list[Finding]:
    findings: list[Finding] = []
    seen: set[tuple[str, str]] = set()
    nav_timestamps = [n.timestamp for n in navigation]

    for snap in dom_snapshots:
        non_empty_count = sum(1 for n in snap.text_nodes if n.text.strip())
        is_full_page_error = non_empty_count <= _FULL_PAGE_TEXT_NODE_THRESHOLD

        for node in snap.text_nodes:
            if _is_code_context(node):
                continue

            for pattern, signal, desc in _ERROR_PAGE_PATTERNS:
                if not pattern.search(node.text):
                    continue

                text_snippet = node.text[:200].strip()
                key = (signal, text_snippet)
                if key in seen:
                    continue
                seen.add(key)

                url = _resolve_url(snap.timestamp, navigation, nav_timestamps)

                if is_full_page_error:
                    severity = "critical"
                    confidence = 0.95
                else:
                    severity = "high"
                    confidence = 0.85

                findings.append(
                    Finding(
                        detector=_DETECTOR,
                        severity=severity,
                        category="visual",
                        signal=signal,
                        description=desc,
                        timestamp=snap.timestamp,
                        evidence=FindingEvidence(
                            dom_node_id=node.node_id,
                            url=url,
                            text_content=node.text[:500],
                            screenshot_hint=ScreenshotHint(
                                from_ts=snap.timestamp - 1_000,
                                to_ts=snap.timestamp + 2_000,
                            ),
                        ),
                        confidence=confidence,
                    )
                )
                break

    return findings


def _is_code_context(node: DOMTextNode) -> bool:
    return (node.tag in _CODE_TAGS) or (node.parent_tag in _CODE_TAGS)


def _resolve_url(
    timestamp: int,
    navigation: list[NavigationEvent],
    nav_timestamps: list[int],
) -> str | None:
    if not navigation:
        return None
    idx = bisect.bisect_right(nav_timestamps, timestamp) - 1
    if idx < 0:
        return navigation[0].url if navigation else None
    return navigation[idx].url
