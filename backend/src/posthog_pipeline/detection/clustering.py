from __future__ import annotations

import logging
from dataclasses import dataclass, field

from src.posthog_pipeline.detection.models import Finding

logger = logging.getLogger(__name__)

_CLUSTER_GAP_MS = 5000


@dataclass
class SignalCluster:
    findings: list[Finding] = field(default_factory=list)
    min_ts: int = 0
    max_ts: int = 0

    @property
    def signal_names(self) -> list[str]:
        return list(dict.fromkeys(f.signal for f in self.findings))

    @property
    def window_duration_ms(self) -> int:
        return self.max_ts - self.min_ts


def cluster_findings(
    findings: list[Finding],
    gap_ms: int = _CLUSTER_GAP_MS,
    session_start_ms: int | None = None,
) -> list[SignalCluster]:
    """Group findings within *gap_ms* of each other into clusters.

    Expects *findings* sorted by timestamp (ascending).  Iterates
    sequentially: if the next finding is within *gap_ms* of the current
    cluster's max timestamp it is absorbed; otherwise a new cluster
    starts.
    """
    if not findings:
        return []

    sorted_findings = sorted(findings, key=lambda f: f.timestamp)
    logger.info("Clustering %d findings with gap_ms=%d", len(sorted_findings), gap_ms)

    def offset(ts: int) -> int | None:
        if session_start_ms is None:
            return None
        return ts - session_start_ms

    first = sorted_findings[0]
    current = SignalCluster(
        findings=[first],
        min_ts=first.timestamp,
        max_ts=first.timestamp,
    )
    first_offset = offset(first.timestamp)
    logger.info(
        "Start cluster 0 with signal='%s' at ts=%d (offset=%s)",
        first.signal,
        first.timestamp,
        f"{first_offset}ms" if first_offset is not None else "n/a",
    )

    clusters: list[SignalCluster] = []

    for finding in sorted_findings[1:]:
        gap = finding.timestamp - current.max_ts
        if gap <= gap_ms:
            logger.info(
                "  -> Merged signal='%s' at ts=%d (gap=%dms <= %dms)",
                finding.signal, finding.timestamp, gap, gap_ms
            )
            current.findings.append(finding)
            current.max_ts = max(current.max_ts, finding.timestamp)
        else:
            logger.info(
                "  -> Split signal='%s' at ts=%d (gap=%dms > %dms)",
                finding.signal, finding.timestamp, gap, gap_ms
            )
            clusters.append(current)
            current = SignalCluster(
                findings=[finding],
                min_ts=finding.timestamp,
                max_ts=finding.timestamp,
            )

    clusters.append(current)
    logger.info(
        "Finished clustering: %d findings -> %d clusters",
        len(sorted_findings), len(clusters)
    )
    for i, c in enumerate(clusters):
        logger.info(
            "  Cluster %d: %d signals %s, span=%dms (min_ts=%d, max_ts=%d)",
            i, len(c.findings), c.signal_names, c.window_duration_ms, c.min_ts, c.max_ts
        )
    return clusters
