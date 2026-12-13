def initialize_request_usage(session_state) -> None:
    defaults = {
        "serpapi_session_requests": 0,
        "serpapi_cache_hits": 0,
        "serpapi_failed_requests": 0,
        "serpapi_api_key": "",
        "request_limit": 250,
        "duffel_test_requests": 0,
        "selected_first_leg": None,
        "selected_next_leg": None,
        "flexible_date_results": [],
        "next_leg_offers": [],
        "surface_transfer_decisions": {},
        "surface_transfer_results": {},
        "selected_return_leg": None,
        "return_leg_offers": [],
        "return_leg_offers": [],
    }
    for key, value in defaults.items():
        if key not in session_state:
            session_state[key] = value


def record_app_request(
    session_state,
    *,
    cache_hit: bool = False,
    failed: bool = False,
) -> None:
    initialize_request_usage(session_state)
    if cache_hit:
        session_state["serpapi_cache_hits"] += 1
    elif failed:
        session_state["serpapi_failed_requests"] += 1
    else:
        session_state["serpapi_session_requests"] += 1


def record_duffel_test_request(session_state) -> None:
    initialize_request_usage(session_state)
    session_state["duffel_test_requests"] += 1


def initialize_holiday_draft(session_state, earliest_departure) -> None:
    if "holiday_draft" not in session_state:
        session_state["holiday_draft"] = {
            "origin_airport": "LHR",
            "departure_date": earliest_departure,
            "passengers": 5,
            "cabin": "economy",
            "maximum_stops": "one_stop_or_fewer",
            "destinations": [
                {
                    "airport": "ZAG",
                    "nights": 3,
                }
            ],
        }
