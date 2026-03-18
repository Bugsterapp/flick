from __future__ import annotations

import base64
import gzip
import logging
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

import orjson
import snappy

from src.posthog_pipeline.client.types import BlobSource
from src.posthog_pipeline.client.posthog_client import PipelinePostHogClient
from src.posthog_pipeline.ingestion.snapshot_parity import (
    SnapshotParityDiagnostics,
    process_snapshots_for_replay,
)
from src.posthog_pipeline.models.rrweb import ParsedBlobEvent

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class BlobIngestionResult:
    events: list[ParsedBlobEvent]
    diagnostics: SnapshotParityDiagnostics


async def ingest_session_blobs(
    client: PipelinePostHogClient,
    session_id: str,
) -> BlobIngestionResult:
    sources = await client.get_snapshot_sources(session_id)
    ordered_sources = sorted(sources.sources, key=_source_sort_key)
    if not ordered_sources:
        empty = process_snapshots_for_replay([])
        return BlobIngestionResult(events=[], diagnostics=empty.diagnostics)

    all_events: list[ParsedBlobEvent] = []
    by_source_type: dict[str, list[BlobSource]] = defaultdict(list)
    for source in ordered_sources:
        by_source_type[source.source].append(source)

    # blob_v2 supports ranged retrieval with start/end blob key.
    batch_size = 20
    if "blob_v2" in by_source_type:
        by_source_type["blob_v2"] = sorted(by_source_type["blob_v2"], key=_source_sort_key)
    for i in range(0, len(by_source_type.get("blob_v2", [])), batch_size):
        batch = by_source_type["blob_v2"][i:i + batch_size]
        start_key = batch[0].blob_key
        end_key = batch[-1].blob_key
        blob_payload = await client.fetch_blob_range(
            session_id=session_id,
            start_blob_key=start_key,
            end_blob_key=end_key,
            decompress=False,
            source="blob_v2",
        )
        all_events.extend(parse_blob_payload(blob_payload))

    # Other source types are loaded one key at a time.
    for source_type, source_list in by_source_type.items():
        if source_type == "blob_v2":
            continue
        if source_type == "file":
            logger.info("Skipping snapshot source type 'file' (not blob-backed)")
            continue
        for source in source_list:
            blob_payload = await client.fetch_snapshot_source(
                session_id=session_id,
                source=source_type,
                blob_key=source.blob_key,
                decompress=False,
            )
            all_events.extend(parse_blob_payload(blob_payload))

    sorted_events = sorted(all_events, key=_blob_event_timestamp)
    parity = process_snapshots_for_replay(sorted_events)
    logger.info(
        "Blob parity diagnostics: windows=%d, events=%d, full=%d, meta=%d, "
        "synthetic_meta=%d, dropped_duplicates=%d, replayable=%s",
        parity.diagnostics.total_windows,
        parity.diagnostics.total_events,
        parity.diagnostics.total_full_snapshots,
        parity.diagnostics.total_meta,
        parity.diagnostics.synthetic_meta_added,
        parity.diagnostics.duplicate_events_dropped,
        parity.diagnostics.is_replayable,
    )
    return BlobIngestionResult(events=parity.events, diagnostics=parity.diagnostics)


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

    if _looks_like_length_prefixed_snappy(blob_payload):
        decoded = _decode_length_prefixed_snappy(blob_payload)
        if decoded is not None:
            return decoded
        logger.warning("Failed length-prefixed snappy decode; falling back to alternate paths")

    # Try raw snappy.
    try:
        return snappy.decompress(blob_payload)
    except Exception:
        pass

    # Fallback: sometimes payload has a single leading 4-byte prefix.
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


def _source_sort_key(source: BlobSource) -> tuple[int, int, str, str]:
    return (
        _source_type_rank(source.source),
        _coerce_blob_key(source.blob_key),
        source.start_timestamp or "",
        source.end_timestamp or "",
    )


def _source_type_rank(source_type: str) -> int:
    if source_type == "blob_v2":
        return 0
    if source_type == "blob_v2_lts":
        return 1
    return 99


def _looks_like_length_prefixed_snappy(blob_payload: bytes) -> bool:
    if len(blob_payload) < 8:
        return False
    first_len = int.from_bytes(blob_payload[0:4], byteorder="big", signed=False)
    if first_len <= 0:
        return False
    return 4 + first_len <= len(blob_payload)


def _decode_length_prefixed_snappy(blob_payload: bytes) -> bytes | None:
    blocks: list[bytes] = []
    offset = 0

    while offset < len(blob_payload):
        if offset + 4 > len(blob_payload):
            return None
        block_len = int.from_bytes(
            blob_payload[offset: offset + 4], byteorder="big", signed=False,
        )
        offset += 4
        if block_len <= 0 or offset + block_len > len(blob_payload):
            return None
        compressed = blob_payload[offset: offset + block_len]
        offset += block_len
        try:
            decompressed = snappy.decompress(compressed)
        except Exception:
            return None
        blocks.append(decompressed)

    return b"\n".join(blocks)


def _blob_event_timestamp(event: ParsedBlobEvent) -> int:
    raw_timestamp = event.rrweb_event.get("timestamp")
    if isinstance(raw_timestamp, int):
        return raw_timestamp
    return 0
