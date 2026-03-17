from __future__ import annotations

import hashlib
import logging
import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Literal

from src.posthog_pipeline.detection.models import Finding
from src.posthog_pipeline.rendering.frame_capture import CapturedFrame
from src.posthog_pipeline.verification.prompt_templates import (
    SYSTEM_PROMPT,
    render_batch_prompt,
    render_feedback_context,
    render_product_context,
    render_prompt,
)
from src.posthog_pipeline.filtering.feedback_filter import (
    FeedbackRuleDTO,
    get_relevant_feedback_context,
)

logger = logging.getLogger(__name__)

_VERDICT_PATTERN = re.compile(
    r"^(CONFIRMED|FALSE_POSITIVE|UNCLEAR)", re.IGNORECASE | re.MULTILINE
)
_BATCH_VERDICT_PATTERN = re.compile(
    r"H(\d+)\s*[:\.\-]\s*(CONFIRMED|FALSE_POSITIVE|UNCLEAR)",
    re.IGNORECASE,
)

_MAX_GROUP_SIZE = 3


@dataclass
class VerificationResult:
    signal_index: int
    verdict: Literal["confirmed", "false_positive", "unclear"]
    explanation: str


async def verify_findings(
    findings: list[Finding],
    frames: list[CapturedFrame],
    llm_client: Any,
    *,
    product_context: str | None = None,
    feedback_rules: list[FeedbackRuleDTO] | None = None,
) -> list[VerificationResult]:
    frames_by_signal: dict[int, list[CapturedFrame]] = defaultdict(list)
    for frame in frames:
        frames_by_signal[frame.signal_index].append(frame)

    valid_signals = {
        idx for idx in frames_by_signal if idx < len(findings)
    }
    groups = _group_signals(valid_signals, frames_by_signal)

    # Build enriched system prompt with product context
    system_prompt = SYSTEM_PROMPT
    if product_context:
        system_prompt = system_prompt + "\n\n" + product_context

    logger.info(
        "Vision verification: %d signals grouped into %d batches",
        len(valid_signals), len(groups),
    )

    results: list[VerificationResult] = []

    for group in groups:
        if len(group) == 1:
            result = await _verify_single(
                group[0], findings, frames_by_signal, llm_client,
                system_prompt=system_prompt,
                feedback_rules=feedback_rules,
            )
            results.extend(result)
        else:
            result = await _verify_batch(
                group, findings, frames_by_signal, llm_client,
                system_prompt=system_prompt,
                feedback_rules=feedback_rules,
            )
            results.extend(result)

    return results


def _group_signals(
    valid_signals: set[int],
    frames_by_signal: dict[int, list[CapturedFrame]],
) -> list[list[int]]:
    """Group signals with overlapping time windows (>=50% overlap).

    Each group is capped at ``_MAX_GROUP_SIZE`` signals.
    """
    if not valid_signals:
        return []

    ranges: list[tuple[int, int, int]] = []
    for idx in valid_signals:
        signal_frames = frames_by_signal[idx]
        timestamps = [f.timestamp for f in signal_frames]
        ranges.append((min(timestamps), max(timestamps), idx))

    ranges.sort(key=lambda r: r[0])

    groups: list[list[int]] = []
    cur_group: list[int] = [ranges[0][2]]
    cur_min, cur_max = ranges[0][0], ranges[0][1]

    for min_ts, max_ts, idx in ranges[1:]:
        overlap_start = max(cur_min, min_ts)
        overlap_end = min(cur_max, max_ts)
        overlap = max(0, overlap_end - overlap_start)

        span_a = cur_max - cur_min if cur_max > cur_min else 1
        span_b = max_ts - min_ts if max_ts > min_ts else 1
        overlap_ratio = overlap / min(span_a, span_b) if min(span_a, span_b) > 0 else 0

        if overlap_ratio >= 0.5 and len(cur_group) < _MAX_GROUP_SIZE:
            cur_group.append(idx)
            cur_min = min(cur_min, min_ts)
            cur_max = max(cur_max, max_ts)
        else:
            groups.append(cur_group)
            cur_group = [idx]
            cur_min, cur_max = min_ts, max_ts

    groups.append(cur_group)
    return groups


async def _verify_single(
    signal_idx: int,
    findings: list[Finding],
    frames_by_signal: dict[int, list[CapturedFrame]],
    llm_client: Any,
    *,
    system_prompt: str = SYSTEM_PROMPT,
    feedback_rules: list[FeedbackRuleDTO] | None = None,
) -> list[VerificationResult]:
    """Verify a single signal (original path, unchanged behaviour)."""
    finding = findings[signal_idx]
    signal_frames = sorted(frames_by_signal[signal_idx], key=lambda f: f.timestamp)
    images = _dedup_images(signal_frames)

    frame_timeline = _build_frame_timeline(signal_frames)
    details = _build_prompt_details(finding)
    prompt = render_prompt(finding.signal, details, frame_timeline=frame_timeline)

    if feedback_rules:
        relevant = get_relevant_feedback_context(finding, feedback_rules)
        if relevant:
            context = render_feedback_context([
                {"signal": r.signal, "source_feedback": r.source_feedback,
                 "feedback_note": r.feedback_note, "url_pattern": r.url_pattern}
                for r in relevant
            ])
            if context:
                prompt = context + "\n\n" + prompt

    try:
        response = await llm_client.generate_with_images(
            prompt=prompt, images=images, system=system_prompt,
        )
        verdict, explanation = _parse_response(response)
    except Exception:
        logger.exception("Vision verification failed for signal %d", signal_idx)
        verdict = "unclear"
        explanation = "Vision verification call failed"

    return [VerificationResult(
        signal_index=signal_idx, verdict=verdict, explanation=explanation,
    )]


