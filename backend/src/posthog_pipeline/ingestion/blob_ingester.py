from __future__ import annotations

import base64
import copy
import gzip
import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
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

_RRWEB_TYPE_FULL_SNAPSHOT = 2
_RRWEB_TYPE_INCREMENTAL = 3

_RRWEB_INCREMENTAL_SOURCE_MUTATION = 0
_RRWEB_INCREMENTAL_SOURCE_STYLESHEET_RULE = 8
_MUTATION_CHUNK_SIZE = 5000


@dataclass(slots=True)
class BlobIngestionResult:
    events: list[ParsedBlobEvent]
    diagnostics: SnapshotParityDiagnostics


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
        all_events.extend(
            _split_batch_events_by_source(
                parse_blob_payload(
                    blob_payload,
                    source_type="blob_v2",
                    blob_key=f"{start_key}..{end_key}",
                ),
                batch_sources=batch,
            )
        )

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
            all_events.extend(
                parse_blob_payload(
                    blob_payload,
                    source_type=source_type,
                    blob_key=source.blob_key,
                )
            )

    parity = process_snapshots_for_replay(all_events)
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


def parse_blob_payload(
    blob_payload: bytes,
    *,
    source_type: str | None = None,
    blob_key: str | None = None,
) -> list[ParsedBlobEvent]:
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
            normalized_events = _normalize_rrweb_event(rrweb_event)
            for event in normalized_events:
                parsed.append(
                    ParsedBlobEvent(
                        window_id=window_id,
                        rrweb_event=event,
                        source_type=source_type,
                        blob_key=blob_key,
                    )
                )

        # Format B: {"windowId": "...", "data": [{event1}, {event2}]}
        elif isinstance(parsed_json, dict):
            if "type" in parsed_json and "timestamp" in parsed_json:
                window_id = parsed_json.get("windowId") or parsed_json.get("window_id")
                if not isinstance(window_id, str):
                    continue
                normalized_events = _normalize_rrweb_event(parsed_json)
                for event in normalized_events:
                    parsed.append(
                        ParsedBlobEvent(
                            window_id=window_id,
                            rrweb_event=event,
                            source_type=source_type,
                            blob_key=blob_key,
                        )
                    )
                continue

            window_id = parsed_json.get("windowId") or parsed_json.get("window_id")
            if not isinstance(window_id, str):
                continue

            events_data = parsed_json.get("data")
            if isinstance(events_data, list):
                for rrweb_event in events_data:
                    if isinstance(rrweb_event, dict):
                        normalized_events = _normalize_rrweb_event(rrweb_event)
                        for event in normalized_events:
                            parsed.append(
                                ParsedBlobEvent(
                                    window_id=window_id,
                                    rrweb_event=event,
                                    source_type=source_type,
                                    blob_key=blob_key,
                                )
                            )
            elif isinstance(events_data, dict):
                normalized_events = _normalize_rrweb_event(events_data)
                for event in normalized_events:
                    parsed.append(
                        ParsedBlobEvent(
                            window_id=window_id,
                            rrweb_event=event,
                            source_type=source_type,
                            blob_key=blob_key,
                        )
                    )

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


def _normalize_rrweb_event(event: dict) -> list[dict]:
    current_event = copy.deepcopy(event)
    current_event = _decompress_partial_compressed_event(current_event)
    current_event = _decompress_event_data(current_event)
    return _chunk_mutation_snapshot(current_event)


def _decompress_partial_compressed_event(event: dict) -> dict:
    cv = event.get("cv")
    if cv is None:
        return event
    if cv != "2024-10":
        return event

    event_type = event.get("type")
    data = event.get("data")
    if event_type == _RRWEB_TYPE_FULL_SNAPSHOT and isinstance(data, str):
        decoded = _try_unzip_compressed_string(data)
        if decoded is not None:
            event["data"] = decoded
        return event

    if event_type != _RRWEB_TYPE_INCREMENTAL or not isinstance(data, dict):
        return event

    source = data.get("source")
    if source == _RRWEB_INCREMENTAL_SOURCE_STYLESHEET_RULE:
        adds = _try_unzip_compressed_string(data.get("adds"))
        removes = _try_unzip_compressed_string(data.get("removes"))
        if adds is not None:
            data["adds"] = adds
        if removes is not None:
            data["removes"] = removes
        return event

    if source == _RRWEB_INCREMENTAL_SOURCE_MUTATION and "texts" in data:
        for field in ("adds", "removes", "texts", "attributes"):
            decoded = _try_unzip_compressed_string(data.get(field))
            if decoded is not None:
                data[field] = decoded
        return event

    return event


