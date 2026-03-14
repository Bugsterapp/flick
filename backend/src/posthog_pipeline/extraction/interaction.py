from __future__ import annotations

from src.posthog_pipeline.extraction.models import InteractionEvent
from src.posthog_pipeline.models.rrweb import ParsedBlobEvent

_RRWEB_TYPE_INCREMENTAL = 3

_SOURCE_MOUSE_MOVE = 1
_SOURCE_MOUSE_INTERACTION = 2
_SOURCE_SCROLL = 3
_SOURCE_INPUT = 5

# rrweb MouseInteraction sub-types we care about (clicks).
_CLICK_SUBTYPES = frozenset({0, 1, 2, 3, 4})  # MouseUp, MouseDown, Click, ContextMenu, DblClick

_MOUSE_MOVE_SAMPLE_RATE = 10


def extract_interactions(events: list[ParsedBlobEvent]) -> list[InteractionEvent]:
    result: list[InteractionEvent] = []
    mouse_move_counter = 0

    for ev in events:
        raw = ev.rrweb_event
        if raw.get("type") != _RRWEB_TYPE_INCREMENTAL:
            continue

        data = raw.get("data") if isinstance(raw.get("data"), dict) else {}
        source = data.get("source")
        timestamp = raw.get("timestamp", 0)

        if source == _SOURCE_MOUSE_INTERACTION:
            if data.get("type") not in _CLICK_SUBTYPES:
                continue
            result.append(
                InteractionEvent(
                    timestamp=timestamp,
                    interaction_type="click",
                    window_id=ev.window_id,
                    node_id=data.get("id"),
                    x=data.get("x"),
                    y=data.get("y"),
                )
            )

        elif source == _SOURCE_SCROLL:
            result.append(
                InteractionEvent(
                    timestamp=timestamp,
                    interaction_type="scroll",
                    window_id=ev.window_id,
                    node_id=data.get("id"),
                    scroll_x=data.get("x"),
                    scroll_y=data.get("y"),
                )
            )

        elif source == _SOURCE_INPUT:
            result.append(
                InteractionEvent(
                    timestamp=timestamp,
                    interaction_type="input",
                    window_id=ev.window_id,
                    node_id=data.get("id"),
                    text=data.get("text"),
                )
            )

        elif source == _SOURCE_MOUSE_MOVE:
            mouse_move_counter += 1
            if mouse_move_counter % _MOUSE_MOVE_SAMPLE_RATE != 0:
                continue
            positions = data.get("positions", [])
            if not positions:
                continue
            last = positions[-1] if isinstance(positions[-1], dict) else {}
            result.append(
                InteractionEvent(
                    timestamp=timestamp,
                    interaction_type="mouse_move",
                    window_id=ev.window_id,
                    x=last.get("x"),
                    y=last.get("y"),
                )
            )

    return result
