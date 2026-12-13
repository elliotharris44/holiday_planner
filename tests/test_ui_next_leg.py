from datetime import date

import pytest

from src.ui.next_leg import build_next_leg_search, build_return_leg_search


def test_build_next_leg_search_uses_exact_date():
    parameters = build_next_leg_search(
        "zag",
        "ist",
        date(2027, 7, 26),
        passengers=5,
        cabin="economy",
        maximum_stops="one_stop_or_fewer",
    )

    assert parameters["departure_id"] == "ZAG"
    assert parameters["arrival_id"] == "IST"
    assert parameters["outbound_date"] == "2027-07-26"
    assert parameters["adults"] == 5
    assert parameters["stops"] == 2


def test_build_next_leg_search_rejects_invalid_route():
    with pytest.raises(ValueError, match="different"):
        build_next_leg_search(
            "ZAG",
            "ZAG",
            date(2027, 7, 26),
            passengers=5,
        )


def test_build_return_leg_search_uses_final_origin_and_date():
    parameters = build_return_leg_search(
        origin_destination="IST",
        return_destination="LHR",
        return_date=date(2027, 7, 30),
        passengers=5,
        cabin="economy",
        maximum_stops="one_stop_or_fewer",
    )

    assert parameters["departure_id"] == "IST"
    assert parameters["arrival_id"] == "LHR"
    assert parameters["outbound_date"] == "2027-07-30"
