"""Apply learned feedback rules to suppress or deprioritize findings.

This module sits between heuristic detection and vision verification in the
pipeline. It compares each Finding against the project's active feedback rules
and either removes it (suppress) or lowers its confidence (deprioritize).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import urlparse, urlunparse
import re

from src.posthog_pipeline.detection.models import Finding

logger = logging.getLogger(__name__)

_DYNAMIC_SEGMENT_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
    r"|\d{6,}"
    r"|[0-9a-f]{24,}",
    re.IGNORECASE,
)

_SEVERITY_RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}
_RANK_SEVERITY = {v: k for k, v in _SEVERITY_RANK.items()}


@dataclass
class FeedbackRuleDTO:
    """Lightweight representation of a FeedbackRule loaded from the DB."""
    id: str
    rule_type: str  # "suppress" | "deprioritize" | "boost"
    signal: str
    url_pattern: Optional[str] = None
    element_pattern: Optional[str] = None
    source_feedback: str = ""
    feedback_note: Optional[str] = None
    match_count: int = 0


@dataclass
class FilterResult:
    """Outcome of applying feedback rules to a list of findings."""
    findings: list[Finding]
    suppressed_count: int = 0
    deprioritized_count: int = 0
    rule_matches: list[tuple[str, str]] = field(default_factory=list)


def _normalize_url(url: Optional[str]) -> str:
    if not url:
        return ""
    try:
        parsed = urlparse(url)
        path = _DYNAMIC_SEGMENT_RE.sub("*", parsed.path)
        return urlunparse((parsed.scheme, parsed.netloc, path, "", "", ""))
    except Exception:
        return url or ""


def _matches_rule(finding: Finding, rule: FeedbackRuleDTO) -> bool:
    """Check if a finding matches a feedback rule."""
    if finding.signal != rule.signal and finding.detector != rule.signal:
        return False

    if rule.url_pattern:
        finding_url = _normalize_url(finding.evidence.url)
        if finding_url != rule.url_pattern:
            return False

    if rule.element_pattern:
        finding_element = finding.evidence.text_content or ""
        if rule.element_pattern not in finding_element:
            return False

    return True


def _partially_matches_rule(finding: Finding, rule: FeedbackRuleDTO) -> bool:
    """Check if a finding partially matches (same signal, different specifics).

    Used to include feedback context in LLM prompts for related findings.
    """
    return (
        (finding.signal == rule.signal or finding.detector == rule.signal)
        and not _matches_rule(finding, rule)
    )


def apply_feedback_rules(
    findings: list[Finding],
    rules: list[FeedbackRuleDTO],
) -> FilterResult:
    """Filter findings according to feedback rules.

    - suppress rules: remove the finding entirely
    - deprioritize rules: halve the confidence score
    """
    if not rules:
        return FilterResult(findings=findings)

    suppress_rules = [r for r in rules if r.rule_type == "suppress"]
    deprioritize_rules = [r for r in rules if r.rule_type == "deprioritize"]

    filtered: list[Finding] = []
    suppressed = 0
    deprioritized = 0
    matches: list[tuple[str, str]] = []

    for f in findings:
        matched_suppress = next(
            (r for r in suppress_rules if _matches_rule(f, r)), None,
        )
        if matched_suppress:
            suppressed += 1
            matched_suppress.match_count += 1
            matches.append((matched_suppress.id, f.signal))
            logger.info(
                "Suppressed finding signal=%s url=%s (rule %s)",
                f.signal, f.evidence.url, matched_suppress.id,
            )
            continue

        matched_deprioritize = next(
            (r for r in deprioritize_rules if _matches_rule(f, r)), None,
        )
        if matched_deprioritize:
            f.confidence = f.confidence * 0.5
            deprioritized += 1
            matched_deprioritize.match_count += 1
            matches.append((matched_deprioritize.id, f.signal))

        filtered.append(f)

    if suppressed or deprioritized:
        logger.info(
            "Feedback filter: %d suppressed, %d deprioritized out of %d findings",
            suppressed, deprioritized, len(findings),
        )

    return FilterResult(
        findings=filtered,
        suppressed_count=suppressed,
        deprioritized_count=deprioritized,
        rule_matches=matches,
    )


def get_relevant_feedback_context(
    finding: Finding,
    rules: list[FeedbackRuleDTO],
) -> list[FeedbackRuleDTO]:
    """Return rules that are relevant context for a finding.

    These are partial matches (same signal type but different URL/element)
    whose feedback notes can be injected into the LLM prompt.
    """
    return [
        r for r in rules
        if r.feedback_note and (
            _matches_rule(finding, r) or _partially_matches_rule(finding, r)
        )
    ]


def compute_severity_boost(
    signal: str,
    current_severity: str,
    rules: list[FeedbackRuleDTO],
    threshold: int = 3,
) -> str:
    """Boost severity if the signal has enough positive engagement rules."""
    boost_rules = [
        r for r in rules
        if r.rule_type == "boost" and r.signal == signal
    ]
    if len(boost_rules) < threshold:
        return current_severity

    current_rank = _SEVERITY_RANK.get(current_severity, 1)
    boosted_rank = min(current_rank + 1, 3)
    return _RANK_SEVERITY.get(boosted_rank, current_severity)
