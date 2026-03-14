from __future__ import annotations

import bisect

from src.posthog_pipeline.detection.models import Finding, FindingEvidence, ScreenshotHint
from src.posthog_pipeline.extraction.models import NavigationEvent, NetworkRequest

_OVERSIZED_RESPONSE_BYTES = 1_048_576  # 1 MB
_REQUEST_FLOOD_COUNT = 50
_REQUEST_FLOOD_WINDOW_MS = 3_000
_BASE64_IMAGE_THRESHOLD_CHARS = 100_000  # ~75 KB decoded

_DOWNLOAD_EXTENSIONS = frozenset({
    ".zip", ".gz", ".tar", ".pdf", ".csv", ".xlsx",
    ".mp4", ".webm", ".mp3", ".wav", ".ogg",
})


def detect_payload_bloat(
    network: list[NetworkRequest],
    navigation: list[NavigationEvent],
) -> list[Finding]:
    findings: list[Finding] = []
    if not network:
        return findings

    _check_oversized_responses(network, findings)
    _check_request_flood(network, navigation, findings)
    _check_base64_images(network, findings)

    return findings


def _check_oversized_responses(
    network: list[NetworkRequest],
    findings: list[Finding],
) -> None:
    for req in network:
        if req.response_size is None or req.response_size < _OVERSIZED_RESPONSE_BYTES:
            continue
        if _is_download_url(req.url):
            continue
        size_mb = req.response_size / 1_048_576
        findings.append(
            Finding(
                detector="payload_bloat",
                severity="high",
                category="performance",
                signal="oversized_response",
                description=f"API response of {size_mb:.1f} MB from {req.url[:120]}",
                timestamp=req.timestamp,
                evidence=FindingEvidence(
                    url=req.url,
                    network_request={
                        "url": req.url,
                        "method": req.method,
                        "status": req.status,
                        "response_size": req.response_size,
                    },
                    screenshot_hint=ScreenshotHint(
                        from_ts=req.timestamp - 1_000,
                        to_ts=req.timestamp + 3_000,
                    ),
                ),
                confidence=0.9,
            )
        )


def _check_request_flood(
    network: list[NetworkRequest],
    navigation: list[NavigationEvent],
    findings: list[Finding],
) -> None:
    nav_timestamps = sorted(n.timestamp for n in navigation)
    if not nav_timestamps:
        return

    req_timestamps = sorted(r.timestamp for r in network)
    reported_navs: set[int] = set()

    for nav_ts in nav_timestamps:
        window_end = nav_ts + _REQUEST_FLOOD_WINDOW_MS
        start_idx = bisect.bisect_left(req_timestamps, nav_ts)
        end_idx = bisect.bisect_right(req_timestamps, window_end)
        count = end_idx - start_idx

        if count >= _REQUEST_FLOOD_COUNT and nav_ts not in reported_navs:
            reported_navs.add(nav_ts)
            findings.append(
                Finding(
                    detector="payload_bloat",
                    severity="high",
                    category="performance",
                    signal="request_flood_on_load",
                    description=f"{count} network requests within {_REQUEST_FLOOD_WINDOW_MS}ms of page load",
                    timestamp=nav_ts,
                    evidence=FindingEvidence(
                        screenshot_hint=ScreenshotHint(
                            from_ts=nav_ts,
                            to_ts=window_end,
                        ),
                    ),
                    confidence=0.85,
                )
            )


def _check_base64_images(
    network: list[NetworkRequest],
    findings: list[Finding],
) -> None:
    for req in network:
        if not req.url.startswith("data:image/"):
            continue
        if len(req.url) < _BASE64_IMAGE_THRESHOLD_CHARS:
            continue
        size_kb = len(req.url) * 3 // 4 // 1024
        findings.append(
            Finding(
                detector="payload_bloat",
                severity="medium",
                category="performance",
                signal="oversized_base64_image",
                description=f"Inline base64 image of ~{size_kb} KB embedded in page",
                timestamp=req.timestamp,
                evidence=FindingEvidence(
                    url=req.url[:200],
                    screenshot_hint=ScreenshotHint(
                        from_ts=req.timestamp - 1_000,
                        to_ts=req.timestamp + 2_000,
                    ),
                ),
                confidence=0.8,
            )
        )


def _is_download_url(url: str) -> bool:
    lower = url.lower().split("?")[0]
    return any(lower.endswith(ext) for ext in _DOWNLOAD_EXTENSIONS)
