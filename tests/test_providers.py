import pytest
from datetime import datetime, timezone
from pathlib import Path
import json

from src.models.flight import FlightOffer
from src.providers import (
    FlightProviderConfigurationError,
    FlightProviderMode,
    FlightProviderName,
    get_flight_provider,
)
from src.optimisation.ranking import RankingError, rank_complete_itineraries
from config.trip_config import TRIP_CONFIG, validate_trip_config
from src.optimisation.itinerary_builder import build_holiday_schedules


def test_default_provider_is_duffel_test_mode():
    provider = get_flight_provider(
        "duffel",
        duffel_client=object(),
    )

    assert provider.name == FlightProviderName.DUFFEL
    assert provider.mode == FlightProviderMode.TEST


def test_serpapi_is_prepared_but_not_enabled():
    with pytest.raises(
        FlightProviderConfigurationError,
        match="explicit confirmation",
    ):
        get_flight_provider(
            "serpapi",
            serpapi_client=object(),
            serpapi_search_confirmed=False,
        )


def test_unknown_provider_is_rejected():
    with pytest.raises(
        FlightProviderConfigurationError,
        match="duffel.*serpapi",
    ):
        get_flight_provider("unknown")


def test_duffel_offer_carries_explicit_provider_provenance():
    offer = FlightOffer.from_duffel(
        {
            "id": "test-offer",
            "total_amount": "100.00",
            "total_currency": "GBP",
            "expires_at": "2027-07-01T00:00:00Z",
            "slices": [
                {
                    "origin": {"iata_code": "LHR"},
                    "destination": {"iata_code": "SFO"},
                    "segments": [
                        {
                            "origin": {"iata_code": "LHR"},
                            "destination": {"iata_code": "SFO"},
                            "marketing_carrier": {"name": "Test"},
                            "operating_carrier": {"name": "Test"},
                            "marketing_carrier_flight_number": "123",
                            "departing_at": "2027-07-05T10:00:00Z",
                            "arriving_at": "2027-07-05T20:00:00Z",
                        }
                    ],
                }
            ],
        },
        passenger_count=5,
    )

    assert offer.provider == "Duffel"
    assert offer.provider_mode == "test"
    assert offer.raw_result_id == "test-offer"
    assert offer.separate_booking is False


def test_serpapi_results_can_be_ranked_without_duffel_expiry(tmp_path):
    custom = json.loads(json.dumps(TRIP_CONFIG))
    custom["origin_airports"] = ["LHR"]
    custom["destinations"]["southwest_usa"]["airports"] = ["SFO"]
    custom["destinations"]["southwest_usa"]["arrival_airports"] = ["SFO"]
    custom["destinations"]["southwest_usa"]["departure_airports"] = ["SFO"]
    custom["destinations"]["southwest_usa"]["permitted_airport_transfers"] = []
    custom["destinations"]["mexico"]["airports"] = ["MEX"]
    custom["route_orders"] = [["southwest_usa", "mexico"]]
    custom["date_window"]["latest_return"] = "2027-07-26"
    config = validate_trip_config(custom)
    schedule = next(
        item
        for item in build_holiday_schedules(config)
        if item.departure_date.isoformat() == "2027-07-05"
    )

    searches = []
    for leg in schedule.flight_legs:
        searches.append(
            {
                "origin": leg.origin,
                "destination": leg.destination,
                "departure_date": leg.departure_date.isoformat(),
                "offers": [
                    {
                        "id": f"{leg.origin}-{leg.destination}",
                        "total_amount": "100.00",
                        "currency": "GBP",
                        "passenger_count": 5,
                        "expires_at": None,
                        "separate_booking": None,
                        "booking_url": "https://example.com/verify",
                        "segments": [
                            {
                                "origin": leg.origin,
                                "destination": leg.destination,
                                "departure": f"{leg.departure_date.isoformat()}T10:00:00Z",
                            }
                        ],
                    }
                ],
            }
        )

    results_file = tmp_path / "serpapi.json"
    results_file.write_text(
        json.dumps(
            {
                "data_source": "SerpApi",
                "mode": "live_comparison",
                "searched_at": "2026-12-13T12:00:00Z",
                "search_parameters": {"passengers": 5},
                "searches": searches,
            }
        ),
        encoding="utf-8",
    )

    ranked = rank_complete_itineraries(
        [schedule],
        results_file,
        expected_passengers=5,
        as_of=datetime(2026, 12, 13, tzinfo=timezone.utc),
    )

    assert len(ranked) == 1
    assert ranked[0].provider == "SerpApi"
    assert ranked[0].provider_mode == "live_comparison"
    assert ranked[0].booking_verification_required
