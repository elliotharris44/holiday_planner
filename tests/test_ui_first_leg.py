from datetime import date

from src.ui.first_leg import build_first_leg_search, compact_offer_rows, rank_offers
from types import SimpleNamespace
from decimal import Decimal


def test_build_first_leg_search_uses_validated_draft():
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

    parameters = build_first_leg_search(draft)

    assert parameters == {
        "departure_id": "LHR",
        "arrival_id": "ZAG",
        "outbound_date": "2027-07-23",
        "adults": 5,
        "travel_class": 1,
        "type": 2,
        "gl": "uk",
        "hl": "en",
        "currency": "GBP",
        "stops": 2,
    }


def test_offers_rank_by_price_per_person_then_duration_then_stops():
    expensive = SimpleNamespace(
        passenger_count=2,
        total_amount=Decimal("300"),
        total_duration_minutes=600,
        connection_count=1,
        offer_id="expensive",
    )
    cheap = SimpleNamespace(
        passenger_count=2,
        total_amount=Decimal("200"),
        total_duration_minutes=700,
        connection_count=2,
        offer_id="cheap",
    )

    assert rank_offers([expensive, cheap])[0].offer_id == "cheap"
