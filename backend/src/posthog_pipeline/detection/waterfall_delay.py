from __future__ import annotations

import re
from urllib.parse import urlparse

from src.posthog_pipeline.detection.models import Finding, FindingEvidence, ScreenshotHint
from src.posthog_pipeline.extraction.models import NetworkRequest

_SERIAL_CHAIN_MIN_LENGTH = 3
_SERIAL_CHAIN_GAP_MS = 50
_SERIAL_CHAIN_MIN_TOTAL_MS = 500
_THIRD_PARTY_BLOCK_THRESHOLD_MS = 10_000

_FRAMEWORK_CHUNK_RE = re.compile(
    r"/_next/static/|/chunks/|/webpack/|\.chunk\.(js|css)|\.module\.(js|css)",
    re.IGNORECASE,
)


def detect_waterfall_delays(network: list[NetworkRequest]) -> list[Finding]:
    findings: list[Finding] = []
    timed = [r for r in network if r.duration_ms is not None and r.duration_ms > 0]
    if not timed:
        return findings

    timed.sort(key=lambda r: r.timestamp)

    _check_sequential_chains(timed, findings)
    _check_third_party_blocking(timed, findings)

    return findings


def _request_end_ts(req: NetworkRequest) -> float:
    return req.timestamp + (req.duration_ms or 0)


def _domain(url: str) -> str:
    try:
        return urlparse(url).netloc.lower()
    except Exception:
        return ""


def _check_sequential_chains(
    requests: list[NetworkRequest],
    findings: list[Finding],
) -> None:
    by_domain: dict[str, list[NetworkRequest]] = {}
    for req in requests:
        d = _domain(req.url)
        if d:
            by_domain.setdefault(d, []).append(req)

    for domain, reqs in by_domain.items():
        if len(reqs) < _SERIAL_CHAIN_MIN_LENGTH:
            continue

        chain_start = 0
        for i in range(1, len(reqs)):
            prev_end = _request_end_ts(reqs[i - 1])
            gap = reqs[i].timestamp - prev_end
            if gap < -_SERIAL_CHAIN_GAP_MS:
                chain_start = i
                continue

            chain_length = i - chain_start + 1
            if chain_length >= _SERIAL_CHAIN_MIN_LENGTH:
                total_ms = _request_end_ts(reqs[i]) - reqs[chain_start].timestamp
                if total_ms < _SERIAL_CHAIN_MIN_TOTAL_MS:
                    continue
                chain_reqs = reqs[chain_start:i + 1]
                if all(_FRAMEWORK_CHUNK_RE.search(r.url) for r in chain_reqs):
                    continue
                chain_items = [
                    {"url": r.url, "duration_ms": round(r.duration_ms or 0)}
                    for r in chain_reqs
                ]
                findings.append(
                    Finding(
                        detector="waterfall_delay",
                        severity="medium",
                        category="performance",
                        signal="sequential_request_chain",
                        description=(
                            f"Detected {chain_length} sequential requests to {domain} "
                            f"spanning {total_ms:.0f}ms in total"
                        ),
                        timestamp=reqs[chain_start].timestamp,
                        evidence=FindingEvidence(
                            url=reqs[chain_start].url,
                            network_request={
                                "chain_length": chain_length,
                                "domain": domain,
                                "total_ms": total_ms,
                                "chain": chain_items,
                            },
                            screenshot_hint=ScreenshotHint(
                                from_ts=reqs[chain_start].timestamp,
                                to_ts=int(_request_end_ts(reqs[i])) + 1_000,
                            ),
                        ),
                        confidence=0.7,
                    )
                )
                return


def _check_third_party_blocking(
    requests: list[NetworkRequest],
    findings: list[Finding],
) -> None:
    if not requests:
        return

    domains = {_domain(r.url) for r in requests}
    if len(domains) < 2:
        return

    domain_counts: dict[str, int] = {}
    for r in requests:
        d = _domain(r.url)
        domain_counts[d] = domain_counts.get(d, 0) + 1

    primary_domain = max(domain_counts, key=lambda d: domain_counts[d])

    for req in requests:
        d = _domain(req.url)
        if d == primary_domain:
            continue
        if (req.duration_ms or 0) >= _THIRD_PARTY_BLOCK_THRESHOLD_MS:
            findings.append(
                Finding(
                    detector="waterfall_delay",
                    severity="high",
                    category="performance",
                    signal="slow_blocking_request",
                    description=(
                        f"External or cross-origin request to {d} blocked for "
                        f"{req.duration_ms:.0f}ms"
                    ),
                    timestamp=req.timestamp,
                    evidence=FindingEvidence(
                        url=req.url,
                        network_request={
                            "url": req.url,
                            "domain": d,
                            "duration_ms": req.duration_ms,
                            "status": req.status,
                        },
                        screenshot_hint=ScreenshotHint(
                            from_ts=req.timestamp,
                            to_ts=int(_request_end_ts(req)) + 1_000,
                        ),
                    ),
                    confidence=0.75,
                    confidence_tier=2,
                )
            )
            return


