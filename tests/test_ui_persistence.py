from datetime import date

from src.ui.persistence import (
    list_saved_holiday_drafts,
    load_holiday_draft,
    save_holiday_draft,
)


def test_saved_holiday_draft_round_trips_dates(tmp_path):
    draft = {
        "origin_airport": "LHR",
        "departure_date": date(2027, 7, 23),
        "passengers": 5,
        "cabin": "economy",
        "maximum_stops": "one_stop_or_fewer",
        "destinations": [
            {
                "airport": "ZAG",
                "arrival_date": date(2027, 7, 23),
                "nights": 3,
                "departure_date": date(2027, 7, 26),
            }
        ],
    }
    first_leg = {
        "origin": "LHR",
        "destination": "ZAG",
        "departure_date": "2027-07-23",
        "price": "4716.00",
        "currency": "GBP",
    }

    path = save_holiday_draft(
        tmp_path,
        draft,
        first_leg,
        None,
        {"ZAG->IST": "unpriced"},
        {},
    )
    restored = load_holiday_draft(path)

    assert restored["draft"]["departure_date"] == date(2027, 7, 23)
    assert restored["draft"]["destinations"][0]["arrival_date"] == date(2027, 7, 23)
    assert restored["selected_first_leg"]["destination"] == "ZAG"
    assert restored["transfer_decisions"]["ZAG->IST"] == "unpriced"
    assert list_saved_holiday_drafts(tmp_path) == [path]
