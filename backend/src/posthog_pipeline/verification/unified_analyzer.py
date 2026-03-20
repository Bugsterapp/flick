from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse, urlunparse

import sentry_sdk

from app.config import settings
from src.posthog_pipeline.detection.clustering import SignalCluster
from src.posthog_pipeline.filtering.feedback_filter import (
    FeedbackRuleDTO,
    get_relevant_feedback_context,
)
from src.posthog_pipeline.rendering.frame_capture import CapturedFrame
from src.posthog_pipeline.verification.unified_prompt import (
    EVENT_ANALYSIS_SYSTEM_PROMPT,
    LLM_ONLY_SYSTEM_PROMPT,
    SYSTEM_PROMPT,
    render_cluster_prompt,
    render_event_analysis_prompt,
    render_feedback_context,
    render_general_prompt,
    render_llm_only_prompt,
)
from app.services.llm_client import traced, current_span

logger = logging.getLogger(__name__)

_CLUSTER_CONTEXT_WINDOW_MS = 30_000

_CONTEXT_ONLY_SIGNALS = frozenset({"inactivity_gap", "form_validation_error"})


@traced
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
    session_id: str | None = None,
) -> list[dict]:
    """Analyze signal clusters with the LLM and return structured issues.

    Each cluster gets its own scoped timeline, console errors, network
    failures, and screenshots.  All actionable clusters are analyzed
    concurrently via ``asyncio.gather`` so the total wall-clock time
    is bounded by the slowest cluster, not the sum.
    """
    system = SYSTEM_PROMPT
    debug_dir = _prepare_debug_dir(session_id)

    tasks: list[asyncio.Task] = []
    for cluster_idx, cluster in enumerate(clusters):
        signal_types = {f.signal for f in cluster.findings}
        if signal_types.issubset(_CONTEXT_ONLY_SIGNALS):
            logger.info(
                "Skipping context-only cluster %d [%s] — no actionable signals",
                cluster_idx, ", ".join(sorted(signal_types)),
            )
            continue

        tasks.append(
            _analyze_single_cluster(
                cluster_idx=cluster_idx,
                cluster=cluster,
                cluster_frames=cluster_frames,
                raw_events=raw_events,
                session_duration=session_duration,
                session_start_ms=session_start_ms,
                llm_client=llm_client,
                system=system,
                product_context=product_context,
                feedback_rules=feedback_rules,
                debug_dir=debug_dir,
            )
        )

    if not tasks:
        return []

    results = await asyncio.gather(*tasks)

    all_issues: list[dict] = []
    for issues in results:
        all_issues.extend(issues)

    all_issues = _dedup_issues(all_issues)
    all_issues = _consolidate_issues(all_issues)
    return all_issues


async def _analyze_single_cluster(
    *,
    cluster_idx: int,
    cluster: SignalCluster,
    cluster_frames: dict[int, list[CapturedFrame]],
    raw_events: list[dict] | None,
    session_duration: float,
    session_start_ms: int | None,
    llm_client: Any,
    system: str,
    product_context: str | None = None,
    feedback_rules: list[FeedbackRuleDTO] | None = None,
    debug_dir: Path | None = None,
) -> list[dict]:
    """Analyze a single cluster against the LLM. Safe to run concurrently."""
    scoped_events = _scope_events_to_cluster(
        raw_events or [], cluster, session_start_ms,
    )
    events_timeline = _format_events_timeline(scoped_events, session_start_ms)
    console_errors = _extract_console_errors(scoped_events)
    network_failures = _extract_network_failures(scoped_events)

    frames = cluster_frames.get(cluster_idx, [])
    frame_timeline = _build_frame_timeline(frames)
    images = _dedup_images(frames)

    current_span().log(
        metadata={
            "cluster_index": cluster_idx,
            "cluster_signal_count": len(cluster.findings),
            "cluster_signals": cluster.signal_names,
            "has_images": bool(images),
        },
        tags=["signal-guided"]
    )

    prompt = render_cluster_prompt(
        cluster=cluster,
        events_timeline=events_timeline,
        console_errors=console_errors,
        network_failures=network_failures,
        frame_timeline=frame_timeline,
        session_duration=session_duration,
        session_start_ms=session_start_ms,
        product_context=product_context,
    )

    if feedback_rules:
        fb_context = _build_feedback_context(cluster, feedback_rules)
        if fb_context:
            prompt = fb_context + "\n\n" + prompt

    if debug_dir:
        _save_debug_artifacts(debug_dir, cluster_idx, images, prompt, system)

    try:
        timeout = settings.LLM_TIMEOUT_SECONDS
        if images:
            response = await asyncio.wait_for(
                llm_client.generate_with_images(
                    prompt=prompt, images=images, system=system,
                ),
                timeout=timeout,
            )
        else:
            response = await asyncio.wait_for(
                llm_client.generate(prompt),
                timeout=timeout,
            )

        issues = _parse_issues(response)
        _stamp_deterministic_timestamp(issues, cluster, session_start_ms)
        return issues
    except asyncio.TimeoutError:
        logger.warning(
            "LLM call timed out after %.0fs for cluster %d [%s] — skipping",
            settings.LLM_TIMEOUT_SECONDS, cluster_idx,
            ", ".join(cluster.signal_names),
        )
        return []
    except Exception as e:
        sentry_sdk.capture_exception(e)
        logger.exception(
            "Unified analysis failed for cluster %d [%s]",
            cluster_idx, ", ".join(cluster.signal_names),
        )
        return []


