import uuid

from app.workers.replay_processor import (
    _extract_device_geo,
    _llm_issues_to_issue_dicts,
)


def _base_llm_issue() -> dict:
    return {
        "type": "navigation_confusion",
        "severity": "high",
        "title": "Redirected to wrong page",
        "description": "Unexpected redirect after action",
        "affected_element": "main nav",
        "user_journey": [],
        "technical_details": "details",
        "replay_timestamp_ms": 10_000,
        "grouping_key": "main_nav",
        "page_pattern": "/dashboard",
    }


def test_context_fallback_uses_nearest_when_window_is_empty() -> None:
    issues = _llm_issues_to_issue_dicts(
        [_base_llm_issue()],
        project_id=uuid.uuid4(),
        session_id="s-1",
        embed_url=None,
        embed_token=None,
        blob_events_count=100,
        session_metadata={},
        all_console_entries=[],
        all_network_requests=[
            {"timestamp": 1_080_000, "url": "https://a", "method": "GET", "status": 200},
            {"timestamp": 1_090_000, "url": "https://b", "method": "GET", "status": 200},
        ],
        session_start_ms=1_000_000,
    )

    tech = issues[0]["technical_details"]
    assert tech["context_filter_mode"] == "nearest"
    assert len(tech["network_requests"]) == 2
    assert tech["console_logs"] == []


def test_context_fallback_uses_before_bug_when_nearest_is_too_far() -> None:
    issues = _llm_issues_to_issue_dicts(
        [_base_llm_issue()],
        project_id=uuid.uuid4(),
        session_id="s-2",
        embed_url=None,
        embed_token=None,
        blob_events_count=100,
        session_metadata={},
        all_console_entries=[],
        all_network_requests=[
            {"timestamp": 700_000, "url": "https://before", "method": "GET", "status": 200},
            {"timestamp": 1_400_000, "url": "https://after", "method": "GET", "status": 200},
        ],
        session_start_ms=1_000_000,
    )

    tech = issues[0]["technical_details"]
    assert tech["context_filter_mode"] == "before_bug"
    assert [req["timestamp"] for req in tech["network_requests"]] == [700_000]


def test_empty_sources_keep_explicit_context_arrays() -> None:
    issues = _llm_issues_to_issue_dicts(
        [_base_llm_issue()],
        project_id=uuid.uuid4(),
        session_id="s-3",
        embed_url=None,
        embed_token=None,
        blob_events_count=5,
        session_metadata={},
        all_console_entries=None,
        all_network_requests=None,
        session_start_ms=1_000_000,
    )

    tech = issues[0]["technical_details"]
    assert tech["console_logs"] == []
    assert tech["network_requests"] == []
    assert tech["context_filter_mode"] == "window"


def test_extract_device_geo_uses_pageview_and_alias_keys() -> None:
    events = [
        {
            "event": "$autocapture",
            "properties": {
                "$browser": "Safari",
            },
        },
        {
            "event": "$pageview",
            "properties": {
                "$browser_name": "Chrome",
                "$os_name": "Windows",
                "$geoip_country_code": "AR",
            },
        },
        {
            "event": "$autocapture",
            "properties": {
                "$geoip_city_name": "Buenos Aires",
            },
        },
    ]

    resolved, source = _extract_device_geo(events)
    assert resolved["$browser"] == "Chrome"
    assert resolved["$os"] == "Windows"
    assert resolved["$geoip_country_name"] == "AR"
    assert resolved["$geoip_city_name"] == "Buenos Aires"
    assert source["$browser"] == "$browser_name"
    assert source["$os"] == "$os_name"
    assert source["$geoip_country_name"] == "$geoip_country_code"
    assert source["$geoip_city_name"] == "$geoip_city_name"