async def _verify_batch(
    group: list[int],
    findings: list[Finding],
    frames_by_signal: dict[int, list[CapturedFrame]],
    llm_client: Any,
    *,
    system_prompt: str = SYSTEM_PROMPT,
    feedback_rules: list[FeedbackRuleDTO] | None = None,
) -> list[VerificationResult]:
    """Verify multiple signals in a single LLM call with shared images."""
    all_frames: list[CapturedFrame] = []
    for idx in group:
        all_frames.extend(frames_by_signal[idx])
    all_frames.sort(key=lambda f: f.timestamp)

    images = _dedup_images(all_frames)
    frame_timeline = _build_frame_timeline(all_frames)

    hypotheses: list[tuple[str, dict]] = []
    for idx in group:
        finding = findings[idx]
        details = _build_prompt_details(finding)
        hypotheses.append((finding.signal, details))

    prompt = render_batch_prompt(hypotheses, frame_timeline=frame_timeline)

    if feedback_rules:
        all_relevant: list[dict] = []
        seen_rule_ids: set[str] = set()
        for idx in group:
            relevant = get_relevant_feedback_context(findings[idx], feedback_rules)
            for r in relevant:
                if r.id not in seen_rule_ids:
                    seen_rule_ids.add(r.id)
                    all_relevant.append({
                        "signal": r.signal, "source_feedback": r.source_feedback,
                        "feedback_note": r.feedback_note, "url_pattern": r.url_pattern,
                    })
        context = render_feedback_context(all_relevant)
        if context:
            prompt = context + "\n\n" + prompt

    logger.info(
        "Batch verification: signals %s (%d unique images, %d hypotheses)",
        group, len(images), len(hypotheses),
    )

    try:
        response = await llm_client.generate_with_images(
            prompt=prompt, images=images, system=system_prompt,
        )
        verdicts = _parse_batch_response(response, len(group))
    except Exception:
        logger.exception("Batch vision verification failed for signals %s", group)
        verdicts = None

    if verdicts and len(verdicts) == len(group):
        results = []
        for i, idx in enumerate(group):
            verdict, explanation = verdicts[i]
            results.append(VerificationResult(
                signal_index=idx, verdict=verdict, explanation=explanation,
            ))
        return results

    logger.warning(
        "Batch parse failed for signals %s, falling back to individual calls",
        group,
    )
    results = []
    for idx in group:
        result = await _verify_single(
            idx, findings, frames_by_signal, llm_client,
            system_prompt=system_prompt, feedback_rules=feedback_rules,
        )
        results.extend(result)
    return results


def _dedup_images(frames: list[CapturedFrame]) -> list[bytes]:
    """Return unique images preserving order, skipping byte-identical duplicates."""
    seen: set[str] = set()
    unique: list[bytes] = []
    for frame in frames:
        h = hashlib.md5(frame.screenshot_bytes).hexdigest()
        if h not in seen:
            seen.add(h)
            unique.append(frame.screenshot_bytes)
    return unique


def _build_frame_timeline(signal_frames: list[CapturedFrame]) -> str:
    """Build a human-readable timeline mapping each image to its label."""
    seen_hashes: set[str] = set()
    img_num = 0
    lines = ["SCREENSHOTS (in chronological order):"]
    for frame in signal_frames:
        h = hashlib.md5(frame.screenshot_bytes).hexdigest()
        if h not in seen_hashes:
            seen_hashes.add(h)
            img_num += 1
        lines.append(
            f"  Image {img_num}: {frame.offset_label} "
            f"(finding timestamp {frame.relative_sec:+.0f}s)"
        )
    return "\n".join(lines)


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
    if finding.signal == "slow_blocking_request" and ev.network_request:
        details["url"] = ev.network_request.get("domain", ev.url or "unknown")
        details["duration"] = ev.network_request.get("duration_ms", 0)
    if finding.signal in ("unformatted_price", "raw_epoch_timestamp"):
        details["text"] = ev.text_content or "unknown"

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


def _parse_batch_response(
    response: str,
    expected_count: int,
) -> list[tuple[Literal["confirmed", "false_positive", "unclear"], str]] | None:
    """Parse a multi-hypothesis response.  Returns None on failure."""
    verdict_map = {
        "CONFIRMED": "confirmed",
        "FALSE_POSITIVE": "false_positive",
        "UNCLEAR": "unclear",
    }

    matches = list(_BATCH_VERDICT_PATTERN.finditer(response))
    if len(matches) < expected_count:
        logger.warning(
            "Batch parse: expected %d verdicts, found %d in response: %s",
            expected_count, len(matches), response[:300],
        )
        return None

    results: list[tuple[Literal["confirmed", "false_positive", "unclear"], str]] = []
    for i in range(expected_count):
        m = matches[i]
        raw_verdict = m.group(2).upper()
        verdict = verdict_map.get(raw_verdict, "unclear")

        rest = response[m.end():].strip()
        next_h = _BATCH_VERDICT_PATTERN.search(rest)
        if next_h:
            explanation = rest[:next_h.start()].strip()
        else:
            explanation = rest.strip()

        explanation = explanation.lstrip("—-:. ").strip()
        if not explanation:
            explanation = "No explanation provided"
        if len(explanation) > 300:
            explanation = explanation[:297] + "..."

        results.append((verdict, explanation))

    return results