@traced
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
    session_start_ms: int | None = None,
) -> list[dict]:
    """Zero-signals fallback: general LLM scan with navigation screenshots."""
    system = SYSTEM_PROMPT

    sorted_frames = sorted(frames, key=lambda f: f.timestamp)
    frame_timeline = _build_frame_timeline(sorted_frames)
    deduped_frames = _dedup_frames(sorted_frames)
    images = [f.screenshot_bytes for f in deduped_frames]

    current_span().log(
        metadata={
            "frame_count": len(frames),
            "has_images": bool(images),
        },
        tags=["fallback"]
    )

    prompt = render_general_prompt(
        events_timeline=events_timeline,
        console_errors=console_errors,
        network_failures=network_failures,
        frame_timeline=frame_timeline,
        session_duration=session_duration,
        pages=pages,
        product_context=product_context,
    )

    try:
        timeout = settings.LLM_TIMEOUT_SECONDS
        if images:
            response = await asyncio.wait_for(
                llm_client.generate_with_images(
                    prompt=prompt, images=images, system=system,
                ),
                timeout=timeout,
            )
        else:
            response = await asyncio.wait_for(
                llm_client.generate(prompt),
                timeout=timeout,
            )

        issues = _parse_issues(response)
        _stamp_fallback_timestamp(issues, deduped_frames, session_start_ms)
        return issues
    except asyncio.TimeoutError:
        logger.warning(
            "General analysis LLM call timed out after %.0fs — skipping",
            settings.LLM_TIMEOUT_SECONDS,
        )
        return []
    except Exception as e:
        sentry_sdk.capture_exception(e)
        logger.exception("General analysis fallback failed")
        return []


