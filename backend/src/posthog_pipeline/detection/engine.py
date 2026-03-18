from __future__ import annotations

import logging
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

import sentry_sdk

from src.posthog_pipeline.detection.asset_loading import detect_asset_issues
from src.posthog_pipeline.detection.content_overflow import detect_content_overflow
from src.posthog_pipeline.detection.data_transformation import detect_data_transformation
from src.posthog_pipeline.detection.dom_flicker import detect_dom_flicker
from src.posthog_pipeline.detection.error_dom_mutation import detect_error_dom_mutations
from src.posthog_pipeline.detection.error_page_text import detect_error_page_text
from src.posthog_pipeline.detection.form_state_corruption import detect_form_state_corruption
from src.posthog_pipeline.detection.inactivity_gap import detect_inactivity_gaps
from src.posthog_pipeline.detection.models import Finding
from src.posthog_pipeline.detection.payload_bloat import detect_payload_bloat
from src.posthog_pipeline.detection.posthog_event_signals import extract_posthog_event_signals
from src.posthog_pipeline.detection.redirect_routing import detect_redirect_issues
from src.posthog_pipeline.detection.silent_failure import detect_silent_failures
from src.posthog_pipeline.detection.skeleton_persistence import detect_skeleton_persistence
from src.posthog_pipeline.detection.uncaught_exception import detect_uncaught_exceptions
from src.posthog_pipeline.detection.waterfall_delay import detect_waterfall_delays
from src.posthog_pipeline.extraction.models import SessionStreams

logger = logging.getLogger(__name__)


@dataclass
class DetectorStats:
    detector_name: str
    findings_count: int = 0
    findings_deduped_count: int = 0
    signals: dict[str, int] = field(default_factory=dict)
    severity_counts: dict[str, int] = field(default_factory=dict)
    execution_time_ms: int = 0
    error: str | None = None


@dataclass
class DetectionResult:
    findings: list[Finding]
    detector_stats: list[DetectorStats]


def run_all_detectors(
    streams: SessionStreams,
    query_events: list[dict[str, Any]] | None = None,
) -> DetectionResult:
    from app.config import settings
    
    findings: list[Finding] = []
    all_stats: list[DetectorStats] = []

    detectors: list[tuple] = []
    if settings.ENABLE_DETECTOR_CONTENT_OVERFLOW:
        detectors.append((detect_content_overflow, [streams.dom_snapshots]))
    if settings.ENABLE_DETECTOR_DATA_TRANSFORMATION:
        detectors.append((detect_data_transformation, [streams.dom_snapshots]))
    if settings.ENABLE_DETECTOR_REDIRECT_ISSUES:
        detectors.append((detect_redirect_issues, [streams.navigation]))
    if settings.ENABLE_DETECTOR_PAYLOAD_BLOAT:
        detectors.append((detect_payload_bloat, [streams.network, streams.navigation]))
    if settings.ENABLE_DETECTOR_WATERFALL_DELAYS:
        detectors.append((detect_waterfall_delays, [streams.network]))
    if settings.ENABLE_DETECTOR_ASSET_ISSUES:
        detectors.append((detect_asset_issues, [streams.network, streams.console]))
    if settings.ENABLE_DETECTOR_ERROR_DOM_MUTATIONS:
        detectors.append((detect_error_dom_mutations, [streams.mutation_log, streams.node_registry]))
    if settings.ENABLE_DETECTOR_SKELETON_PERSISTENCE:
        detectors.append((detect_skeleton_persistence, [streams.mutation_log, streams.node_registry]))
    if settings.ENABLE_DETECTOR_DOM_FLICKER:
        detectors.append((detect_dom_flicker, [streams.mutation_log]))
    if settings.ENABLE_DETECTOR_SILENT_FAILURES:
        detectors.append((detect_silent_failures, [streams.network, streams.mutation_log, streams.node_registry]))
    if settings.ENABLE_DETECTOR_INACTIVITY_GAPS:
        detectors.append((detect_inactivity_gaps, [streams.interactions]))
    if settings.ENABLE_DETECTOR_FORM_STATE_CORRUPTION:
        detectors.append((detect_form_state_corruption, [streams.interactions, streams.navigation]))
    if settings.ENABLE_DETECTOR_ERROR_PAGE_TEXT:
        detectors.append((detect_error_page_text, [streams.dom_snapshots, streams.navigation]))
    if settings.ENABLE_DETECTOR_UNCAUGHT_EXCEPTIONS:
        detectors.append((detect_uncaught_exceptions, [streams.errors]))

    if query_events and settings.ENABLE_DETECTOR_POSTHOG_EVENT_SIGNALS:
        detectors.append(
            (extract_posthog_event_signals, [query_events]),
        )

    for detector_fn, args in detectors:
        stats = _run_safe(findings, detector_fn, *args)
        all_stats.append(stats)

    findings.sort(key=lambda f: f.timestamp)
    return DetectionResult(findings=findings, detector_stats=all_stats)


def _run_safe(findings: list[Finding], detector_fn, *args) -> DetectorStats:
    name = detector_fn.__name__
    t0 = time.monotonic()
    try:
        result = detector_fn(*args)
        elapsed_ms = int((time.monotonic() - t0) * 1000)
        findings.extend(result)

        signals: dict[str, int] = defaultdict(int)
        severity_counts: dict[str, int] = defaultdict(int)
        for f in result:
            signals[f.signal] += 1
            severity_counts[f.severity] += 1

        return DetectorStats(
            detector_name=name,
            findings_count=len(result),
            signals=dict(signals),
            severity_counts=dict(severity_counts),
            execution_time_ms=elapsed_ms,
        )
    except Exception as exc:
        sentry_sdk.capture_exception(exc)
        elapsed_ms = int((time.monotonic() - t0) * 1000)
        logger.exception("Detector %s failed", name)
        return DetectorStats(
            detector_name=name,
            execution_time_ms=elapsed_ms,
            error=str(exc),
        )
