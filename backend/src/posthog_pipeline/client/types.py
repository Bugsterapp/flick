from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


class Person(BaseModel):
    id: Optional[int] = None
    name: Optional[str] = None
    distinct_ids: Optional[str | list[str]] = None
    uuid: Optional[str] = None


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
    ongoing: Optional[bool] = False
    person: Optional[Person] = None


class RecordingsListResponse(BaseModel):
    count: int = 0
    next: Optional[str] = None
    previous: Optional[str] = None
    results: list[SessionRecordingMetadata] = Field(default_factory=list)


class BlobSource(BaseModel):
    source: str
    start_timestamp: Optional[str] = None
    end_timestamp: Optional[str] = None
    blob_key: str


class SnapshotSourcesResponse(BaseModel):
    sources: list[BlobSource] = Field(default_factory=list)


class PersonPropertyFilter(BaseModel):
    key: str
    value: str


class SessionDiscoveryFilters(BaseModel):
    person_distinct_id: Optional[str] = None
    visited_url: Optional[str] = None
    min_duration_seconds: Optional[int] = None
    has_console_errors: Optional[bool] = None
    custom_event: Optional[str] = None
    person_property_filters: Optional[list[PersonPropertyFilter]] = None

    def is_empty(self) -> bool:
        return not any([
            self.person_distinct_id,
            self.visited_url,
            self.min_duration_seconds,
            self.has_console_errors,
            self.custom_event,
            self.person_property_filters,
        ])


class SessionQueryEvent(BaseModel):
    timestamp: str
    event: str
    distinct_id: Optional[str] = None
    properties: dict[str, Any] = Field(default_factory=dict)