@traced
async def analyze_event_impact(
    frames: list[CapturedFrame],
    event_name: str,
    event_ts: int,
    event_properties: dict,
    raw_events: list[dict] | None,
    session_duration: float,
    session_start_ms: int | None,
    llm_client: Any,
    *,
    investigation_context: str | None = None,
    product_context: str | None = None,
    session_id: str | None = None,
) -> list[dict]:
    """Analyze the impact of a specific event by comparing before/after screenshots."""
    system = EVENT_ANALYSIS_SYSTEM_PROMPT

    _EVENT_CONTEXT_WINDOW_MS = 60_000

    scoped_events: list[dict] = []
    if raw_events:
        window_start = event_ts - _EVENT_CONTEXT_WINDOW_MS
        window_end = event_ts + _EVENT_CONTEXT_WINDOW_MS
        for ev in raw_events:
            ems = _event_epoch_ms(ev)
            if ems is not None and window_start <= ems <= window_end:
                scoped_events.append(ev)

    events_timeline = _format_events_timeline(scoped_events, session_start_ms)
    console_errors = _extract_console_errors(scoped_events)
    network_failures = _extract_network_failures(scoped_events)

    sorted_frames = sorted(frames, key=lambda f: f.timestamp)
    frame_timeline = _build_event_frame_timeline(sorted_frames, event_ts)
    images = [f.screenshot_bytes for f in sorted_frames]

    event_ts_label = (
        f"{(event_ts - session_start_ms) / 1000:.1f}s into session"
        if session_start_ms
        else f"epoch {event_ts}"
    )

    current_span().log(
        metadata={
            "event_name": event_name,
            "event_ts": event_ts,
            "frame_count": len(frames),
            "has_images": bool(images),
            "investigation_context": investigation_context,
        },
        tags=["event-centric"],
    )

    prompt = render_event_analysis_prompt(
        event_name=event_name,
        event_ts_label=event_ts_label,
        event_properties=event_properties,
        events_timeline=events_timeline,
        console_errors=console_errors,
        network_failures=network_failures,
        frame_timeline=frame_timeline,
        session_duration=session_duration,
        investigation_context=investigation_context,
        product_context=product_context,
    )

    debug_dir = _prepare_debug_dir(session_id)
    if debug_dir:
        _save_debug_artifacts(debug_dir, 0, images, prompt, system)

    try:
        timeout = settings.LLM_TIMEOUT_SECONDS
        if images:
            response = await asyncio.wait_for(
                llm_client.generate_with_images(
                    prompt=prompt, images=images, system=system,
                ),
                timeout=timeout,
            )
        else:
            response = await asyncio.wait_for(
                llm_client.generate(prompt),
                timeout=timeout,
            )

        issues = _parse_issues(response)
        if session_start_ms is not None:
            offset_ms = max(0, event_ts - session_start_ms)
            for issue in issues:
                issue["replay_timestamp_ms"] = offset_ms
        return issues
    except asyncio.TimeoutError:
        logger.warning(
            "Event analysis LLM call timed out after %.0fs for event '%s'",
            settings.LLM_TIMEOUT_SECONDS, event_name,
        )
        return []
    except Exception as e:
        sentry_sdk.capture_exception(e)
        logger.exception("Event-centric analysis failed for event '%s'", event_name)
        return []


@traced
async def analyze_llm_only(
    raw_events: list[dict] | None,
    session_duration: float,
    session_start_ms: int | None,
    pages: str,
    llm_client: Any,
    *,
    product_context: str | None = None,
) -> list[dict]:
    """Text-only LLM analysis: no detectors, no extraction, no screenshots.

    Formats the full session event timeline, console errors, and network
    failures and sends them to the LLM in a single call.
    """
    events = raw_events or []
    events_timeline = _format_events_timeline(events, session_start_ms)
    console_errors = _extract_console_errors(events)
    network_failures = _extract_network_failures(events)

    current_span().log(
        metadata={
            "event_count": len(events),
            "session_duration": session_duration,
        },
        tags=["llm-only"],
    )

    prompt = render_llm_only_prompt(
        events_timeline=events_timeline,
        console_errors=console_errors,
        network_failures=network_failures,
        session_duration=session_duration,
        pages=pages,
        product_context=product_context,
    )

    try:
        timeout = settings.LLM_TIMEOUT_SECONDS
        response = await asyncio.wait_for(
            llm_client.generate(prompt, system=LLM_ONLY_SYSTEM_PROMPT),
            timeout=timeout,
        )

        issues = _parse_issues(response)
        _stamp_llm_only_timestamp(issues)
        issues = _dedup_issues(issues)
        issues = _consolidate_issues(issues)
        return issues
    except asyncio.TimeoutError:
        logger.warning(
            "LLM-only analysis timed out after %.0fs — skipping",
            settings.LLM_TIMEOUT_SECONDS,
        )
        return []
    except Exception as e:
        sentry_sdk.capture_exception(e)
        logger.exception("LLM-only analysis failed")
        return []


def _stamp_llm_only_timestamp(issues: list[dict]) -> None:
    """Convert replay_timestamp_seconds from LLM output to replay_timestamp_ms."""
    for issue in issues:
        ts_seconds = issue.pop("replay_timestamp_seconds", None)
        if isinstance(ts_seconds, (int, float)) and ts_seconds >= 0:
            issue["replay_timestamp_ms"] = int(ts_seconds * 1000)
        else:
            issue["replay_timestamp_ms"] = 0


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
        base_ts = datetime.fromtimestamp(session_start_ms / 1000, tz=timezone.utc)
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

def _stamp_deterministic_timestamp(
    issues: list[dict],
    cluster: SignalCluster,
    session_start_ms: int | None,
) -> None:
    """Overwrite replay_timestamp_ms on every issue with the cluster's earliest signal.

    This ensures the timestamp is fully deterministic (derived from rrweb
    event timestamps) and never depends on LLM output.
    """
    if session_start_ms is None:
        return
    offset_ms = max(0, cluster.min_ts - session_start_ms)
    for issue in issues:
        issue["replay_timestamp_ms"] = offset_ms


