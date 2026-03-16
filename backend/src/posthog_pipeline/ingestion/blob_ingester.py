from __future__ import annotations

import base64
import gzip
import logging
from typing import Any

import orjson
import snappy

from src.posthog_pipeline.client.posthog_client import PipelinePostHogClient
from src.posthog_pipeline.models.rrweb import ParsedBlobEvent

logger = logging.getLogger(__name__)


async def ingest_session_blobs(
    client: PipelinePostHogClient,
    session_id: str,
) -> list[ParsedBlobEvent]:
    sources = await client.get_snapshot_sources(session_id)
    ordered_sources = sorted(sources.sources, key=lambda s: _coerce_blob_key(s.blob_key))
    if not ordered_sources:
        return []

    all_events: list[ParsedBlobEvent] = []
    
    # The API supports fetching up to 20 blob keys at once using start_blob_key and end_blob_key
    batch_size = 20
    
    for i in range(0, len(ordered_sources), batch_size):
        batch = ordered_sources[i:i + batch_size]
        start_key = batch[0].blob_key
        end_key = batch[-1].blob_key
        
        blob_payload = await client.fetch_blob_range(
            session_id=session_id,
            start_blob_key=start_key,
            end_blob_key=end_key,
            decompress=True,
        )
        all_events.extend(parse_blob_payload(blob_payload))

    return sorted(all_events, key=_blob_event_timestamp)


def parse_blob_payload(blob_payload: bytes) -> list[ParsedBlobEvent]:
    data = _decompress_blob(blob_payload)

    parsed: list[ParsedBlobEvent] = []

    for line in data.split(b"\n"):
        if not line.strip():
            continue
        try:
            parsed_json = orjson.loads(line)
        except (orjson.JSONDecodeError, UnicodeDecodeError):
            continue

        # Format A: ["windowId", {rrweb_event}]
        if isinstance(parsed_json, list):
            if len(parsed_json) != 2:
                continue
            window_id, rrweb_event = parsed_json
            if not isinstance(window_id, str) or not isinstance(rrweb_event, dict):
                continue
            rrweb_event = _decompress_event_data(rrweb_event)
            parsed.append(ParsedBlobEvent(window_id=window_id, rrweb_event=rrweb_event))
            
        # Format B: {"windowId": "...", "data": [{event1}, {event2}]}
        elif isinstance(parsed_json, dict):
            window_id = parsed_json.get("windowId") or parsed_json.get("window_id")
            if not isinstance(window_id, str):
                continue
                
            events_data = parsed_json.get("data")
            if isinstance(events_data, list):
                for rrweb_event in events_data:
                    if isinstance(rrweb_event, dict):
                        rrweb_event = _decompress_event_data(rrweb_event)
                        parsed.append(ParsedBlobEvent(window_id=window_id, rrweb_event=rrweb_event))
            elif isinstance(events_data, dict):
                events_data = _decompress_event_data(events_data)
                parsed.append(ParsedBlobEvent(window_id=window_id, rrweb_event=events_data))

    return parsed


def _decompress_blob(blob_payload: bytes) -> bytes:
    """Handle the various blob wire formats PostHog may return.

    Formats observed:
    1. Raw JSON (starts with ``[`` or ``{``)
    2. Raw snappy-compressed JSONL
    3. Length-prefixed snappy: a 4-byte big-endian length header followed by the
       snappy-compressed payload.  PostHog's blob_v2 endpoint uses this format.
    """
    if not blob_payload:
        return blob_payload

    if blob_payload[0:1] in (b"[", b"{"):
        return blob_payload

    # Try raw snappy first (cheaper check).
    try:
        return snappy.decompress(blob_payload)
    except Exception:
        pass

    # Try stripping 4-byte big-endian length prefix then decompressing.
    if len(blob_payload) > 4:
        try:
            return snappy.decompress(blob_payload[4:])
        except Exception:
            pass

    return blob_payload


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


def _decompress_event_data(event: dict) -> dict:
    """Decompress event-level `data` field if it's a compressed string.

    PostHog's posthog-js SDK compresses large event payloads (especially
    FullSnapshots) using gzip via fflate, then base64-encodes the result.
    """
    data = event.get("data")
    if not isinstance(data, str):
        return event

    decoded = _try_decode_compressed_string(data)
    if decoded is not None:
        event["data"] = decoded
    else:
        logger.warning(
            "Could not decompress event data string (%d chars) for event type %s",
            len(data), event.get("type"),
        )
    return event


def _try_decode_compressed_string(data_str: str) -> Any:
    # Strategy 1: raw bytes (latin-1) -> gzip -> JSON
    # PostHog's posthog-js compresses with fflate (gzip), stored as latin-1 chars
    try:
        raw = data_str.encode("latin-1")
        decompressed = gzip.decompress(raw)
        return orjson.loads(decompressed)
    except Exception:
        pass

    # Strategy 2: raw bytes (latin-1) -> snappy -> JSON
    try:
        raw = data_str.encode("latin-1")
        decompressed = snappy.decompress(raw)
        return orjson.loads(decompressed)
    except Exception:
        pass

    # Strategy 3: base64 -> gzip -> JSON
    try:
        raw = base64.b64decode(data_str)
        decompressed = gzip.decompress(raw)
        return orjson.loads(decompressed)
    except Exception:
        pass

    # Strategy 3: base64 -> snappy -> JSON
    try:
        raw = base64.b64decode(data_str)
        decompressed = snappy.decompress(raw)
        return orjson.loads(decompressed)
    except Exception:
        pass

    # Strategy 4: double base64 -> gzip -> JSON (PostHog PR #15542)
    try:
        raw = base64.b64decode(data_str)
        raw = base64.b64decode(raw)
        decompressed = gzip.decompress(raw)
        return orjson.loads(decompressed)
    except Exception:
        pass

    # Strategy 5: raw JSON string (uncompressed but stringified)
    try:
        return orjson.loads(data_str.encode())
    except Exception:
        pass

    return None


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
