from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime
from typing import Any
from urllib.parse import urlparse, urlunparse

from src.posthog_pipeline.detection.clustering import SignalCluster
from src.posthog_pipeline.filtering.feedback_filter import (
    FeedbackRuleDTO,
    get_relevant_feedback_context,
)
from src.posthog_pipeline.rendering.frame_capture import CapturedFrame
from src.posthog_pipeline.verification.unified_prompt import (
    SYSTEM_PROMPT,
    render_cluster_prompt,
    render_feedback_context,
    render_general_prompt,
)

logger = logging.getLogger(__name__)

_CLUSTER_CONTEXT_WINDOW_MS = 30_000


async def analyze_clusters(
    clusters: list[SignalCluster],
    cluster_frames: dict[int, list[CapturedFrame]],
    raw_events: list[dict] | None,
    session_duration: float,
    session_start_ms: int | None,
    llm_client: Any,
    *,
    product_context: str | None = None,
    feedback_rules: list[FeedbackRuleDTO] | None = None,
) -> list[dict]:
    """Analyze signal clusters with the LLM and return structured issues.

    Each cluster gets its own scoped timeline, console errors, network
    failures, and screenshots.  Returns a flat, deduplicated list of
    issue dicts across all clusters.
    """
    system = _build_system_prompt(product_context)

    all_issues: list[dict] = []

    for cluster_idx, cluster in enumerate(clusters):
        scoped_events = _scope_events_to_cluster(
            raw_events or [], cluster, session_start_ms,
        )
        events_timeline = _format_events_timeline(scoped_events, session_start_ms)
        console_errors = _extract_console_errors(scoped_events)
        network_failures = _extract_network_failures(scoped_events)

        frames = cluster_frames.get(cluster_idx, [])
        frame_timeline = _build_frame_timeline(frames)
        images = _dedup_images(frames)

        prompt = render_cluster_prompt(
            cluster=cluster,
            events_timeline=events_timeline,
            console_errors=console_errors,
            network_failures=network_failures,
            frame_timeline=frame_timeline,
            session_duration=session_duration,
        )

        if feedback_rules:
            fb_context = _build_feedback_context(cluster, feedback_rules)
            if fb_context:
                prompt = fb_context + "\n\n" + prompt

        try:
            if images:
                response = await llm_client.generate_with_images(
                    prompt=prompt, images=images, system=system,
                )
            else:
                response = await llm_client.generate(prompt)

            issues = _parse_issues(response)
            issues = _filter_issues_by_window(issues, cluster, session_start_ms)
            all_issues.extend(issues)
        except Exception:
            logger.exception(
                "Unified analysis failed for cluster %d [%s]",
                cluster_idx, ", ".join(cluster.signal_names),
            )

    all_issues = _dedup_issues(all_issues)
    return all_issues


async def analyze_general(
    frames: list[CapturedFrame],
    events_timeline: str,
    console_errors: str,
    network_failures: str,
    session_duration: float,
    pages: str,
    llm_client: Any,
    *,
    product_context: str | None = None,
) -> list[dict]:
    """Zero-signals fallback: general LLM scan with navigation screenshots."""
    system = _build_system_prompt(product_context)

    sorted_frames = sorted(frames, key=lambda f: f.timestamp)
    frame_timeline = _build_frame_timeline(sorted_frames)
    images = _dedup_images(sorted_frames)

    prompt = render_general_prompt(
        events_timeline=events_timeline,
        console_errors=console_errors,
        network_failures=network_failures,
        frame_timeline=frame_timeline,
        session_duration=session_duration,
        pages=pages,
    )

    try:
        if images:
            response = await llm_client.generate_with_images(
                prompt=prompt, images=images, system=system,
            )
        else:
            response = await llm_client.generate(prompt)

        return _parse_issues(response)
    except Exception:
        logger.exception("General analysis fallback failed")
        return []


# ---------------------------------------------------------------------------
# Event scoping helpers
# ---------------------------------------------------------------------------

def _parse_event_ts(value: str) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None


def _event_epoch_ms(event: dict) -> int | None:
    ts = _parse_event_ts(event.get("timestamp", ""))
    if ts is None:
        return None
    return int(ts.timestamp() * 1000)


