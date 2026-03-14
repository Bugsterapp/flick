from __future__ import annotations

import logging

from src.posthog_pipeline.detection.asset_loading import detect_asset_issues
from src.posthog_pipeline.detection.content_overflow import detect_content_overflow
from src.posthog_pipeline.detection.data_transformation import detect_data_transformation
from src.posthog_pipeline.detection.models import Finding
from src.posthog_pipeline.detection.payload_bloat import detect_payload_bloat
from src.posthog_pipeline.detection.redirect_routing import detect_redirect_issues
from src.posthog_pipeline.detection.scroll_position import detect_scroll_issues
from src.posthog_pipeline.detection.waterfall_delay import detect_waterfall_delays
from src.posthog_pipeline.extraction.models import SessionStreams

logger = logging.getLogger(__name__)


def run_all_detectors(streams: SessionStreams) -> list[Finding]:
    findings: list[Finding] = []

    _run_safe(findings, detect_content_overflow, streams.dom_snapshots)
    _run_safe(findings, detect_data_transformation, streams.dom_snapshots)
    _run_safe(findings, detect_scroll_issues, streams.interactions, streams.navigation)
    _run_safe(findings, detect_redirect_issues, streams.navigation)
    _run_safe(findings, detect_payload_bloat, streams.network, streams.navigation)
    _run_safe(findings, detect_waterfall_delays, streams.network)
    _run_safe(findings, detect_asset_issues, streams.network, streams.console)

    findings.sort(key=lambda f: f.timestamp)
    return findings


def _run_safe(findings: list[Finding], detector_fn, *args) -> None:
    try:
        findings.extend(detector_fn(*args))
    except Exception:
        logger.exception("Detector %s failed", detector_fn.__name__)
