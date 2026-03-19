from __future__ import annotations

import logging
from dataclasses import dataclass, field

from src.posthog_pipeline.detection.models import Finding

logger = logging.getLogger(__name__)

_CLUSTER_GAP_MS = 10_000


@dataclass
class SignalCluster:
    findings: list[Finding] = field(default_factory=list)
    min_ts: int = 0
    max_ts: int = 0

    @property
    def signal_names(self) -> list[str]:
        return list(dict.fromkeys(f.signal for f in self.findings))

    @property
    def center_of_gravity(self) -> int:
        """Median timestamp of the cluster's findings."""
        timestamps = sorted(f.timestamp for f in self.findings)
        if not timestamps:
            return 0
        mid = len(timestamps) // 2
        if len(timestamps) % 2 == 0:
            return (timestamps[mid - 1] + timestamps[mid]) // 2
        return timestamps[mid]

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
        cog_offset = offset(c.center_of_gravity)
        cog_sec = f"{cog_offset / 1000:.1f}s" if cog_offset is not None else "n/a"
        logger.info(
            "  Cluster %d: %d signals %s, span=%dms, cog=%s (min_ts=%d, max_ts=%d)",
            i, len(c.findings), c.signal_names, c.window_duration_ms,
            cog_sec, c.min_ts, c.max_ts,
        )
    return clusters


def _cog_label(cluster: SignalCluster, session_start_ms: int | None) -> str:
    """Human-readable center-of-gravity offset from session start."""
    if session_start_ms is None:
        return f"{cluster.center_of_gravity}ms"
    return f"{(cluster.center_of_gravity - session_start_ms) / 1000:.1f}s"


def select_top_clusters(
    clusters: list[SignalCluster],
    max_clusters: int,
    session_start_ms: int | None = None,
) -> list[SignalCluster]:
    """Pick the top *max_clusters* clusters, balancing signal count and spread.

    Uses a greedy strategy: the first pick is the cluster with the most
    findings, then each subsequent pick maximises a combined score of
    normalised finding count + normalised minimum distance to the
    already-selected clusters.
    """
    logger.info(
        "select_top_clusters: %d clusters, max_clusters=%d",
        len(clusters), max_clusters,
    )
    for i, c in enumerate(clusters):
        logger.info(
            "  Candidate %d: %d signals %s, cog=%s",
            i, len(c.findings), c.signal_names,
            _cog_label(c, session_start_ms),
        )

    if len(clusters) <= max_clusters:
        logger.info("All %d clusters within limit, keeping all", len(clusters))
        return clusters

    max_count = max(len(c.findings) for c in clusters)
    session_span = max(1, max(c.max_ts for c in clusters) - min(c.min_ts for c in clusters))

    remaining = list(range(len(clusters)))
    selected_indices: list[int] = []

    best_idx = max(remaining, key=lambda i: len(clusters[i].findings))
    selected_indices.append(best_idx)
    remaining.remove(best_idx)
    logger.info(
        "  Pick 1: cluster %d (%d signals, cog=%s) — highest signal count",
        best_idx, len(clusters[best_idx].findings),
        _cog_label(clusters[best_idx], session_start_ms),
    )

    while len(selected_indices) < max_clusters and remaining:
        best_score = -1.0
        best_candidate = remaining[0]

        for idx in remaining:
            norm_count = len(clusters[idx].findings) / max_count

            min_dist = min(
                abs(clusters[idx].center_of_gravity - clusters[s].center_of_gravity)
                for s in selected_indices
            )
            norm_dist = min_dist / session_span

            score = norm_count + norm_dist
            if score > best_score:
                best_score = score
                best_candidate = idx

        selected_indices.append(best_candidate)
        remaining.remove(best_candidate)
        logger.info(
            "  Pick %d: cluster %d (%d signals, cog=%s, score=%.3f)",
            len(selected_indices), best_candidate,
            len(clusters[best_candidate].findings),
            _cog_label(clusters[best_candidate], session_start_ms),
            best_score,
        )

    selected_set = set(selected_indices)
    dropped = [i for i in range(len(clusters)) if i not in selected_set]
    if dropped:
        logger.info(
            "  Dropped %d clusters: %s",
            len(dropped),
            [(i, len(clusters[i].findings), _cog_label(clusters[i], session_start_ms))
             for i in dropped],
        )

    selected_indices.sort()
    result = [clusters[i] for i in selected_indices]

    logger.info(
        "Final selection: %d/%d clusters (indices=%s, signals=%s)",
        len(result), len(clusters), selected_indices,
        [len(c.findings) for c in result],
    )
    return result