def _scope_events_to_cluster(
    events: list[dict],
    cluster: SignalCluster,
    session_start_ms: int | None,
) -> list[dict]:
    """Filter events to [cluster.min_ts - 30s, cluster.max_ts + 30s]."""
    if not events:
        return []

    window_start = cluster.min_ts - _CLUSTER_CONTEXT_WINDOW_MS
    window_end = cluster.max_ts + _CLUSTER_CONTEXT_WINDOW_MS

    scoped: list[dict] = []
    for event in events:
        ems = _event_epoch_ms(event)
        if ems is None:
            continue
        if window_start <= ems <= window_end:
            scoped.append(event)

    return scoped


def _format_relative_ts(ts: datetime | None, base: datetime | None) -> str:
    if ts is None or base is None:
        return "?"
    delta = max(0, (ts - base).total_seconds())
    minutes, seconds = divmod(int(delta), 60)
    return f"{minutes}:{seconds:02d}"


def _format_events_timeline(
    events: list[dict],
    session_start_ms: int | None,
) -> str:
    capped = events[:80]
    if not capped:
        return "No events in this time window"

    if session_start_ms:
        base_ts = datetime.fromtimestamp(session_start_ms / 1000, tz=None)
    else:
        base_ts = _parse_event_ts(capped[0].get("timestamp", ""))

    lines = []
    for event in capped:
        ts = _parse_event_ts(event.get("timestamp", ""))
        rel = _format_relative_ts(ts, base_ts)
        event_type = event.get("event", event.get("type", "unknown"))
        properties = event.get("properties", {})

        if event_type == "$pageview":
            url = properties.get("$current_url", "unknown page")
            lines.append(f"[{rel}] PAGE VIEW: {url}")
        elif event_type == "$rageclick":
            element = properties.get("$el_text", properties.get("tag_name", "unknown"))
            lines.append(f"[{rel}] RAGE CLICK on: {element}")
        elif event_type == "$dead_click":
            element = properties.get("$el_text", properties.get("tag_name", "unknown"))
            lines.append(f"[{rel}] DEAD CLICK on: {element}")
        elif event_type == "$autocapture":
            action = properties.get("$event_type", "click")
            element = properties.get("$el_text", properties.get("tag_name", ""))
            if element:
                lines.append(f"[{rel}] {action.upper()}: {element}")
        elif event_type == "$exception":
            message = properties.get("$exception_message", "Unknown error")[:200]
            lines.append(f"[{rel}] EXCEPTION: {message}")
        elif event_type == "$web_vitals":
            continue
        else:
            lines.append(f"[{rel}] {event_type}")

    return "\n".join(lines) if lines else "No events in this time window"


def _strip_query(url: str) -> str:
    try:
        parsed = urlparse(url)
        return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))
    except Exception:
        return url


def _extract_console_errors(events: list[dict]) -> str:
    errors = []
    for event in events:
        if event.get("event") == "$exception":
            props = event.get("properties", {})
            msg = props.get("$exception_message", "")
            source = props.get("$exception_source", "")
            if msg:
                msg = msg[:200]
                errors.append(f"- {msg}" + (f" (source: {source})" if source else ""))

        if event.get("type") == "console" or event.get("event") == "$console_log":
            props = event.get("properties", {})
            level = props.get("level", "")
            if level in ("error", "warn"):
                payload = (
                    props.get("payload", [""])[0]
                    if isinstance(props.get("payload"), list)
                    else str(props.get("payload", ""))
                )
                errors.append(f"- [{level.upper()}] {payload[:200]}")

    return "\n".join(errors[:15]) if errors else "None"


def _extract_network_failures(events: list[dict]) -> str:
    failures = []
    for event in events:
        props = event.get("properties", {})
        if event.get("event") in ("$network_request", "$performance_event"):
            status_code = props.get("$status_code", props.get("status", 0))
            url = props.get("$url", props.get("name", ""))
            method = props.get("$method", "GET")
            if isinstance(status_code, int) and status_code >= 400:
                short_url = _strip_query(url) if url else url
                failures.append(f"- {method} {short_url} → {status_code}")

    return "\n".join(failures[:15]) if failures else "None"


