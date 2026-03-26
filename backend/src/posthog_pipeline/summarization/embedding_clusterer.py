"""Embedding generation, dimensionality reduction, and clustering for session summaries.

Pure functions (no LLM calls) that transform session summaries into semantic
clusters. Used by the embedding-based pattern extraction pipeline as a
replacement for the LLM-only chunking approach.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any, Optional

import numpy as np
from numpy.typing import NDArray
from sklearn.cluster import HDBSCAN, KMeans
from sklearn.metrics.pairwise import cosine_similarity
from umap import UMAP

from google.genai import Client as GenAIClient

from .constants import (
    CLUSTER_REPRESENTATIVE_COUNT,
    EMBEDDING_BATCH_SIZE,
    EMBEDDING_MODEL,
    HDBSCAN_MIN_CLUSTER_SIZE,
    HDBSCAN_MIN_CLUSTER_SIZE_FALLBACK,
    HDBSCAN_OUTLIER_THRESHOLD,
    MAX_CLUSTER_SIZE_PCT,
    MAX_CLUSTERS,
    MIN_CLUSTERS,
    MIN_FRICTION_KEY_ACTION_FLAGS,
    UMAP_TARGET_DIMS,
)
from .summary_models import SingleSessionSummary

logger = logging.getLogger(__name__)


@dataclass
class ClusterResult:
    """Output of the clustering step.

    Keys are composite segment keys (``"{session_id}__seg{index}"``),
    not plain session IDs.  Use :func:`parse_segment_key` to extract
    the original session ID and segment index from any key.
    """

    clusters: dict[int, list[str]]  # cluster_id → [composite_keys]
    outliers: list[str]  # composite_keys not assigned to any cluster
    centroids: dict[int, NDArray]  # cluster_id → mean embedding (original dims)
    embeddings: dict[str, NDArray]  # composite_key → embedding vector


# ---------------------------------------------------------------------------
# Composite segment key helpers
# ---------------------------------------------------------------------------

_SEG_KEY_SEP = "__seg"


def make_segment_key(session_id: str, segment_index: int) -> str:
    return f"{session_id}{_SEG_KEY_SEP}{segment_index}"


def parse_segment_key(key: str) -> tuple[str, int]:
    sid, seg_part = key.rsplit(_SEG_KEY_SEP, 1)
    return sid, int(seg_part)


# ---------------------------------------------------------------------------
# Friction filter
# ---------------------------------------------------------------------------


def _has_friction(summary: SingleSessionSummary) -> bool:
    """Return True if the session has meaningful friction signal.

    Criteria (at least one must hold):
      1. Any segment_outcome with success=False
      2. >= MIN_FRICTION_KEY_ACTION_FLAGS key_actions flagged
         with confusion or abandonment (across all segments)
      3. Any key_action with a blocking exception
    """
    for so in summary.segment_outcomes:
        if not so.success:
            return True

    flag_count = 0
    for seg in summary.segments:
        for action in seg.key_actions:
            if action.exception and action.exception.value == "blocking":
                return True
            if action.confusion or action.abandonment:
                flag_count += 1
                if flag_count >= MIN_FRICTION_KEY_ACTION_FLAGS:
                    return True

    return False


def filter_friction_sessions(
    session_summaries: dict[str, SingleSessionSummary],
) -> tuple[dict[str, SingleSessionSummary], list[str]]:
    """Partition sessions into friction vs success.

    Returns (friction_sessions, excluded_success_ids).
    """
    friction: dict[str, SingleSessionSummary] = {}
    success_ids: list[str] = []
    for sid, summary in session_summaries.items():
        if _has_friction(summary):
            friction[sid] = summary
        else:
            success_ids.append(sid)
    logger.info(
        "Friction filter: %d/%d sessions passed (%d excluded as success)",
        len(friction), len(session_summaries), len(success_ids),
    )
    return friction, success_ids


# ---------------------------------------------------------------------------
# Build embedding input text
# ---------------------------------------------------------------------------


def build_embedding_texts(
    session_summaries: dict[str, SingleSessionSummary],
    event_contexts: Optional[dict[str, dict[str, dict]]] = None,
) -> dict[str, str]:
    """Build one embedding text per friction *segment*.

    Returns ``dict[composite_key, str]`` where the key is
    ``make_segment_key(session_id, segment_index)``.  Each qualifying
    segment produces its own entry so it can cluster independently.

    A segment qualifies as friction if:
      * Any of its key_actions has ``confusion=True`` or
        ``abandonment=True`` or a non-null ``exception``, OR
      * Its corresponding segment_outcome has ``success=False``.
    """
    outcome_by_idx: dict[int, Any] = {}
    result: dict[str, str] = {}

    for sid, summary in session_summaries.items():
        outcome_by_idx = {
            so.segment_index: so for so in summary.segment_outcomes
        }
        failed_seg_indices = {
            so.segment_index for so in summary.segment_outcomes if not so.success
        }

        for seg in summary.segments:
            flagged_actions = [
                a for a in seg.key_actions
                if a.confusion or a.abandonment or a.exception
            ]
            seg_failed = seg.index in failed_seg_indices
            if not flagged_actions and not seg_failed:
                continue

            parts: list[str] = [f"Segment: {seg.name}"]
            for action in flagged_actions:
                parts.append(f"Signal: {action.description}")
            outcome = outcome_by_idx.get(seg.index)
            if outcome and not outcome.success:
                parts.append(f"Outcome: {outcome.summary}")

            key = make_segment_key(sid, seg.index)
            result[key] = " | ".join(parts)

    if not result:
        logger.warning("build_embedding_texts: no friction segments found across %d sessions", len(session_summaries))

    return result


# ---------------------------------------------------------------------------
# Embedding generation
# ---------------------------------------------------------------------------


async def generate_embeddings(
    client: GenAIClient,
    texts: dict[str, str],
) -> dict[str, NDArray]:
    """Generate embeddings for session texts using Google GenAI.

    Batches requests to respect API limits. Returns a dict mapping
    session_id to a numpy array.
    """
    from app.services.llm_client import start_span
    from google.genai import types

    session_ids = list(texts.keys())
    all_texts = [texts[sid] for sid in session_ids]
    embeddings: dict[str, NDArray] = {}

    with start_span(name="generate_embeddings"):
        for batch_start in range(0, len(all_texts), EMBEDDING_BATCH_SIZE):
            batch_end = min(batch_start + EMBEDDING_BATCH_SIZE, len(all_texts))
            batch_texts = all_texts[batch_start:batch_end]
            batch_ids = session_ids[batch_start:batch_end]

            response = await asyncio.to_thread(
                client.models.embed_content,
                model=EMBEDDING_MODEL,
                contents=batch_texts,
                config=types.EmbedContentConfig(
                    task_type="SEMANTIC_SIMILARITY",
                ),
            )

            for sid, emb in zip(batch_ids, response.embeddings):
                embeddings[sid] = np.array(emb.values, dtype=np.float32)

            logger.info(
                "Embeddings: batch %d-%d/%d complete",
                batch_start + 1,
                batch_end,
                len(all_texts),
            )

    return embeddings


# ---------------------------------------------------------------------------
# Clustering
# ---------------------------------------------------------------------------


def cluster_sessions(embeddings: dict[str, NDArray]) -> ClusterResult:
    """Cluster session embeddings using UMAP + HDBSCAN.

    Falls back to KMeans if HDBSCAN produces too few clusters.
    Retries with smaller min_cluster_size if too many outliers.
    """
    session_ids = list(embeddings.keys())
    n = len(session_ids)

    if n < MIN_CLUSTERS:
        # Too few sessions to cluster meaningfully
        return ClusterResult(
            clusters={0: session_ids},
            outliers=[],
            centroids={0: np.mean([embeddings[sid] for sid in session_ids], axis=0)},
            embeddings=embeddings,
        )

    # Stack into matrix
    matrix = np.stack([embeddings[sid] for sid in session_ids])

    # Dimensionality reduction with UMAP
    target_dims = min(UMAP_TARGET_DIMS, n - 1)
    n_neighbors = min(15, n - 1)
    reduced = UMAP(
        n_components=target_dims,
        n_neighbors=n_neighbors,
        min_dist=0.1,
        metric="cosine",
        random_state=42,
    ).fit_transform(matrix)

    # HDBSCAN clustering
    labels = _run_hdbscan(reduced, HDBSCAN_MIN_CLUSTER_SIZE)
    clusters, outlier_ids = _labels_to_clusters(labels, session_ids)

    # Retry with smaller min_cluster_size if too many outliers
    outlier_ratio = len(outlier_ids) / n if n > 0 else 0
    if outlier_ratio > HDBSCAN_OUTLIER_THRESHOLD and HDBSCAN_MIN_CLUSTER_SIZE_FALLBACK < HDBSCAN_MIN_CLUSTER_SIZE:
        logger.info(
            "Clustering: %.0f%% outliers, retrying with min_cluster_size=%d",
            outlier_ratio * 100,
            HDBSCAN_MIN_CLUSTER_SIZE_FALLBACK,
        )
        labels = _run_hdbscan(reduced, HDBSCAN_MIN_CLUSTER_SIZE_FALLBACK)
        clusters, outlier_ids = _labels_to_clusters(labels, session_ids)

    # Fallback to KMeans if too few clusters
    n_clusters = len(clusters)
    if n_clusters < MIN_CLUSTERS:
        logger.info(
            "Clustering: HDBSCAN produced %d clusters, falling back to KMeans",
            n_clusters,
        )
        k = min(max(MIN_CLUSTERS, n // 20), 15, n)
        kmeans = KMeans(n_clusters=k, random_state=42, n_init=10)
        km_labels = kmeans.fit_predict(reduced)
        clusters = {}
        for i, sid in enumerate(session_ids):
            label = int(km_labels[i])
            clusters.setdefault(label, []).append(sid)
        outlier_ids = []

    # Merge smallest clusters if too many
    if len(clusters) > MAX_CLUSTERS:
        clusters, outlier_ids = _merge_small_clusters(
            clusters, embeddings, MAX_CLUSTERS, outlier_ids,
        )

    # Compute centroids in original embedding space
    centroids = _compute_centroids(clusters, embeddings)

    logger.info(
        "Clustering complete: %d clusters, %d outliers (of %d sessions)",
        len(clusters),
        len(outlier_ids),
        n,
    )

    return ClusterResult(
        clusters=clusters,
        outliers=outlier_ids,
        centroids=centroids,
        embeddings=embeddings,
    )


def _run_hdbscan(reduced: NDArray, min_cluster_size: int, metric: str = "euclidean") -> NDArray:
    """Run HDBSCAN and return label array."""
    clusterer = HDBSCAN(
        min_cluster_size=min_cluster_size,
        metric=metric,
    )
    return clusterer.fit_predict(reduced)


def _labels_to_clusters(
    labels: NDArray,
    session_ids: list[str],
) -> tuple[dict[int, list[str]], list[str]]:
    """Convert HDBSCAN label array to cluster dict + outlier list."""
    clusters: dict[int, list[str]] = {}
    outliers: list[str] = []
    for i, sid in enumerate(session_ids):
        label = int(labels[i])
        if label == -1:
            outliers.append(sid)
        else:
            clusters.setdefault(label, []).append(sid)
    return clusters, outliers


def _compute_centroids(
    clusters: dict[int, list[str]],
    embeddings: dict[str, NDArray],
) -> dict[int, NDArray]:
    """Compute mean embedding (original space) for each cluster."""
    centroids: dict[int, NDArray] = {}
    for cid, sids in clusters.items():
        vecs = [embeddings[sid] for sid in sids if sid in embeddings]
        if vecs:
            centroids[cid] = np.mean(vecs, axis=0)
    return centroids


def _merge_small_clusters(
    clusters: dict[int, list[str]],
    embeddings: dict[str, NDArray],
    max_clusters: int,
    outliers: list[str],
) -> tuple[dict[int, list[str]], list[str]]:
    """Merge smallest clusters into nearest neighbors until within limit."""
    while len(clusters) > max_clusters:
        # Find smallest cluster
        smallest_cid = min(clusters, key=lambda c: len(clusters[c]))
        smallest_sids = clusters.pop(smallest_cid)

        if not clusters:
            # Only one cluster left, put them back
            clusters[smallest_cid] = smallest_sids
            break

        # Find nearest remaining cluster by centroid distance
        centroids = _compute_centroids(clusters, embeddings)
        smallest_centroid = np.mean(
            [embeddings[sid] for sid in smallest_sids if sid in embeddings],
            axis=0,
        ).reshape(1, -1)

        best_cid = None
        best_sim = -1.0
        for cid, centroid in centroids.items():
            sim = cosine_similarity(smallest_centroid, centroid.reshape(1, -1))[0][0]
            if sim > best_sim:
                best_sim = sim
                best_cid = cid

        if best_cid is not None:
            clusters[best_cid].extend(smallest_sids)
        else:
            outliers.extend(smallest_sids)

    return clusters, outliers


# ---------------------------------------------------------------------------
# Split oversized clusters (Issue 2)
# ---------------------------------------------------------------------------


def split_large_clusters(
    cluster_result: ClusterResult,
    max_pct: float = MAX_CLUSTER_SIZE_PCT,
    _max_depth: int = 3,
) -> ClusterResult:
    """Re-cluster any cluster that exceeds max_pct of total sessions.

    Uses tighter HDBSCAN params on the subset; falls back to KMeans if
    HDBSCAN still produces a single cluster. Recurses up to _max_depth
    times to handle sub-clusters that are still oversized.
    """
    total = sum(len(s) for s in cluster_result.clusters.values()) + len(cluster_result.outliers)
    max_size = int(total * max_pct)
    if max_size < 2:
        return cluster_result

    # Check if any cluster needs splitting
    oversized = {cid: sids for cid, sids in cluster_result.clusters.items() if len(sids) > max_size}
    if not oversized:
        return cluster_result

    new_clusters: dict[int, list[str]] = {}
    new_outliers = list(cluster_result.outliers)
    next_cid = max(cluster_result.clusters.keys(), default=-1) + 1

    for cid, sids in cluster_result.clusters.items():
        if len(sids) <= max_size:
            new_clusters[cid] = sids
            continue

        logger.info(
            "Splitting oversized cluster %d (%d sessions, %.0f%% > %.0f%% threshold)",
            cid, len(sids), len(sids) / total * 100, max_pct * 100,
        )

        sub_embeddings = {s: cluster_result.embeddings[s] for s in sids if s in cluster_result.embeddings}
        sub_ids = list(sub_embeddings.keys())
        n = len(sub_ids)

        if n < 4:
            new_clusters[cid] = sids
            continue

        matrix = np.stack([sub_embeddings[s] for s in sub_ids])

        # For small clusters (< 12), skip UMAP — use cosine distance directly
        if n < 12:
            from sklearn.metrics.pairwise import cosine_distances
            dist_matrix = cosine_distances(matrix)
            sub_min_size = max(2, n // 5)
            labels = _run_hdbscan(dist_matrix, sub_min_size, metric="precomputed")
            sub_clusters, sub_outliers = _labels_to_clusters(labels, sub_ids)

            if len(sub_clusters) < 2:
                # Too small to meaningfully split — keep as-is
                new_clusters[cid] = sids
                continue

            for sub_sids in sub_clusters.values():
                new_clusters[next_cid] = sub_sids
                next_cid += 1
            new_outliers.extend(sub_outliers)
            logger.info(
                "Split cluster %d into %d sub-clusters + %d outliers (no UMAP, n=%d)",
                cid, len(sub_clusters), len(sub_outliers), n,
            )
            continue

        target_dims = min(UMAP_TARGET_DIMS, max(2, n - 2))
        n_neighbors = min(15, n - 1)
        try:
            reduced = UMAP(
                n_components=target_dims,
                n_neighbors=n_neighbors,
                min_dist=0.05,
                metric="cosine",
                random_state=42,
            ).fit_transform(matrix)
        except Exception as e:
            logger.warning(
                "UMAP failed for cluster %d (n=%d): %s, falling back to KMeans",
                cid, n, e,
            )
            k = max(2, n // max_size + 1)
            km = KMeans(n_clusters=k, random_state=42, n_init=10)
            km_labels = km.fit_predict(matrix)
            sub_clusters: dict[int, list[str]] = {}
            for i, sid in enumerate(sub_ids):
                sub_clusters.setdefault(int(km_labels[i]), []).append(sid)
            for sub_sids in sub_clusters.values():
                new_clusters[next_cid] = sub_sids
                next_cid += 1
            logger.info(
                "Split cluster %d into %d sub-clusters via KMeans fallback",
                cid, len(sub_clusters),
            )
            continue

        sub_min_size = max(2, n // 10)
        labels = _run_hdbscan(reduced, sub_min_size)
        sub_clusters, sub_outliers = _labels_to_clusters(labels, sub_ids)

        if len(sub_clusters) < 2:
            k = max(2, n // max_size + 1)
            km = KMeans(n_clusters=k, random_state=42, n_init=10)
            km_labels = km.fit_predict(reduced)
            sub_clusters = {}
            for i, sid in enumerate(sub_ids):
                sub_clusters.setdefault(int(km_labels[i]), []).append(sid)
            sub_outliers = []

        for sub_sids in sub_clusters.values():
            new_clusters[next_cid] = sub_sids
            next_cid += 1
        new_outliers.extend(sub_outliers)

        logger.info(
            "Split cluster %d into %d sub-clusters + %d outliers",
            cid, len(sub_clusters), len(sub_outliers),
        )

    new_centroids = _compute_centroids(new_clusters, cluster_result.embeddings)
    result = ClusterResult(
        clusters=new_clusters,
        outliers=new_outliers,
        centroids=new_centroids,
        embeddings=cluster_result.embeddings,
    )

    # Recurse if any sub-clusters are still oversized
    if _max_depth > 0 and any(len(s) > max_size for s in result.clusters.values()):
        return split_large_clusters(result, max_pct, _max_depth - 1)
    return result


# ---------------------------------------------------------------------------
# Representative selection & cosine assignment
# ---------------------------------------------------------------------------


def select_representatives(
    session_ids: list[str],
    embeddings: dict[str, NDArray],
    centroid: NDArray,
    count: int = CLUSTER_REPRESENTATIVE_COUNT,
) -> list[str]:
    """Select the sessions closest to the cluster centroid."""
    if len(session_ids) <= count:
        return session_ids

    centroid_2d = centroid.reshape(1, -1)
    sims: list[tuple[str, float]] = []
    for sid in session_ids:
        if sid in embeddings:
            sim = cosine_similarity(
                embeddings[sid].reshape(1, -1), centroid_2d,
            )[0][0]
            sims.append((sid, float(sim)))

    sims.sort(key=lambda x: x[1], reverse=True)
    return [sid for sid, _ in sims[:count]]


def cosine_similarity_to_centroids(
    embedding: NDArray,
    centroids: dict[int, NDArray],
) -> list[tuple[int, float]]:
    """Compute cosine similarity of an embedding to all centroids.

    Returns sorted list of (cluster_id, similarity) highest first.
    """
    emb_2d = embedding.reshape(1, -1)
    results: list[tuple[int, float]] = []
    for cid, centroid in centroids.items():
        sim = cosine_similarity(emb_2d, centroid.reshape(1, -1))[0][0]
        results.append((cid, float(sim)))
    results.sort(key=lambda x: x[1], reverse=True)
    return results
