import uuid

from app.workers.replay_processor import (
    _compute_fingerprint,
    _derive_grouping_key,
    _extract_device_geo,
    _llm_issues_to_issue_dicts,
)


def _base_llm_issue() -> dict:
    return {
        "type": "ux_confusion",
        "severity": "warning",
        "title": "Redirected to wrong page",
        "description": "Unexpected redirect after action",
        "affected_element": "main nav",
        "user_journey": [],
        "technical_details": "details",
        "replay_timestamp_ms": 10_000,
        "grouping_key": "ux_confusion::main-nav::ping-pong-nav",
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


# ── Grouping / fingerprint tests ──


def test_same_grouping_key_different_pages_produce_same_fingerprint() -> None:
    fp1 = _compute_fingerprint("broken_flow", "broken_flow::POST /api/checkout::500", "/checkout")
    fp2 = _compute_fingerprint("broken_flow", "broken_flow::POST /api/checkout::500", "/cart")
    assert fp1 == fp2


def test_same_element_different_qualifier_produce_same_fingerprint() -> None:
    """Different qualifiers (symptoms) of the same broken element should group together."""
    fp1 = _compute_fingerprint("broken_flow", "broken_flow::POST /api/checkout::500", "/checkout")
    fp2 = _compute_fingerprint("broken_flow", "broken_flow::POST /api/checkout::no-response", "/checkout")
    assert fp1 == fp2


def test_different_elements_produce_different_fingerprints() -> None:
    fp1 = _compute_fingerprint("broken_flow", "broken_flow::POST /api/checkout::500", "/checkout")
    fp2 = _compute_fingerprint("broken_flow", "broken_flow::GET /api/dashboard::500", "/checkout")
    assert fp1 != fp2


def test_legacy_grouping_key_gets_type_prefix() -> None:
    fp = _compute_fingerprint("broken_flow", "checkout_submit", "/checkout")
    # Legacy key without :: gets type prepended
    assert fp == _compute_fingerprint("broken_flow", "checkout_submit", "/other-page")
    # Legacy and structured keys for the same element converge
    fp_structured = _compute_fingerprint("broken_flow", "broken_flow::checkout_submit::unspecified", "")
    assert fp == fp_structured


def test_derive_grouping_key_produces_structured_format() -> None:
    key = _derive_grouping_key("broken_flow", "Submit button on checkout form")
    assert key.startswith("broken_flow::")
    assert "::unspecified" in key
    assert "::" in key
    # Should not contain noise words
    assert "the" not in key.split("::")[1]


def test_derive_grouping_key_handles_empty_element() -> None:
    key = _derive_grouping_key("ux_confusion", "   ")
    assert key == "ux_confusion::unknown-element::unspecified"


def test_page_pattern_stored_in_technical_details() -> None:
    issues = _llm_issues_to_issue_dicts(
        [_base_llm_issue()],
        project_id=uuid.uuid4(),
        session_id="s-pg",
        embed_url=None,
        embed_token=None,
        blob_events_count=10,
        session_metadata={},
        all_console_entries=None,
        all_network_requests=None,
        session_start_ms=1_000_000,
    )
    tech = issues[0]["technical_details"]
    assert tech["page_pattern"] == "/dashboard"


def test_grouping_key_stored_in_technical_details() -> None:
    issues = _llm_issues_to_issue_dicts(
        [_base_llm_issue()],
        project_id=uuid.uuid4(),
        session_id="s-gk",
        embed_url=None,
        embed_token=None,
        blob_events_count=10,
        session_metadata={},
        all_console_entries=None,
        all_network_requests=None,
        session_start_ms=1_000_000,
    )
    tech = issues[0]["technical_details"]
    assert "grouping_key" in tech
    assert "::" in tech["grouping_key"]


def test_grouping_key_element_normalized_from_affected_element() -> None:
    """LLM element_identifier is replaced by normalized affected_element."""
    issue1 = _base_llm_issue()
    issue1["grouping_key"] = "broken_flow::replay-embed::load-failure"
    issue1["affected_element"] = "Session replay video player"

    issue2 = _base_llm_issue()
    issue2["grouping_key"] = "broken_flow::replay-player::load-timeout"
    issue2["affected_element"] = "Session replay video player"

    pid = uuid.uuid4()
    kwargs = dict(
        project_id=pid,
        session_id="s-norm",
        embed_url=None,
        embed_token=None,
        blob_events_count=10,
        session_metadata={},
        all_console_entries=None,
        all_network_requests=None,
        session_start_ms=1_000_000,
    )
    r1 = _llm_issues_to_issue_dicts([issue1], **kwargs)
    r2 = _llm_issues_to_issue_dicts([issue2], **kwargs)
    # Same affected_element → same fingerprint, regardless of LLM element or qualifier
    assert r1[0]["fingerprint"] == r2[0]["fingerprint"]
