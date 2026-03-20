from __future__ import annotations

import re
from urllib.parse import urlparse

from src.posthog_pipeline.detection.models import Finding, FindingEvidence, ScreenshotHint
from src.posthog_pipeline.extraction.models import ConsoleEntry, NetworkRequest

_NET_ERR_RE = re.compile(r"net::ERR_\w+", re.IGNORECASE)
_FONT_EXTENSIONS = frozenset({".woff", ".woff2", ".ttf", ".otf", ".eot"})
_IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".ico", ".avif"})
_FONT_SLOW_THRESHOLD_MS = 3_000

_TRACKING_DOMAINS = frozenset({
    "alb.reddit.com",
    "www.facebook.com",
    "connect.facebook.net",
    "www.google-analytics.com",
    "google-analytics.com",
    "googleads.g.doubleclick.net",
    "www.googletagmanager.com",
    "bat.bing.com",
    "t.co",
    "analytics.tiktok.com",
    "cdn.segment.com",
    "px.ads.linkedin.com",
    "snap.licdn.com",
    "ct.pinterest.com",
    "static.hotjar.com",
    "www.clarity.ms",
})

_TRACKING_QUERY_HINTS = re.compile(
    r"event=|&id=a\d|pixel|track|beacon|collect|pagevisit",
    re.IGNORECASE,
)


def detect_asset_issues(
    network: list[NetworkRequest],
    console: list[ConsoleEntry],
) -> list[Finding]:
    findings: list[Finding] = []

    _check_console_net_errors(console, findings)
    _check_failed_asset_requests(network, findings)
    _check_slow_fonts(network, findings)

    return findings


def _check_console_net_errors(
    console: list[ConsoleEntry],
    findings: list[Finding],
) -> None:
    seen_errors: set[str] = set()

    for entry in console:
        if entry.level != "error":
            continue
        match = _NET_ERR_RE.search(entry.message)
        if not match:
            continue
        err_code = match.group(0)
        if err_code in seen_errors:
            continue
        seen_errors.add(err_code)
        findings.append(
            Finding(
                detector="asset_loading",
                severity="high",
                category="performance",
                signal="net_err_console",
                description=f"Network error in console: {err_code}",
                timestamp=entry.timestamp,
                evidence=FindingEvidence(
                    text_content=entry.message[:500],
                    screenshot_hint=ScreenshotHint(
                        from_ts=entry.timestamp - 1_000,
                        to_ts=entry.timestamp + 2_000,
                    ),
                ),
                confidence=0.9,
            )
        )


def _check_failed_asset_requests(
    network: list[NetworkRequest],
    findings: list[Finding],
) -> None:
    """Only detect failed font loads with real HTTP errors (4xx/5xx).

    Image failures are skipped entirely (too noisy in rrweb recordings).
    Status 0 is skipped for all asset types (browser-level block, not a
    server error).
    """
    seen_urls: set[str] = set()

    for req in network:
        if not _is_font_url(req.url):
            continue
        if req.status is None or req.status < 400:
            continue
        if _is_tracking_url(req.url):
            continue
        if req.url in seen_urls:
            continue
        seen_urls.add(req.url)

        findings.append(
            Finding(
                detector="asset_loading",
                severity="high",
                category="visual",
                signal="failed_font_load",
                description=f"Failed to load font: {req.url[:150]} (status {req.status})",
                timestamp=req.timestamp,
                evidence=FindingEvidence(
                    url=req.url,
                    network_request={
                        "url": req.url,
                        "status": req.status,
                        "method": req.method,
                    },
                    screenshot_hint=ScreenshotHint(
                        from_ts=req.timestamp - 1_000,
                        to_ts=req.timestamp + 2_000,
                    ),
                ),
                confidence=0.9,
            )
        )


def _check_slow_fonts(
    network: list[NetworkRequest],
    findings: list[Finding],
) -> None:
    for req in network:
        if not _is_font_url(req.url):
            continue
        if req.duration_ms is None or req.duration_ms < _FONT_SLOW_THRESHOLD_MS:
            continue
        findings.append(
            Finding(
                detector="asset_loading",
                severity="medium",
                category="performance",
                signal="slow_font_load",
                description=f"Font took {req.duration_ms:.0f}ms to load: {req.url[:150]}",
                timestamp=req.timestamp,
                evidence=FindingEvidence(
                    url=req.url,
                    network_request={
                        "url": req.url,
                        "duration_ms": req.duration_ms,
                        "status": req.status,
                    },
                    screenshot_hint=ScreenshotHint(
                        from_ts=req.timestamp,
                        to_ts=req.timestamp + int(req.duration_ms) + 1_000,
                    ),
                ),
                confidence=0.8,
            )
        )


def _url_path_lower(url: str) -> str:
    return url.lower().split("?")[0].split("#")[0]


def _is_font_url(url: str) -> bool:
    path = _url_path_lower(url)
    return any(path.endswith(ext) for ext in _FONT_EXTENSIONS)


def _is_image_url(url: str) -> bool:
    path = _url_path_lower(url)
    return any(path.endswith(ext) for ext in _IMAGE_EXTENSIONS)


def _is_asset_url(url: str) -> bool:
    return _is_font_url(url) or _is_image_url(url)


def _is_tracking_url(url: str) -> bool:
    try:
        domain = urlparse(url).netloc.lower()
    except Exception:
        return False
    if domain in _TRACKING_DOMAINS:
        return True
    path = _url_path_lower(url)
    if path.endswith(".gif") and _TRACKING_QUERY_HINTS.search(url):
        return True
    return False
