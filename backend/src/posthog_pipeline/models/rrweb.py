from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class ParsedBlobEvent(BaseModel):
    """One parsed JSONL line from a PostHog blob_v2 snapshot payload."""

    window_id: str
    rrweb_event: dict[str, Any]
    source_type: str | None = None
    blob_key: str | None = None
