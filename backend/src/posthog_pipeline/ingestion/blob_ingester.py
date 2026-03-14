from __future__ import annotations

from typing import Any

import orjson
import snappy

from src.posthog_pipeline.client.posthog_client import PipelinePostHogClient
from src.posthog_pipeline.models.rrweb import ParsedBlobEvent


async def ingest_session_blobs(
    client: PipelinePostHogClient,
    session_id: str,
) -> list[ParsedBlobEvent]:
    sources = await client.get_snapshot_sources(session_id)
    ordered_sources = sorted(sources.sources, key=lambda s: _coerce_blob_key(s.blob_key))
    if not ordered_sources:
        return []

    all_events: list[ParsedBlobEvent] = []
    for source in ordered_sources:
        blob_payload = await client.fetch_blob(
            session_id=session_id,
            blob_key=source.blob_key,
            decompress=False,
        )
        all_events.extend(parse_blob_payload(blob_payload))

    return sorted(all_events, key=_blob_event_timestamp)


def parse_blob_payload(blob_payload: bytes) -> list[ParsedBlobEvent]:
    if blob_payload and blob_payload[0:1] in (b"[", b"{"):
        data = blob_payload
    else:
        try:
            data = snappy.decompress(blob_payload)
        except Exception:
            data = blob_payload

    parsed: list[ParsedBlobEvent] = []

    for line in data.split(b"\n"):
        if not line.strip():
            continue
        try:
            window_and_event = orjson.loads(line)
        except (orjson.JSONDecodeError, UnicodeDecodeError):
            continue
        if not isinstance(window_and_event, list) or len(window_and_event) != 2:
            continue

        window_id, rrweb_event = window_and_event
        if not isinstance(window_id, str) or not isinstance(rrweb_event, dict):
            continue

        parsed.append(ParsedBlobEvent(window_id=window_id, rrweb_event=rrweb_event))

    return parsed


def blob_events_to_analyzer_events(parsed_events: list[ParsedBlobEvent]) -> list[dict[str, Any]]:
    """
    Convert rrweb events to a minimal analyzer-compatible shape.

    For now only rrweb Meta events (`type=4`) are mapped to `$pageview` style
    events, so analyzer has URL context even when query results are sparse.
    """
    adapted: list[dict[str, Any]] = []
    for parsed in parsed_events:
        rrweb_event = parsed.rrweb_event
        event_type = rrweb_event.get("type")
        if event_type != 4:
            continue

        data = rrweb_event.get("data") if isinstance(rrweb_event.get("data"), dict) else {}
        href = data.get("href")
        if not href:
            continue

        adapted.append(
            {
                "timestamp": rrweb_event.get("timestamp"),
                "event": "$pageview",
                "properties": {
                    "$current_url": href,
                    "$window_id": parsed.window_id,
                    "$source": "rrweb_meta",
                },
            }
        )
    return adapted


def _coerce_blob_key(value: str) -> int:
    try:
        return int(value)
    except ValueError:
        return 10**9


def _blob_event_timestamp(event: ParsedBlobEvent) -> int:
    raw_timestamp = event.rrweb_event.get("timestamp")
    if isinstance(raw_timestamp, int):
        return raw_timestamp
    return 0
