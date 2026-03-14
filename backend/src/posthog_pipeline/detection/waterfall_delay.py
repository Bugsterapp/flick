from __future__ import annotations

from urllib.parse import urlparse

from src.posthog_pipeline.detection.models import Finding, FindingEvidence, ScreenshotHint
from src.posthog_pipeline.extraction.models import NetworkRequest

_SERIAL_CHAIN_MIN_LENGTH = 3
_SERIAL_CHAIN_GAP_MS = 50
_THIRD_PARTY_BLOCK_THRESHOLD_MS = 2_000
_WATERFALL_TOTAL_THRESHOLD_MS = 5_000


def detect_waterfall_delays(network: list[NetworkRequest]) -> list[Finding]:
    findings: list[Finding] = []
    timed = [r for r in network if r.duration_ms is not None and r.duration_ms > 0]
    if not timed:
        return findings

    timed.sort(key=lambda r: r.timestamp)

    _check_serial_chains(timed, findings)
    _check_third_party_blocking(timed, findings)
    _check_total_waterfall(timed, findings)

    return findings


def _request_end_ts(req: NetworkRequest) -> float:
    return req.timestamp + (req.duration_ms or 0)


def _domain(url: str) -> str:
    try:
        return urlparse(url).netloc.lower()
    except Exception:
        return ""


def _check_serial_chains(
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
                findings.append(
                    Finding(
                        detector="waterfall_delay",
                        severity="medium",
                        category="performance",
                        signal="serial_request_chain",
                        description=(
                            f"{chain_length} sequential requests to {domain} "
                            f"forming a {total_ms:.0f}ms serial chain"
                        ),
                        timestamp=reqs[chain_start].timestamp,
                        evidence=FindingEvidence(
                            url=reqs[chain_start].url,
                            network_request={
                                "chain_length": chain_length,
                                "domain": domain,
                                "total_ms": total_ms,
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
                    signal="third_party_blocking",
                    description=(
                        f"Third-party request to {d} blocked for "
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
                )
            )
            return


def _check_total_waterfall(
    requests: list[NetworkRequest],
    findings: list[Finding],
) -> None:
    if len(requests) < 3:
        return

    first_ts = requests[0].timestamp
    last_end = max(_request_end_ts(r) for r in requests)
    total_ms = last_end - first_ts

    if total_ms >= _WATERFALL_TOTAL_THRESHOLD_MS:
        findings.append(
            Finding(
                detector="waterfall_delay",
                severity="medium",
                category="performance",
                signal="slow_total_waterfall",
                description=f"Total network waterfall spans {total_ms:.0f}ms across {len(requests)} requests",
                timestamp=first_ts,
                evidence=FindingEvidence(
                    network_request={
                        "total_ms": total_ms,
                        "request_count": len(requests),
                    },
                    screenshot_hint=ScreenshotHint(
                        from_ts=first_ts,
                        to_ts=int(last_end) + 1_000,
                    ),
                ),
                confidence=0.6,
            )
        )
