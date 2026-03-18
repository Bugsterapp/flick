import asyncio

import orjson
import snappy

from src.posthog_pipeline.client.types import BlobSource, SnapshotSourcesResponse
from src.posthog_pipeline.ingestion.blob_ingester import (
    _decode_length_prefixed_snappy,
    ingest_session_blobs,
    parse_blob_payload,
)


def _prefixed_payload(blocks: list[bytes]) -> bytes:
    payload = bytearray()
    for block in blocks:
        payload.extend(len(block).to_bytes(4, byteorder="big", signed=False))
        payload.extend(block)
    return bytes(payload)


def test_length_prefixed_snappy_decoding_roundtrip() -> None:
    line1 = orjson.dumps(["window-a", {"type": 4, "timestamp": 1000, "data": {"href": "https://a"}}])
    line2 = orjson.dumps(["window-a", {"type": 2, "timestamp": 1001, "data": {"node": {"id": 1}}}])
    block1 = snappy.compress(line1)
    block2 = snappy.compress(line2)
    payload = _prefixed_payload([block1, block2])

    decoded = _decode_length_prefixed_snappy(payload)
    assert decoded is not None
    parsed = parse_blob_payload(payload)
    assert len(parsed) == 2
    assert parsed[0].window_id == "window-a"
    assert parsed[1].rrweb_event["type"] == 2


def test_ingest_session_blobs_supports_blob_v2_and_lts_sources() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.calls: list[tuple[str, str]] = []

        async def get_snapshot_sources(self, _session_id: str) -> SnapshotSourcesResponse:
            return SnapshotSourcesResponse(
                sources=[
                    BlobSource(source="blob_v2", blob_key="1"),
                    BlobSource(source="blob_v2_lts", blob_key="lts-1"),
                ]
            )

        async def fetch_blob_range(
            self,
            session_id: str,
            start_blob_key: str,
            end_blob_key: str,
            decompress: bool = True,
            source: str = "blob_v2",
        ) -> bytes:
            self.calls.append(("fetch_blob_range", source))
            assert session_id == "session-1"
            assert start_blob_key == "1"
            assert end_blob_key == "1"
            assert decompress is False
            line = orjson.dumps(
                ["window-a", {"type": 2, "timestamp": 2000, "data": {"node": {"id": 1}}}]
            )
            return line + b"\n"

        async def fetch_snapshot_source(
            self,
            session_id: str,
            source: str,
            *,
            blob_key: str | None = None,
            start_blob_key: str | None = None,
            end_blob_key: str | None = None,
            decompress: bool = False,
        ) -> bytes:
            self.calls.append(("fetch_snapshot_source", source))
            assert session_id == "session-1"
            assert source == "blob_v2_lts"
            assert blob_key == "lts-1"
            assert start_blob_key is None
            assert end_blob_key is None
            assert decompress is False
            line = orjson.dumps(
                ["window-b", {"type": 4, "timestamp": 1999, "data": {"href": "https://b"}}]
            )
            return line + b"\n"

    result = asyncio.run(ingest_session_blobs(FakeClient(), "session-1"))

    window_ids = {ev.window_id for ev in result.events}
    assert window_ids == {"window-a", "window-b"}
    assert result.diagnostics.total_windows == 2
    assert result.diagnostics.total_events == 2
    assert result.diagnostics.synthetic_meta_added == 0
    assert result.diagnostics.is_replayable is False
