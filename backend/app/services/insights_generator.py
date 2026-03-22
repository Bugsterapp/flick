"""Generate pre-computed insight reports from session summaries.

Aggregates session_summaries for a given period and uses Gemini to produce
a headline narrative, top friction points, drop-off highlights, and critical
issues — each linked back to specific session IDs for traceability.
"""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional

from google.genai import Client as GenAIClient
from google.genai import types
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings as app_settings
from app.models.insight_report import InsightReport
from app.models.issue_group import IssueGroup
from app.models.session_summary import SessionSummary
from app.services.llm_client import create_gemini_genai_client

logger = logging.getLogger(__name__)

GEMINI_MODEL = "gemini-3-flash-preview"

INSIGHTS_PROMPT = """\
You are a product analytics assistant. You are given aggregated data from
session replay analysis for a specific time period.

Generate a concise insight report in JSON format.

## Input
- Session summaries with friction points, drop-offs, and sentiment
- Issue group data with affected user counts
- Period statistics

## Output format
```json
{{
  "headline_narrative": "2-3 sentence summary of the most important finding this period. Be specific with numbers.",
  "top_friction_points": [
    {{
      "page": "/page-path",
      "description": "What friction users experienced",
      "users_affected": 12,
      "friction_type": "error|confusion|performance|form_issue",
      "change_vs_previous": "up|down|new|stable",
      "session_ids": ["session-id-1", "session-id-2"]
    }}
  ],
  "drop_off_highlights": [
    {{
      "page": "/page-path",
      "description": "Why users likely left at this point",
      "users_affected": 8,
      "session_ids": ["session-id-1"]
    }}
  ]
}}
```

Rules:
- Top friction points: max 5, ranked by users_affected
- Drop-off highlights: max 3
- Be specific and actionable. Use numbers.
- If data is sparse, say so honestly. Don't invent patterns.
"""

MIN_SESSIONS_FOR_INSIGHTS = 3


async def generate_insight_report(
    db: AsyncSession,
    project_id: uuid.UUID,
    period_type: str,
    period_start: date,
    period_end: date,
    previous_period_start: Optional[date] = None,
    previous_period_end: Optional[date] = None,
) -> Optional[InsightReport]:
    """Generate an insight report for the given period and upsert it."""
    summaries = await _fetch_summaries(db, project_id, period_start, period_end)

    if len(summaries) < MIN_SESSIONS_FOR_INSIGHTS:
        logger.info(
            "Skipping insight generation for %s %s: only %d sessions (need %d)",
            period_type, period_start, len(summaries), MIN_SESSIONS_FOR_INSIGHTS,
        )
        return None

    issue_groups = await _fetch_issue_groups(db, project_id, period_start, period_end)

    previous_summaries = []
    if previous_period_start and previous_period_end:
        previous_summaries = await _fetch_summaries(
            db, project_id, previous_period_start, previous_period_end,
        )

    aggregated = _aggregate_summaries(summaries, issue_groups, previous_summaries)

    gemini_client = create_gemini_genai_client(app_settings.GEMINI_API_KEY)
    insights = await _generate_with_gemini(gemini_client, aggregated, period_type, period_start, period_end)

    session_stats = {
        "total_sessions": len(summaries),
        "total_issues": sum(s.issues_found for s in summaries),
        "sentiment_breakdown": dict(Counter(s.user_sentiment for s in summaries if s.user_sentiment)),
        "outcome_breakdown": dict(Counter(s.session_outcome for s in summaries if s.session_outcome)),
    }

    critical_issues = [
        {
            "title": ig.title,
            "type": ig.type,
            "severity": ig.severity,
            "users_affected": len(ig.affected_users) if ig.affected_users else 0,
            "occurrence_count": ig.occurrence_count,
            "group_id": str(ig.id),
            "sample_session_ids": ig.sample_session_ids or [],
        }
        for ig in issue_groups
        if ig.severity in ("critical", "high")
    ][:10]

    report = await _upsert_report(
        db=db,
        project_id=project_id,
        period_type=period_type,
        period_start=period_start,
        period_end=period_end,
        headline_narrative=insights.get("headline_narrative", "No significant findings."),
        top_friction_points=insights.get("top_friction_points", []),
        drop_off_highlights=insights.get("drop_off_highlights", []),
        critical_issues=critical_issues,
        session_stats=session_stats,
        sessions_analyzed=len(summaries),
        issues_found=sum(s.issues_found for s in summaries),
    )

    return report