# ---------------------------------------------------------------------------
# Issue validation and dedup
# ---------------------------------------------------------------------------

def _filter_issues_by_window(
    issues: list[dict],
    cluster: SignalCluster,
    session_start_ms: int | None,
) -> list[dict]:
    """Reject issues whose replay_timestamp_ms falls outside the cluster window."""
    if session_start_ms is None:
        return issues

    tolerance_ms = _CLUSTER_CONTEXT_WINDOW_MS
    window_start_offset = max(0, cluster.min_ts - session_start_ms - tolerance_ms)
    window_end_offset = cluster.max_ts - session_start_ms + tolerance_ms

    kept: list[dict] = []
    for issue in issues:
        ts = issue.get("replay_timestamp_ms")
        if ts is None:
            kept.append(issue)
            continue
        if window_start_offset <= ts <= window_end_offset:
            kept.append(issue)
        else:
            logger.info(
                "Rejected out-of-window issue '%s' (ts=%dms, window=%d-%d)",
                issue.get("title", "?"), ts, window_start_offset, window_end_offset,
            )

    return kept


def _dedup_issues(issues: list[dict]) -> list[dict]:
    """Deduplicate issues by (type, affected_element). Keep earliest."""
    if not issues:
        return []

    groups: dict[tuple[str, str], list[dict]] = {}
    for issue in issues:
        key = (
            issue.get("type", "unknown"),
            (issue.get("affected_element") or "").lower().strip(),
        )
        groups.setdefault(key, []).append(issue)

    deduped: list[dict] = []
    for group in groups.values():
        group.sort(key=lambda i: i.get("replay_timestamp_ms") or float("inf"))
        winner = group[0]
        if len(group) > 1:
            winner["occurrences"] = len(group)
        deduped.append(winner)

    deduped.sort(key=lambda i: i.get("replay_timestamp_ms") or 0)
    return deduped


# ---------------------------------------------------------------------------
# Frame / prompt helpers
# ---------------------------------------------------------------------------

def _build_system_prompt(product_context: str | None) -> str:
    if product_context:
        return SYSTEM_PROMPT + "\n\n" + product_context
    return SYSTEM_PROMPT


def _build_frame_timeline(frames: list[CapturedFrame]) -> str:
    if not frames:
        return ""

    seen_hashes: set[str] = set()
    img_num = 0
    lines = ["SCREENSHOTS (in chronological order):"]
    for frame in frames:
        h = hashlib.md5(frame.screenshot_bytes).hexdigest()
        if h not in seen_hashes:
            seen_hashes.add(h)
            img_num += 1
            lines.append(
                f"  Image {img_num}: {frame.offset_label} "
                f"({frame.relative_sec:+.0f}s from cluster start)"
            )
    return "\n".join(lines)


def _dedup_images(frames: list[CapturedFrame]) -> list[bytes]:
    seen: set[str] = set()
    unique: list[bytes] = []
    for frame in frames:
        h = hashlib.md5(frame.screenshot_bytes).hexdigest()
        if h not in seen:
            seen.add(h)
            unique.append(frame.screenshot_bytes)
    return unique


def _build_feedback_context(
    cluster: SignalCluster,
    feedback_rules: list[FeedbackRuleDTO],
) -> str:
    all_relevant: list[dict] = []
    seen_rule_ids: set[str] = set()

    for finding in cluster.findings:
        relevant = get_relevant_feedback_context(finding, feedback_rules)
        for r in relevant:
            if r.id not in seen_rule_ids:
                seen_rule_ids.add(r.id)
                all_relevant.append({
                    "signal": r.signal,
                    "source_feedback": r.source_feedback,
                    "feedback_note": r.feedback_note,
                    "url_pattern": r.url_pattern,
                })

    return render_feedback_context(all_relevant)


def _parse_issues(response: str) -> list[dict]:
    """Extract the issues array from an LLM JSON response."""
    try:
        parsed = json.loads(response)
        issues = parsed.get("issues", [])
        if not isinstance(issues, list):
            return []
        return issues
    except json.JSONDecodeError:
        logger.warning("Failed to parse LLM response as JSON: %s", response[:300])
        return []
