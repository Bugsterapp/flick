from __future__ import annotations

from pydantic import BaseModel


class DOMTextNode(BaseModel):
    node_id: int
    text: str
    tag: str | None = None
    parent_tag: str | None = None


class DOMSnapshot(BaseModel):
    timestamp: int
    window_id: str
    text_nodes: list[DOMTextNode] = []


class NavigationEvent(BaseModel):
    timestamp: int
    url: str
    viewport_width: int | None = None
    viewport_height: int | None = None
    window_id: str


class InteractionEvent(BaseModel):
    timestamp: int
    interaction_type: str
    window_id: str
    node_id: int | None = None
    x: float | None = None
    y: float | None = None
    scroll_x: float | None = None
    scroll_y: float | None = None
    text: str | None = None


class NetworkRequest(BaseModel):
    timestamp: int
    url: str
    method: str = "GET"
    status: int | None = None
    duration_ms: float | None = None
    request_size: int | None = None
    response_size: int | None = None
    is_fetch: bool = True


class ConsoleEntry(BaseModel):
    timestamp: int
    level: str
    message: str
    trace: str | None = None


class ErrorEvent(BaseModel):
    timestamp: int
    error_type: str
    message: str
    stack: str | None = None
    source: str | None = None


class SessionStreams(BaseModel):
    dom_snapshots: list[DOMSnapshot] = []
    navigation: list[NavigationEvent] = []
    interactions: list[InteractionEvent] = []
    network: list[NetworkRequest] = []
    console: list[ConsoleEntry] = []
    errors: list[ErrorEvent] = []