async def _fetch_summaries(
    db: AsyncSession,
    project_id: uuid.UUID,
    start: date,
    end: date,
) -> list[SessionSummary]:
    result = await db.execute(
        select(SessionSummary)
        .where(
            SessionSummary.project_id == project_id,
            SessionSummary.session_date >= start,
            SessionSummary.session_date <= end,
        )
        .order_by(SessionSummary.session_date.desc())
    )
    return list(result.scalars().all())


async def _fetch_issue_groups(
    db: AsyncSession,
    project_id: uuid.UUID,
    start: date,
    end: date,
) -> list[IssueGroup]:
    start_dt = datetime.combine(start, datetime.min.time(), tzinfo=timezone.utc)
    end_dt = datetime.combine(end, datetime.max.time(), tzinfo=timezone.utc)
    result = await db.execute(
        select(IssueGroup)
        .where(
            IssueGroup.project_id == project_id,
            IssueGroup.last_seen >= start_dt,
            IssueGroup.last_seen <= end_dt,
            IssueGroup.status == "open",
        )
        .order_by(IssueGroup.occurrence_count.desc())
        .limit(50)
    )
    return list(result.scalars().all())


def _aggregate_summaries(
    summaries: list[SessionSummary],
    issue_groups: list[IssueGroup],
    previous_summaries: list[SessionSummary],
) -> dict[str, Any]:
    """Aggregate session summaries into a structured input for Gemini."""
    friction_by_page: dict[str, list[dict]] = defaultdict(list)
    drop_off_counts: Counter = Counter()
    drop_off_sessions: dict[str, list[str]] = defaultdict(list)

    for s in summaries:
        for fp in (s.friction_points or []):
            page = fp.get("page", "unknown")
            friction_by_page[page].append({
                "type": fp.get("type", "unknown"),
                "description": fp.get("description", ""),
                "session_id": s.session_id,
            })

        if s.drop_off_page:
            drop_off_counts[s.drop_off_page] += 1
            drop_off_sessions[s.drop_off_page].append(s.session_id)

    prev_drop_offs: Counter = Counter()
    for s in previous_summaries:
        if s.drop_off_page:
            prev_drop_offs[s.drop_off_page] += 1

    top_friction = []
    for page, entries in sorted(friction_by_page.items(), key=lambda x: -len(x[1]))[:10]:
        session_ids = list({e["session_id"] for e in entries})
        types = Counter(e["type"] for e in entries)
        top_friction.append({
            "page": page,
            "count": len(entries),
            "session_ids": session_ids[:20],
            "types": dict(types),
            "sample_descriptions": [e["description"] for e in entries[:3]],
        })

    top_drop_offs = []
    for page, count in drop_off_counts.most_common(5):
        prev_count = prev_drop_offs.get(page, 0)
        change = "new" if prev_count == 0 else ("up" if count > prev_count else ("down" if count < prev_count else "stable"))
        top_drop_offs.append({
            "page": page,
            "count": count,
            "session_ids": drop_off_sessions[page][:20],
            "change_vs_previous": change,
        })

    top_issue_groups = [
        {
            "title": ig.title,
            "type": ig.type,
            "severity": ig.severity,
            "occurrence_count": ig.occurrence_count,
            "users_affected": len(ig.affected_users) if ig.affected_users else 0,
        }
        for ig in issue_groups[:10]
    ]

    return {
        "total_sessions": len(summaries),
        "total_issues": sum(s.issues_found for s in summaries),
        "sentiment_counts": dict(Counter(s.user_sentiment for s in summaries if s.user_sentiment)),
        "top_friction": top_friction,
        "top_drop_offs": top_drop_offs,
        "top_issue_groups": top_issue_groups,
        "sample_summaries": [s.summary_text for s in summaries[:10]],
    }


