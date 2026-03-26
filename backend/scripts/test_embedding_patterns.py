#!/usr/bin/env python3
"""Test the embedding + clustering pattern extraction on existing session summaries.

Loads already-summarized sessions from the DB and runs ONLY the pattern
extraction step (skipping discovery, preprocessing, and summarization).

Usage:
    cd backend
    source .venv/bin/activate
    python -m scripts.test_embedding_patterns --project-id <UUID> [--limit 50] [--strategy both]

Options:
    --project-id   UUID of the project to load summaries from (required)
    --limit        Max sessions to load (default: 50)
    --strategy     "embedding", "llm", or "both" for A/B comparison (default: embedding)
"""

import argparse
import asyncio
import json
import logging
import os
import sys
import time

# Ensure the backend package is importable
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s %(name)s — %(message)s",
)
logger = logging.getLogger("test_embedding_patterns")


async def load_summaries(project_id: str, limit: int):
    """Load existing session summaries from the DB."""
    from sqlalchemy import select
    from app.database import async_session
    from app.models.event_session_summary import EventSessionSummary
    from src.posthog_pipeline.summarization.summary_models import SingleSessionSummary

    async with async_session() as db:
        stmt = (
            select(EventSessionSummary)
            .where(EventSessionSummary.project_id == project_id)
            .order_by(EventSessionSummary.created_at.desc())
            .limit(limit)
        )
        result = await db.execute(stmt)
        rows = result.scalars().all()

    if not rows:
        logger.error("No summaries found for project %s", project_id)
        return {}, {}, {}, {}, {}

    session_summaries = {}
    session_metadata = {}
    event_timestamps = {}
    event_urls = {}
    event_contexts = {}

    for row in rows:
        sid = row.session_id
        try:
            session_summaries[sid] = SingleSessionSummary(**row.summary)
        except Exception as e:
            logger.warning("Skipping session %s: bad summary format: %s", sid, e)
            continue

        # Build metadata from session_metadata JSONB
        meta = row.session_metadata or {}
        session_metadata[sid] = {
            "replay_url": row.replay_url or "",
            "distinct_id": meta.get("distinct_id", ""),
            "person_display": meta.get("person_display", ""),
            "start_url": meta.get("start_url", ""),
            "start_time": meta.get("start_time", ""),
        }

        # Event-level data (may be None if not stored)
        if row.event_ids_mapping:
            event_timestamps[sid] = {}  # We don't have timestamps in DB, just mappings
        if row.url_mapping:
            event_urls[sid] = row.url_mapping

    logger.info("Loaded %d valid summaries from DB", len(session_summaries))
    return session_summaries, session_metadata, event_timestamps, event_urls, event_contexts


async def run_extraction(strategy: str, gemini_client, session_summaries, session_metadata,
                         event_timestamps, event_urls, event_contexts):
    """Run pattern extraction with the given strategy."""
    from src.posthog_pipeline.summarization.pattern_extractor import (
        _extract_patterns_embedding,
        _extract_patterns_llm_only,
    )
    from src.posthog_pipeline.summarization.constants import PATTERN_MODEL

    start = time.time()

    if strategy == "embedding":
        logger.info("=" * 60)
        logger.info("Running EMBEDDING + CLUSTERING strategy")
        logger.info("=" * 60)
        report = await _extract_patterns_embedding(
            gemini_client, session_summaries, session_metadata,
            event_timestamps=event_timestamps,
            event_urls=event_urls,
            event_contexts=event_contexts,
        )
    else:
        logger.info("=" * 60)
        logger.info("Running LLM-ONLY strategy")
        logger.info("=" * 60)
        report = await _extract_patterns_llm_only(
            gemini_client, session_summaries, session_metadata,
            model=PATTERN_MODEL,
            event_timestamps=event_timestamps,
            event_urls=event_urls,
            event_contexts=event_contexts,
        )

    elapsed = time.time() - start
    return report, elapsed


def print_report(report, strategy: str, elapsed: float):
    """Pretty-print a pattern report."""
    print(f"\n{'=' * 60}")
    print(f"  Strategy: {strategy.upper()}")
    print(f"  Time: {elapsed:.1f}s")
    print(f"  Sessions analyzed: {report.sessions_analyzed}")
    print(f"  Patterns found: {len(report.patterns)}")
    print(f"{'=' * 60}\n")

    for i, p in enumerate(report.patterns, 1):
        severity_icon = {"critical": "🔴", "warning": "🟡", "info": "🔵"}.get(p.severity, "⚪")
        print(f"  {i}. {severity_icon} [{p.severity}] {p.name}")
        print(f"     Type: {p.pattern_type} | Affected: {p.affected_session_count} sessions | Examples: {p.total_example_count}")
        print(f"     {p.description[:120]}{'...' if len(p.description) > 120 else ''}")
        if p.examples:
            ex = p.examples[0]
            print(f"     Example: {ex.description[:80]}{'...' if len(ex.description) > 80 else ''}")
        print()

    # Also dump to JSON file for comparison
    filename = f"pattern_report_{strategy}.json"
    with open(filename, "w") as f:
        json.dump(report.model_dump(mode="json", exclude_none=True), f, indent=2)
    print(f"  Full report saved to: {filename}\n")


async def main():
    parser = argparse.ArgumentParser(description="Test embedding pattern extraction on existing summaries")
    parser.add_argument("--project-id", required=True, help="Project UUID")
    parser.add_argument("--limit", type=int, default=50, help="Max sessions to load (default: 50)")
    parser.add_argument("--strategy", choices=["embedding", "llm", "both"], default="embedding",
                        help="Strategy to test (default: embedding)")
    args = parser.parse_args()

    # Load summaries from DB
    logger.info("Loading summaries for project %s (limit=%d)...", args.project_id, args.limit)
    session_summaries, session_metadata, event_timestamps, event_urls, event_contexts = \
        await load_summaries(args.project_id, args.limit)

    if not session_summaries:
        print("No summaries found. Run the full pipeline first to generate session summaries.")
        sys.exit(1)

    print(f"\nLoaded {len(session_summaries)} sessions. Running pattern extraction...\n")

    # Create Gemini client
    from app.services.llm_client import create_gemini_genai_client
    gemini_client = create_gemini_genai_client()

    strategies = [args.strategy] if args.strategy != "both" else ["embedding", "llm"]

    for strategy in strategies:
        try:
            report, elapsed = await run_extraction(
                strategy, gemini_client, session_summaries, session_metadata,
                event_timestamps, event_urls, event_contexts,
            )
            print_report(report, strategy, elapsed)
        except Exception as e:
            logger.error("Strategy '%s' failed: %s", strategy, e, exc_info=True)


if __name__ == "__main__":
    asyncio.run(main())
