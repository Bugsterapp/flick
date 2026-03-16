from __future__ import annotations

import logging
import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Literal

from src.posthog_pipeline.detection.models import Finding
from src.posthog_pipeline.rendering.frame_capture import CapturedFrame
from src.posthog_pipeline.verification.prompt_templates import SYSTEM_PROMPT, render_prompt

logger = logging.getLogger(__name__)

_VERDICT_PATTERN = re.compile(
    r"^(CONFIRMED|FALSE_POSITIVE|UNCLEAR)", re.IGNORECASE | re.MULTILINE
)


@dataclass
class VerificationResult:
    signal_index: int
    verdict: Literal["confirmed", "false_positive", "unclear"]
    explanation: str


async def verify_findings(
    findings: list[Finding],
    frames: list[CapturedFrame],
    llm_client: Any,
) -> list[VerificationResult]:
    frames_by_signal: dict[int, list[CapturedFrame]] = defaultdict(list)
    for frame in frames:
        frames_by_signal[frame.signal_index].append(frame)

    results: list[VerificationResult] = []

    for signal_idx, signal_frames in frames_by_signal.items():
        if signal_idx >= len(findings):
            continue

        finding = findings[signal_idx]
        signal_frames.sort(key=lambda f: f.timestamp)
        images = [f.screenshot_bytes for f in signal_frames]

        details = _build_prompt_details(finding)
        prompt = render_prompt(finding.signal, details)

        try:
            response = await llm_client.generate_with_images(
                prompt=prompt,
                images=images,
                system=SYSTEM_PROMPT,
            )
            verdict, explanation = _parse_response(response)
        except Exception:
            logger.exception("Vision verification failed for signal %d", signal_idx)
            verdict = "unclear"
            explanation = "Vision verification call failed"

        results.append(
            VerificationResult(
                signal_index=signal_idx,
                verdict=verdict,
                explanation=explanation,
            )
        )

    return results


def _build_prompt_details(finding: Finding) -> dict[str, Any]:
    details: dict[str, Any] = {}
    ev = finding.evidence

    details["element_desc"] = ev.text_content or "unknown element"
    details["tag"] = "element"
    details["url"] = ev.url or "unknown URL"
    details["node_id"] = ev.dom_node_id or 0

    if finding.signal == "rage_click":
        details["click_count"] = "multiple"
    if finding.signal == "silent_failure" and ev.network_request:
        details["status"] = ev.network_request.get("status", "unknown")
        details["url"] = ev.network_request.get("url", ev.url or "unknown")
    if finding.signal == "skeleton_persistence":
        hint = ev.screenshot_hint
        if hint:
            details["duration"] = (hint.to_ts - hint.from_ts) / 1000
        else:
            details["duration"] = 5.0
    if finding.signal == "dom_flicker":
        details["change_count"] = "3+"
    if finding.signal == "inactivity_gap":
        hint = ev.screenshot_hint
        if hint:
            details["gap_seconds"] = (hint.to_ts - hint.from_ts) / 1000
        else:
            details["gap_seconds"] = 10.0

    return details


def _parse_response(
    response: str,
) -> tuple[Literal["confirmed", "false_positive", "unclear"], str]:
    match = _VERDICT_PATTERN.search(response)
    if not match:
        return "unclear", response[:200].strip()

    raw_verdict = match.group(1).upper()
    verdict_map = {
        "CONFIRMED": "confirmed",
        "FALSE_POSITIVE": "false_positive",
        "UNCLEAR": "unclear",
    }
    verdict = verdict_map.get(raw_verdict, "unclear")

    explanation = response[match.end() :].strip()
    if not explanation:
        explanation = "No explanation provided"
    explanation = explanation.lstrip("—-:. ").strip()
    if len(explanation) > 300:
        explanation = explanation[:297] + "..."

    return verdict, explanation
