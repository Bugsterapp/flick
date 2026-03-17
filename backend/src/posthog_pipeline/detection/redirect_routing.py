from __future__ import annotations

from urllib.parse import urlparse

from src.posthog_pipeline.detection.models import Finding, FindingEvidence, ScreenshotHint
from src.posthog_pipeline.extraction.models import NavigationEvent

_RAPID_RELOAD_MIN_MS = 200
_RAPID_RELOAD_MAX_MS = 2_000
_REDIRECT_CHAIN_WINDOW_MS = 5_000
_REDIRECT_CHAIN_MIN_LENGTH = 6


def detect_redirect_issues(navigation: list[NavigationEvent]) -> list[Finding]:
    findings: list[Finding] = []
    if len(navigation) < 2:
        return findings

    _check_url_loops(navigation, findings)
    _check_rapid_reloads(navigation, findings)
    _check_redirect_chains(navigation, findings)

    return findings


def _normalise_url(url: str) -> str:
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}{parsed.path}".rstrip("/")


def _check_url_loops(
    navigation: list[NavigationEvent],
    findings: list[Finding],
) -> None:
    if len(navigation) < 3:
        return

    for i in range(len(navigation) - 2):
        a = _normalise_url(navigation[i].url)
        b = _normalise_url(navigation[i + 1].url)
        c = _normalise_url(navigation[i + 2].url)

        if a == c and a != b:
            if b.startswith(a + "/"):
                continue
            window_ms = navigation[i + 2].timestamp - navigation[i].timestamp
            if window_ms > 30_000:
                continue
            findings.append(
                Finding(
                    detector="redirect_routing",
                    severity="high",
                    category="navigation",
                    signal="url_loop",
                    description=f"Navigation loop detected: {a} -> {b} -> {a}",
                    timestamp=navigation[i].timestamp,
                    evidence=FindingEvidence(
                        url=a,
                        screenshot_hint=ScreenshotHint(
                            from_ts=navigation[i].timestamp,
                            to_ts=navigation[i + 2].timestamp + 1_000,
                        ),
                    ),
                    confidence=0.85,
                )
            )
            return


def _check_rapid_reloads(
    navigation: list[NavigationEvent],
    findings: list[Finding],
) -> None:
    for i in range(1, len(navigation)):
        prev = navigation[i - 1]
        curr = navigation[i]
        delta = curr.timestamp - prev.timestamp
        if delta < _RAPID_RELOAD_MIN_MS or delta > _RAPID_RELOAD_MAX_MS:
            continue
        if _normalise_url(prev.url) == _normalise_url(curr.url):
            findings.append(
                Finding(
                    detector="redirect_routing",
                    severity="medium",
                    category="navigation",
                    signal="rapid_same_url_reload",
                    description=f"Same page loaded twice within {delta}ms: {curr.url}",
                    timestamp=curr.timestamp,
                    evidence=FindingEvidence(
                        url=curr.url,
                        screenshot_hint=ScreenshotHint(
                            from_ts=prev.timestamp,
                            to_ts=curr.timestamp + 1_000,
                        ),
                    ),
                    confidence=0.75,
                )
            )
            return


def _url_parent(url: str) -> str:
    """Return the parent path of a URL (everything up to the last segment)."""
    parsed = urlparse(url)
    path = parsed.path.rstrip("/")
    parent = path.rsplit("/", 1)[0] if "/" in path else path
    return f"{parsed.scheme}://{parsed.netloc}{parent}"


def _is_spa_routing_pattern(urls: list[str]) -> bool:
    """Return True if the chain looks like intentional SPA tab/routing navigation.

    Covers these patterns:
    - Pure nesting: /a -> /a/b -> /a/b/c (each URL is a prefix of the next)
    - Sibling + nesting: /a/tests -> /a/settings -> /a/settings/info
      (transitions are either between siblings sharing the same parent or nesting)
    - Deep common prefix: all URLs share >= 3 path segments (dashboard navigation)
    """
    if len(urls) < 2:
        return True

    if _common_prefix_depth(urls) >= 3:
        return True

    for i in range(len(urls) - 1):
        is_nesting = urls[i + 1].startswith(urls[i] + "/") or urls[i + 1].startswith(urls[i])
        is_sibling = _url_parent(urls[i]) == _url_parent(urls[i + 1])
        if not is_nesting and not is_sibling:
            return False
    return True


def _paths_only(urls: list[str]) -> list[str]:
    """Extract just the path component from each URL (no query/fragment)."""
    return [urlparse(u).path.rstrip("/") or "/" for u in urls]


def _common_prefix_depth(urls: list[str]) -> int:
    """Count how many path segments all URLs share from the root."""
    paths = [urlparse(u).path.rstrip("/").split("/") for u in urls]
    if not paths:
        return 0
    depth = 0
    for parts in zip(*paths):
        if len(set(parts)) == 1:
            depth += 1
        else:
            break
    return depth


def _check_redirect_chains(
    navigation: list[NavigationEvent],
    findings: list[Finding],
) -> None:
    chain_start = 0

    for i in range(1, len(navigation)):
        delta = navigation[i].timestamp - navigation[i - 1].timestamp
        if delta > _REDIRECT_CHAIN_WINDOW_MS:
            chain_start = i
            continue

        chain_length = i - chain_start + 1
        if chain_length < _REDIRECT_CHAIN_MIN_LENGTH:
            continue

        raw_urls = [navigation[j].url for j in range(chain_start, i + 1)]
        urls_in_chain = [_normalise_url(u) for u in raw_urls]
        if len(set(urls_in_chain)) < 2:
            continue

        paths = _paths_only(raw_urls)
        if len(set(paths)) == 1:
            continue

        if _is_spa_routing_pattern(urls_in_chain):
            continue

        findings.append(
            Finding(
                detector="redirect_routing",
                severity="high",
                category="navigation",
                signal="redirect_chain",
                description=f"{chain_length} redirects in quick succession: {' -> '.join(urls_in_chain[:5])}",
                timestamp=navigation[chain_start].timestamp,
                evidence=FindingEvidence(
                    url=navigation[chain_start].url,
                    screenshot_hint=ScreenshotHint(
                        from_ts=navigation[chain_start].timestamp,
                        to_ts=navigation[i].timestamp + 1_000,
                    ),
                ),
                confidence=0.8,
            )
        )
        return
