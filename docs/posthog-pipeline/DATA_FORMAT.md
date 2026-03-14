# PostHog Session Replay Data Format (Implemented)

This file documents the data contracts used by the current Phase 0/1 retrieval code.

## 1) Session Discovery Models

From `backend/src/posthog_pipeline/client/types.py` and `ingestion/session_discovery.py`.

```python
class SessionRecordingMetadata(BaseModel):
    id: str
    distinct_id: Optional[str] = None
    recording_duration: float = 0.0
    active_seconds: Optional[float] = None
    inactive_seconds: Optional[float] = None
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    click_count: int = 0
    keypress_count: int = 0
    mouse_activity_count: int = 0
    console_log_count: int = 0
    console_warn_count: int = 0
    console_error_count: int = 0
    start_url: Optional[str] = None
    activity_score: Optional[float] = None
    snapshot_source: Optional[str] = None
    ongoing: bool = False
    person: Optional[Person] = None
```

Trigger context model:

```python
class DiscoveryTriggerMode(StrEnum):
    MANUAL_UI = "manual_ui"
    CRON_BATCH = "cron_batch"
    EVENT_TRIGGERED = "event_triggered"
    ON_DEMAND_SELECTION = "on_demand_selection"

@dataclass(slots=True)
class SessionDiscoveryContext:
    trigger_mode: DiscoveryTriggerMode
    session_limit: int
    date_from: Optional[str] = None
    date_to: Optional[str] = None
    selected_session_ids: Optional[list[str]] = None
    min_completed_age_hours: int = 24
```

Current discovery constraints:
- `ongoing == false`
- `end_time` is present
- older than `min_completed_age_hours` (default 24h)

No prioritization/ranking is applied yet.

---

## 2) Blob Ingestion Format

Phase 1 fetches Snappy-compressed `blob_v2` payloads.

After decompression, each line is JSON:
```
[windowId, rrwebEvent]
```

Example lines:
```
["window-abc-123", {"type":4,"data":{"href":"https://app.example.com","width":1920,"height":1080},"timestamp":1715000000000}]
["window-abc-123", {"type":2,"data":{"node":{"id":1,"type":0}},"timestamp":1715000000100}]
["window-abc-123", {"type":3,"data":{"source":0,"adds":[],"removes":[],"texts":[],"attributes":[]},"timestamp":1715000001234}]
```

Parsed model in code:

```python
class ParsedBlobEvent(BaseModel):
    window_id: str
    rrweb_event: dict[str, Any]
```

Implementation details:
- blob payloads are parsed line-by-line using `orjson`
- malformed lines are skipped
- events are sorted by `rrweb_event["timestamp"]` when available

---

## 3) HogQL Event Query Format

Complementary query events are fetched per session and normalized to:

```python
class SessionQueryEvent(BaseModel):
    timestamp: str
    event: str
    distinct_id: Optional[str] = None
    properties: dict[str, Any] = Field(default_factory=dict)
```

Runtime normalizer output (used by analyzer):

```python
{
  "timestamp": "<iso-or-db-ts>",
  "event": "$pageview",
  "distinct_id": "user-123",
  "properties": {...}
}
```

---

## 4) Analyzer Adapter Format (Current Bridge)

The existing analyzer expects an event list shaped like PostHog events (`event` + `properties`).

Adapter behavior in `ingestion/orchestrator.py`:
1. Fetch query events (`events_fetcher`) and blob events (`blob_ingester`) in parallel.
2. Prefer query events as primary analyzer input.
3. If query events are missing, fallback to rrweb-derived events.
4. When both exist, append a small rrweb meta sample for URL context.

rrweb -> analyzer fallback mapping currently implemented:
- rrweb `type=4` (Meta) with `data.href` becomes:

```python
{
  "timestamp": rrweb_timestamp,
  "event": "$pageview",
  "properties": {
    "$current_url": href,
    "$window_id": window_id,
    "$source": "rrweb_meta"
  }
}
```

---

## 5) Fields Preserved for Future Prioritization

These discovery metadata fields are intentionally preserved now, even though no ranking is applied yet:
- `console_error_count`
- `click_count`
- `recording_duration`
- `start_url`
- `activity_score`

This supports future prioritization strategies without changing ingestion contracts.