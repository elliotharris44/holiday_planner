from src.ui.session import (
    initialize_holiday_draft,
    initialize_request_usage,
    record_app_request,
)
from datetime import date


class SessionState(dict):
    pass


def test_request_usage_initializes_defaults():
    state = SessionState()

    initialize_request_usage(state)

    assert state["serpapi_session_requests"] == 0
    assert state["serpapi_cache_hits"] == 0
    assert state["serpapi_failed_requests"] == 0
    assert state["serpapi_api_key"] == ""


def test_network_cache_and_failure_requests_are_counted_separately():
    state = SessionState()

    record_app_request(state)
    record_app_request(state, cache_hit=True)
    record_app_request(state, failed=True)

    assert state["serpapi_session_requests"] == 1
    assert state["serpapi_cache_hits"] == 1
    assert state["serpapi_failed_requests"] == 1


def test_holiday_draft_initializes_with_first_destination():
    state = SessionState()

    initialize_holiday_draft(state, date(2027, 7, 23))

    draft = state["holiday_draft"]
    assert draft["origin_airport"] == "LHR"
    assert draft["departure_date"] == date(2027, 7, 23)
    assert draft["destinations"][0]["airport"] == "ZAG"


def test_next_leg_state_initializes_empty():
    state = SessionState()

    initialize_request_usage(state)

    assert state["selected_next_leg"] is None
    assert state["next_leg_offers"] == []
