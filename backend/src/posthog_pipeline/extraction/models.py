from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class NodeInfo(BaseModel):
    node_id: int
    tag: str
    classes: list[str] = []
    attributes: dict[str, str] = {}
    parent_id: int | None = None
    is_interactive: bool = False


class TextChange(BaseModel):
    node_id: int
    value: str


class AttrChange(BaseModel):
    node_id: int
    attr: str
    value: str | None


class MutationRecord(BaseModel):
    timestamp: int
    window_id: str
    added_nodes: list[NodeInfo] = []
    removed_node_ids: list[int] = []
    text_changes: list[TextChange] = []
    attribute_changes: list[AttrChange] = []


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


class DOMNodeRegistry(BaseModel):
    nodes: dict[int, NodeInfo] = {}

    model_config = {"arbitrary_types_allowed": True}

    def lookup(self, node_id: int) -> NodeInfo | None:
        return self.nodes.get(node_id)

    def is_interactive(self, node_id: int) -> bool:
        info = self.nodes.get(node_id)
        return info.is_interactive if info else False

    def has_class(self, node_id: int, cls: str) -> bool:
        info = self.nodes.get(node_id)
        return cls in info.classes if info else False


class SessionStreams(BaseModel):
    dom_snapshots: list[DOMSnapshot] = []
    navigation: list[NavigationEvent] = []
    interactions: list[InteractionEvent] = []
    network: list[NetworkRequest] = []
    console: list[ConsoleEntry] = []
    errors: list[ErrorEvent] = []
    node_registry: DOMNodeRegistry | None = None
    mutation_log: list[MutationRecord] = []