def _try_unzip_compressed_string(value: Any) -> Any | None:
    if not isinstance(value, str):
        return None
    return _try_decode_compressed_string(value)


def _chunk_mutation_snapshot(snapshot: dict) -> list[dict]:
    if snapshot.get("type") != _RRWEB_TYPE_INCREMENTAL:
        return [snapshot]

    data = snapshot.get("data")
    if not isinstance(data, dict):
        return [snapshot]
    if data.get("source") != _RRWEB_INCREMENTAL_SOURCE_MUTATION:
        return [snapshot]

    adds = data.get("adds")
    if not isinstance(adds, list) or len(adds) <= _MUTATION_CHUNK_SIZE:
        return [snapshot]

    removes = data.get("removes")
    texts = data.get("texts")
    attributes = data.get("attributes")
    total_adds = len(adds)
    chunks: list[dict] = []
    chunk_count = (total_adds + _MUTATION_CHUNK_SIZE - 1) // _MUTATION_CHUNK_SIZE

    for i in range(chunk_count):
        start_idx = i * _MUTATION_CHUNK_SIZE
        end_idx = min((i + 1) * _MUTATION_CHUNK_SIZE, total_adds)
        is_first_chunk = i == 0
        is_last_chunk = i == chunk_count - 1

        chunk_snapshot = copy.deepcopy(snapshot)
        chunk_data = chunk_snapshot.get("data")
        if not isinstance(chunk_data, dict):
            continue
        chunk_data["adds"] = adds[start_idx:end_idx]
        chunk_data["removes"] = removes if is_first_chunk else []
        chunk_data["texts"] = texts if is_last_chunk else []
        chunk_data["attributes"] = attributes if is_last_chunk else []
        if "delay" in snapshot:
            chunk_snapshot["delay"] = snapshot.get("delay") or 0
        chunks.append(chunk_snapshot)

    return chunks or [snapshot]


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


def _split_batch_events_by_source(
    events: list[ParsedBlobEvent],
    *,
    batch_sources: list[BlobSource],
) -> list[ParsedBlobEvent]:
    """Mirror PostHog's source-splitting for ranged blob_v2 fetches.

    PostHog fetches a range and then assigns each parsed snapshot back to a
    specific source using source end timestamps. We do the same so downstream
    processing preserves per-source ordering semantics.
    """
    if not events or not batch_sources:
        return events
    if len(batch_sources) == 1:
        only = batch_sources[0]
        return [
            parsed.model_copy(update={"source_type": only.source, "blob_key": only.blob_key})
            for parsed in events
        ]

    source_entries = []
    for src in batch_sources:
        end_ms = _parse_iso_ts_ms(src.end_timestamp) if src.end_timestamp else None
        source_entries.append((src, end_ms))
    source_entries.sort(
        key=lambda item: (
            item[1] if item[1] is not None else 2**63 - 1,
            _coerce_blob_key(item[0].blob_key),
        )
    )

    split_events: list[ParsedBlobEvent] = []
    src_idx = 0
    for parsed in events:
        ts = parsed.rrweb_event.get("timestamp")
        event_ts = ts if isinstance(ts, int) else None
        while src_idx < len(source_entries) - 1:
            current_end = source_entries[src_idx][1]
            if current_end is None or event_ts is None or event_ts <= current_end:
                break
            src_idx += 1
        src = source_entries[src_idx][0]
        split_events.append(
            parsed.model_copy(update={"source_type": src.source, "blob_key": src.blob_key})
        )
    return split_events


def _parse_iso_ts_ms(raw: str) -> int | None:
    value = raw.strip()
    if not value:
        return None
    # Example: 2025-05-18T03:59:47.122000Z
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    return int(dt.timestamp() * 1000)


def _blob_event_timestamp(event: ParsedBlobEvent) -> int:
    raw_timestamp = event.rrweb_event.get("timestamp")
    if isinstance(raw_timestamp, int):
        return raw_timestamp
    return 0
