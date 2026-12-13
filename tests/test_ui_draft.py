from datetime import date

from src.ui.draft import suggested_next_destination, validate_holiday_draft
from src.ui.draft import AGGREGATE_LOCATIONS, expand_location_id


def test_validates_destinations_and_return_date():
    draft = {
        "origin_airport": "lhr",
        "departure_date": date(2027, 7, 23),
        "passengers": 5,
        "cabin": "economy",
        "maximum_stops": "one_stop_or_fewer",
        "destinations": [
            {
                "airport": "zag",
                "arrival_date": date(2027, 7, 23),
                "nights": 3,
            },
            {
                "airport": "ist",
                "arrival_date": date(2027, 7, 26),
                "nights": 4,
            },
        ],
    }

    validated = validate_holiday_draft(draft)

    assert validated["origin_airport"] == "LHR"
    assert validated["destinations"][0]["departure_date"] == date(2027, 7, 26)
    assert validated["return_date"] == date(2027, 7, 30)


def test_arrival_dates_are_derived_and_zero_night_stays_are_allowed():
    draft = {
        "origin_airport": "LHR",
        "departure_date": date(2027, 7, 23),
        "passengers": 1,
        "destinations": [
            {"airport": "ZAG", "nights": 0},
            {"airport": "IST", "nights": 2},
        ],
    }

    validated = validate_holiday_draft(draft)

    assert validated["destinations"][0]["arrival_date"] == date(2027, 7, 23)
    assert validated["destinations"][0]["departure_date"] == date(2027, 7, 23)
    assert validated["destinations"][1]["arrival_date"] == date(2027, 7, 23)
    assert validated["destinations"][1]["departure_date"] == date(2027, 7, 25)
    assert validated["return_date"] == date(2027, 7, 25)


def test_ignores_legacy_arrival_dates_and_derives_them_from_stays():
    draft = {
        "origin_airport": "LHR",
        "departure_date": date(2027, 7, 23),
        "passengers": 5,
        "destinations": [
            {
                "airport": "ZAG",
                "nights": 5,
            },
            {
                "airport": "IST",
                "arrival_date": date(2027, 7, 25),
                "nights": 2,
            },
        ],
    }

    validated = validate_holiday_draft(draft)

    assert validated["destinations"][0]["arrival_date"] == date(2027, 7, 23)
    assert validated["destinations"][1]["arrival_date"] == date(2027, 7, 28)


def test_suggested_next_destination_uses_last_departure_date():
    draft = {
        "origin_airport": "LHR",
        "departure_date": date(2027, 7, 23),
        "passengers": 5,
        "destinations": [
            {
                "airport": "ZAG",
                "arrival_date": date(2027, 7, 23),
                "nights": 3,
            }
        ],
    }

    airport, next_date = suggested_next_destination(draft)

    assert airport == "ZAG"
    assert next_date == date(2027, 7, 26)


def test_location_aggregates_expand_to_supported_airport_codes():
    assert expand_location_id("London") == "LHR,LGW,LCY,STN,LTN,SEN"
    assert expand_location_id("New York") == "JFK,LGA,EWR"
    assert expand_location_id("LHR") == "LHR"