async def _generate_with_gemini(
    client: GenAIClient,
    aggregated: dict[str, Any],
    period_type: str,
    period_start: date,
    period_end: date,
) -> dict[str, Any]:
    """Call Gemini to generate the insight narrative from aggregated data."""
    user_message = (
        f"## Period: {period_type} ({period_start} to {period_end})\n\n"
        f"## Aggregated Data\n```json\n{json.dumps(aggregated, indent=2, default=str)}\n```"
    )

    try:
        response = await asyncio.to_thread(
            client.models.generate_content,
            model=GEMINI_MODEL,
            contents=[user_message],
            config=types.GenerateContentConfig(
                temperature=0,
                system_instruction=INSIGHTS_PROMPT,
                response_mime_type="application/json",
            ),
        )

        raw_text = response.text or ""
        cleaned = raw_text.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.split("\n", 1)[-1].rsplit("```", 1)[0]
        return json.loads(cleaned)
    except Exception as e:
        logger.warning("Gemini insight generation failed: %s", e)
        return _fallback_insights(aggregated)


def _fallback_insights(aggregated: dict[str, Any]) -> dict[str, Any]:
    """Produce a basic insight report without LLM when Gemini fails."""
    total = aggregated["total_sessions"]
    issues = aggregated["total_issues"]

    friction = aggregated.get("top_friction", [])
    top_friction_points = [
        {
            "page": f["page"],
            "description": f["sample_descriptions"][0] if f.get("sample_descriptions") else "Friction observed",
            "users_affected": f["count"],
            "friction_type": list(f.get("types", {}).keys())[0] if f.get("types") else "unknown",
            "change_vs_previous": "stable",
            "session_ids": f.get("session_ids", []),
        }
        for f in friction[:5]
    ]

    drop_offs = aggregated.get("top_drop_offs", [])
    drop_off_highlights = [
        {
            "page": d["page"],
            "description": f"{d['count']} users dropped off at this page",
            "users_affected": d["count"],
            "session_ids": d.get("session_ids", []),
        }
        for d in drop_offs[:3]
    ]

    return {
        "headline_narrative": f"{total} sessions analyzed with {issues} issues found.",
        "top_friction_points": top_friction_points,
        "drop_off_highlights": drop_off_highlights,
    }


async def _upsert_report(
    db: AsyncSession,
    project_id: uuid.UUID,
    period_type: str,
    period_start: date,
    period_end: date,
    headline_narrative: str,
    top_friction_points: list,
    drop_off_highlights: list,
    critical_issues: list,
    session_stats: dict,
    sessions_analyzed: int,
    issues_found: int,
) -> InsightReport:
    """Insert or update an insight report for the given period."""
    result = await db.execute(
        select(InsightReport).where(
            InsightReport.project_id == project_id,
            InsightReport.period_type == period_type,
            InsightReport.period_start == period_start,
        )
    )
    existing = result.scalar_one_or_none()

    if existing:
        existing.period_end = period_end
        existing.headline_narrative = headline_narrative
        existing.top_friction_points = top_friction_points
        existing.drop_off_highlights = drop_off_highlights
        existing.critical_issues = critical_issues
        existing.session_stats = session_stats
        existing.sessions_analyzed = sessions_analyzed
        existing.issues_found = issues_found
        existing.updated_at = datetime.now(timezone.utc)
        return existing

    report = InsightReport(
        project_id=project_id,
        period_type=period_type,
        period_start=period_start,
        period_end=period_end,
        headline_narrative=headline_narrative,
        top_friction_points=top_friction_points,
        drop_off_highlights=drop_off_highlights,
        critical_issues=critical_issues,
        session_stats=session_stats,
        sessions_analyzed=sessions_analyzed,
        issues_found=issues_found,
    )
    db.add(report)
    return report


def get_daily_period(target_date: date) -> tuple[date, date]:
    return target_date, target_date


def get_weekly_period(target_date: date) -> tuple[date, date]:
    """Get the Monday-Sunday week containing target_date."""
    start = target_date - timedelta(days=target_date.weekday())
    end = start + timedelta(days=6)
    return start, end


def get_previous_period(
    period_type: str, period_start: date, period_end: date,
) -> tuple[date, date]:
    if period_type == "daily":
        prev = period_start - timedelta(days=1)
        return prev, prev
    else:
        delta = period_end - period_start + timedelta(days=1)
        prev_end = period_start - timedelta(days=1)
        prev_start = prev_end - delta + timedelta(days=1)
        return prev_start, prev_end
