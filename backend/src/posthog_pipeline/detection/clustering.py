from __future__ import annotations

from dataclasses import dataclass, field

from src.posthog_pipeline.detection.models import Finding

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

    first = sorted_findings[0]
    current = SignalCluster(
        findings=[first],
        min_ts=first.timestamp,
        max_ts=first.timestamp,
    )
    clusters: list[SignalCluster] = []

    for finding in sorted_findings[1:]:
        if finding.timestamp - current.max_ts <= gap_ms:
            current.findings.append(finding)
            current.max_ts = max(current.max_ts, finding.timestamp)
        else:
            clusters.append(current)
            current = SignalCluster(
                findings=[finding],
                min_ts=finding.timestamp,
                max_ts=finding.timestamp,
            )

    clusters.append(current)
    return clusters
