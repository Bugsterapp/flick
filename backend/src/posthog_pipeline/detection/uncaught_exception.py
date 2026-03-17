from __future__ import annotations

import re

from src.posthog_pipeline.detection.models import Finding, FindingEvidence, ScreenshotHint
from src.posthog_pipeline.extraction.models import ErrorEvent

_DETECTOR = "uncaught_exception"

_DEDUP_WINDOW_MS = 5_000

_FATAL_CONSOLE_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\bUncaught\b"),
    re.compile(r"\bChunkLoadError\b"),
    re.compile(r"TypeError:\s*Cannot read prop", re.IGNORECASE),
    re.compile(r"TypeError:\s*.*is not a function", re.IGNORECASE),
    re.compile(r"TypeError:\s*.*is (undefined|null)", re.IGNORECASE),
    re.compile(r"\bReferenceError\b"),
    re.compile(r"\bSyntaxError\b"),
    re.compile(r"Maximum call stack", re.IGNORECASE),
    re.compile(r"out of memory", re.IGNORECASE),
    re.compile(r"\bNetworkError\b"),
    re.compile(r"\bAbortError\b"),
    re.compile(r"Script error", re.IGNORECASE),
]


def detect_uncaught_exceptions(errors: list[ErrorEvent]) -> list[Finding]:
    findings: list[Finding] = []
    seen: list[tuple[str, int]] = []

    for err in errors:
        if err.error_type == "exception":
            if _is_duplicate(err, seen):
                continue
            seen.append((_normalize(err.message), err.timestamp))

            evidence_text = err.message
            if err.stack:
                evidence_text += f"\n\n{err.stack[:1000]}"

            findings.append(
                Finding(
                    detector=_DETECTOR,
                    severity="high",
                    category="logic",
                    signal="uncaught_exception",
                    description=f"Uncaught exception: {err.message[:200]}",
                    timestamp=err.timestamp,
                    evidence=FindingEvidence(
                        text_content=evidence_text[:1500],
                        screenshot_hint=ScreenshotHint(
                            from_ts=err.timestamp - 1_000,
                            to_ts=err.timestamp + 3_000,
                        ),
                    ),
                    confidence=0.90,
                )
            )

        elif err.error_type == "console_error":
            if not _matches_fatal_pattern(err.message):
                continue
            if _is_duplicate(err, seen):
                continue
            seen.append((_normalize(err.message), err.timestamp))

            findings.append(
                Finding(
                    detector=_DETECTOR,
                    severity="high",
                    category="logic",
                    signal="console_fatal_error",
                    description=f"Fatal console error: {err.message[:200]}",
                    timestamp=err.timestamp,
                    evidence=FindingEvidence(
                        text_content=err.message[:1500],
                        screenshot_hint=ScreenshotHint(
                            from_ts=err.timestamp - 1_000,
                            to_ts=err.timestamp + 3_000,
                        ),
                    ),
                    confidence=0.80,
                )
            )

    return findings


def _matches_fatal_pattern(message: str) -> bool:
    return any(p.search(message) for p in _FATAL_CONSOLE_PATTERNS)


def _normalize(message: str) -> str:
    return message.lower().strip()[:300]


def _is_duplicate(err: ErrorEvent, seen: list[tuple[str, int]]) -> bool:
    norm = _normalize(err.message)
    for prev_norm, prev_ts in seen:
        if prev_norm == norm and abs(err.timestamp - prev_ts) < _DEDUP_WINDOW_MS:
            return True
    return False
