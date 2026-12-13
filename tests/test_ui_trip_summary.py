from datetime import date

from src.ui.trip_summary import build_trip_summary


def test_trip_summary_keeps_ground_costs_unknown():
    draft = {
        "origin_airport": "LHR",
        "departure_date": date(2027, 7, 23),
        "passengers": 5,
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

    summary = build_trip_summary(
        draft,
        first_leg,
        None,
        {
            "SFO->PHX": "unpriced",
        },
        {
            "SFO->PHX": {
                "distance_km": 1014.2,
                "duration_minutes": 650.0,
                "provider": "FOSSGIS public OSRM prototype",
            }
        },
    )

    assert summary["flight_total"] == "4716.00"
    assert summary["per_person_flight_total"] == "943.20"
    assert summary["ground_cost_included"] is False
    assert summary["transfers"][0]["cost_status"] == "unknown"


def test_trip_summary_handles_no_selected_flights():
    draft = {
        "origin_airport": "LHR",
        "departure_date": date(2027, 7, 23),
        "passengers": 5,
        "destinations": [],
    }

    summary = build_trip_summary(draft, None, None, {}, {})

    assert summary["flight_total"] == "0"
    assert summary["booking_verification_required"] is False


def test_trip_summary_includes_selected_return_leg():
    draft = {
        "origin_airport": "LHR",
        "departure_date": date(2027, 7, 23),
        "passengers": 5,
        "destinations": [],
    }
    return_leg = {
        "origin": "IST",
        "destination": "LHR",
        "departure_date": "2027-07-30",
        "price": "1200.00",
        "currency": "GBP",
    }

    summary = build_trip_summary(
        draft,
        None,
        None,
        {},
        {},
        return_leg,
    )

    assert summary["flight_total"] == "1200.00"
    assert summary["flight_legs"][0]["segment"] == "return_leg"
