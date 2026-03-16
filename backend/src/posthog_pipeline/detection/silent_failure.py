from __future__ import annotations

import bisect
import re

from src.posthog_pipeline.detection.models import Finding, FindingEvidence, ScreenshotHint
from src.posthog_pipeline.extraction.models import (
    DOMNodeRegistry,
    MutationRecord,
    NetworkRequest,
)

_ERROR_RESPONSE_WINDOW_MS = 2000
_ERROR_CLASS_PATTERN = re.compile(
    r"\b(error|alert|toast|warning|danger|fail|failure)\b", re.IGNORECASE
)
_ALERT_ROLES = frozenset({"alert", "alertdialog"})

_DETECTOR = "silent_failure"


def detect_silent_failures(
    network: list[NetworkRequest],
    mutation_log: list[MutationRecord],
    node_registry: DOMNodeRegistry | None,
) -> list[Finding]:
    findings: list[Finding] = []
    mutation_timestamps = [r.timestamp for r in mutation_log]
    seen_urls: set[str] = set()

    for req in network:
        if req.status is None or req.status < 400:
            continue

        url_key = req.url[:200]
        if url_key in seen_urls:
            continue

        has_error_ui = _error_ui_appeared_after(
            req.timestamp, mutation_log, mutation_timestamps
        )
        if has_error_ui:
            continue

        seen_urls.add(url_key)
        findings.append(
            Finding(
                detector=_DETECTOR,
                severity="high",
                category="logic",
                signal="silent_failure",
                description=(
                    f"HTTP {req.status} from {_truncate_url(req.url)} "
                    f"with no error UI shown within {_ERROR_RESPONSE_WINDOW_MS}ms"
                ),
                timestamp=req.timestamp,
                evidence=FindingEvidence(
                    url=req.url,
                    network_request={
                        "url": req.url,
                        "method": req.method,
                        "status": req.status,
                    },
                    screenshot_hint=ScreenshotHint(
                        from_ts=req.timestamp - 1000,
                        to_ts=req.timestamp + 4000,
                    ),
                ),
                confidence=0.70,
                confidence_tier=2,
            )
        )

    return findings


def _error_ui_appeared_after(
    request_ts: int,
    mutation_log: list[MutationRecord],
    mutation_timestamps: list[int],
) -> bool:
    start = bisect.bisect_left(mutation_timestamps, request_ts)
    end = bisect.bisect_right(mutation_timestamps, request_ts + _ERROR_RESPONSE_WINDOW_MS)

    for i in range(start, min(end, len(mutation_log))):
        record = mutation_log[i]
        for node in record.added_nodes:
            class_str = " ".join(node.classes)
            role = node.attributes.get("role", "").lower()
            if _ERROR_CLASS_PATTERN.search(class_str) or role in _ALERT_ROLES:
                return True
        for attr in record.attribute_changes:
            if attr.attr == "aria-invalid" and attr.value == "true":
                return True
    return False


def _truncate_url(url: str) -> str:
    if len(url) <= 80:
        return url
    return url[:77] + "..."
