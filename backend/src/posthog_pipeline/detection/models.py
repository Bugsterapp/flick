from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ScreenshotHint(BaseModel):
    from_ts: int
    to_ts: int


class FindingEvidence(BaseModel):
    dom_node_id: int | None = None
    url: str | None = None
    text_content: str | None = None
    network_request: dict[str, Any] | None = None
    screenshot_hint: ScreenshotHint | None = None


class Finding(BaseModel):
    detector: str
    severity: Literal["low", "medium", "high", "critical"]
    category: Literal["visual", "performance", "logic", "navigation"]
    signal: str
    description: str
    timestamp: int
    evidence: FindingEvidence
    confidence: float = Field(ge=0.0, le=1.0)
    confidence_tier: int | None = None
    verification_status: Literal["confirmed", "false_positive", "unclear"] | None = None
    verification_explanation: str | None = None