def _stamp_fallback_timestamp(
    issues: list[dict],
    deduped_frames: list[CapturedFrame],
    session_start_ms: int | None,
) -> None:
    """Resolve screenshot_index from LLM output to a deterministic frame timestamp.

    Falls back to the first frame's timestamp when the index is missing or
    out of range.
    """
    if session_start_ms is None or not deduped_frames:
        return
    for issue in issues:
        idx = issue.pop("screenshot_index", None)
        if isinstance(idx, int) and 1 <= idx <= len(deduped_frames):
            frame = deduped_frames[idx - 1]
        else:
            frame = deduped_frames[0]
        issue["replay_timestamp_ms"] = max(0, frame.timestamp - session_start_ms)


def _dedup_issues(issues: list[dict]) -> list[dict]:
    """Deduplicate issues by (type, grouping_key). Keep earliest."""
    if not issues:
        return []

    groups: dict[tuple[str, str], list[dict]] = {}
    for issue in issues:
        dedup_field = (
            issue.get("grouping_key")
            or issue.get("affected_element")
            or ""
        )
        key = (
            issue.get("type", "unknown"),
            dedup_field.lower().strip(),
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


def _token_similarity(text_a: str, text_b: str) -> float:
    """Calculate Jaccard similarity between two strings based on lowercased word tokens."""
    if not text_a and not text_b:
        return 1.0
    if not text_a or not text_b:
        return 0.0

    stopwords = {"the", "a", "to", "on", "in", "for", "of", "and", "or", "is", "was"}

    tokens_a = set(re.findall(r'\w+', text_a.lower())) - stopwords
    tokens_b = set(re.findall(r'\w+', text_b.lower())) - stopwords

    if not tokens_a and not tokens_b:
        return 0.0

    intersection = tokens_a.intersection(tokens_b)
    union = tokens_a.union(tokens_b)

    return len(intersection) / len(union)


def _consolidate_issues(
    issues: list[dict],
    max_gap_ms: int = 120_000,
    similarity_threshold: float = 0.25,
) -> list[dict]:
    """Merge issues of the same type that occurred close in time with similar affected elements."""
    if not issues:
        return []

    groups: dict[str, list[dict]] = {}
    for issue in issues:
        issue_type = issue.get("type", "unknown")
        groups.setdefault(issue_type, []).append(issue)

    consolidated: list[dict] = []

    for issue_type, type_issues in groups.items():
        type_issues.sort(key=lambda i: i.get("replay_timestamp_ms") or 0)

        merged_group: list[dict] = []
        for current_issue in type_issues:
            current_ts = current_issue.get("replay_timestamp_ms") or 0
            current_element = current_issue.get("affected_element") or ""

            merged = False
            for prev_issue in merged_group:
                prev_ts = prev_issue.get("replay_timestamp_ms") or 0
                prev_element = prev_issue.get("affected_element") or ""

                time_gap = abs(current_ts - prev_ts)

                if time_gap <= max_gap_ms:
                    similarity = _token_similarity(current_element, prev_element)
                    if similarity >= similarity_threshold:
                        # Keep longest title
                        t1, t2 = prev_issue.get("title") or "", current_issue.get("title") or ""
                        if len(t2) > len(t1):
                            prev_issue["title"] = t2

                        # Keep longest description
                        d1, d2 = prev_issue.get("description") or "", current_issue.get("description") or ""
                        if len(d2) > len(d1):
                            prev_issue["description"] = d2

                        # Keep longest affected element
                        if len(current_element) > len(prev_element):
                            prev_issue["affected_element"] = current_element

                        # Keep highest severity
                        severities = {"low": 1, "medium": 2, "high": 3, "critical": 4}
                        s1 = prev_issue.get("severity", "medium")
                        s2 = current_issue.get("severity", "medium")
                        if severities.get(s2, 0) > severities.get(s1, 0):
                            prev_issue["severity"] = s2

                        # Combine user journeys (unique steps)
                        uj1 = prev_issue.get("user_journey", [])
                        uj2 = current_issue.get("user_journey", [])
                        combined_uj = list(dict.fromkeys(uj1 + uj2))
                        prev_issue["user_journey"] = combined_uj

                        # Sum occurrences
                        o1 = prev_issue.get("occurrences", 1)
                        o2 = current_issue.get("occurrences", 1)
                        prev_issue["occurrences"] = o1 + o2

                        merged = True
                        break

            if not merged:
                merged_group.append(current_issue)

        consolidated.extend(merged_group)

    consolidated.sort(key=lambda i: i.get("replay_timestamp_ms") or 0)
    
    before_len = len(issues)
    after_len = len(consolidated)
    if before_len != after_len:
        logger.info("Consolidation: %d issues -> %d after merging duplicates", before_len, after_len)
        
    return consolidated


# ---------------------------------------------------------------------------
# Frame / prompt helpers
# ---------------------------------------------------------------------------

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


def _build_event_frame_timeline(
    frames: list[CapturedFrame],
    event_ts: int,
) -> str:
    """Build a frame timeline labeled as BEFORE/AFTER relative to the target event."""
    if not frames:
        return ""

    seen_hashes: set[str] = set()
    img_num = 0
    lines = ["SCREENSHOTS (in chronological order, relative to the target event):"]
    for frame in frames:
        h = hashlib.md5(frame.screenshot_bytes).hexdigest()
        if h not in seen_hashes:
            seen_hashes.add(h)
            img_num += 1
            offset_sec = (frame.timestamp - event_ts) / 1000
            if offset_sec < 0:
                phase = "BEFORE"
            else:
                phase = "AFTER"
            lines.append(
                f"  Image {img_num}: {frame.offset_label} — "
                f"{phase} event ({offset_sec:+.0f}s)"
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


def _dedup_frames(frames: list[CapturedFrame]) -> list[CapturedFrame]:
    """Return unique frames (by content hash) preserving the CapturedFrame metadata."""
    seen: set[str] = set()
    unique: list[CapturedFrame] = []
    for frame in frames:
        h = hashlib.md5(frame.screenshot_bytes).hexdigest()
        if h not in seen:
            seen.add(h)
            unique.append(frame)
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


def _prepare_debug_dir(session_id: str | None) -> Path | None:
    """Create (or clear) a debug directory for this session if SAVE_DEBUG_FRAMES is on."""
    from app.config import settings

    if not settings.SAVE_DEBUG_FRAMES or not session_id:
        return None

    debug_root = Path(__file__).resolve().parents[3] / "debug_frames"
    session_dir = debug_root / session_id

    if session_dir.exists():
        import shutil
        shutil.rmtree(session_dir)

    session_dir.mkdir(parents=True, exist_ok=True)
    logger.info("Debug frames will be saved to %s", session_dir)
    return session_dir


def _save_debug_artifacts(
    debug_dir: Path,
    cluster_idx: int,
    images: list[bytes],
    prompt: str,
    system_prompt: str,
) -> None:
    """Write screenshots and prompt text for a cluster to disk."""
    try:
        for img_idx, img_bytes in enumerate(images):
            path = debug_dir / f"cluster_{cluster_idx}_frame_{img_idx}.png"
            path.write_bytes(img_bytes)

        prompt_path = debug_dir / f"cluster_{cluster_idx}_prompt.txt"
        prompt_path.write_text(
            f"=== SYSTEM PROMPT ===\n{system_prompt}\n\n"
            f"=== USER PROMPT ===\n{prompt}",
            encoding="utf-8",
        )
    except Exception:
        logger.warning("Failed to save debug artifacts for cluster %d", cluster_idx)


def _strip_markdown_fences(text: str) -> str:
    """Remove markdown code fences (```json ... ```) that LLMs often wrap around JSON."""
    text = text.strip()
    if text.startswith("```"):
        first_nl = text.find("\n")
        text = text[first_nl + 1:] if first_nl != -1 else text[3:]
    if text.endswith("```"):
        text = text[:-3]
    return text.strip()


def _parse_issues(response: str) -> list[dict]:
    """Extract the issues array from an LLM JSON response."""
    text = _strip_markdown_fences(response)
    try:
        parsed = json.loads(text)
        if isinstance(parsed, list):
            return parsed
        if isinstance(parsed, dict):
            issues = parsed.get("issues", [])
            return issues if isinstance(issues, list) else []
        return []
    except json.JSONDecodeError:
        logger.warning("Failed to parse LLM response as JSON: %s", text[:300])
        return []
