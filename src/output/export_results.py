import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.search.flight_search import FlightSearchResult


def _offer_to_dict(offer) -> dict[str, Any]:
    return {
        "id": offer.offer_id,
        "total_amount": str(offer.total_amount),
        "currency": offer.currency,
        "passenger_count": offer.passenger_count,
        "price_per_passenger": str(offer.total_amount / offer.passenger_count),
        "expires_at": offer.expires_at,
        "provider": offer.provider,
        "provider_mode": offer.provider_mode,
        "searched_at": offer.searched_at,
        "result_id": offer.raw_result_id,
        "separate_booking": offer.separate_booking,
        "booking_url": offer.booking_url,
        "total_duration_minutes": offer.total_duration_minutes,
        "layovers": [
            {
                "airport": layover.airport,
                "duration_minutes": layover.duration_minutes,
                "overnight": layover.overnight,
            }
            for layover in offer.layovers
        ],
        "connection_count": offer.connection_count,
        "intentional_stopovers": [
            {
                "airport": stopover.airport,
                "inbound_slice_index": stopover.inbound_slice_index,
                "outbound_slice_index": stopover.outbound_slice_index,
                "arrival_at": stopover.arrival_at,
                "departure_at": stopover.departure_at,
                "duration_hours": stopover.duration_hours,
                "within_configured_duration": stopover.within_configured_duration,
            }
            for stopover in offer.intentional_stopovers
        ],
        "journey_slices": [
            {
                "origin": journey_slice.origin,
                "destination": journey_slice.destination,
                "segments": [
                    {
                        "origin": segment.origin,
                        "destination": segment.destination,
                        "departure": segment.departure,
                        "arrival": segment.arrival,
                        "marketing_carrier": segment.marketing_carrier,
                        "operating_carrier": segment.operating_carrier,
                        "flight_number": segment.flight_number,
                        "departure_time_zone": segment.departure_time_zone,
                        "arrival_time_zone": segment.arrival_time_zone,
                    }
                    for segment in journey_slice.segments
                ],
            }
            for journey_slice in offer.journey_slices
        ],
        "segments": [
            {
                "origin": segment.origin,
                "destination": segment.destination,
                "departure": segment.departure,
                "arrival": segment.arrival,
                "marketing_carrier": segment.marketing_carrier,
                "operating_carrier": segment.operating_carrier,
                "flight_number": segment.flight_number,
                "departure_time_zone": segment.departure_time_zone,
                "arrival_time_zone": segment.arrival_time_zone,
            }
            for segment in offer.segments
        ],
    }


def save_search_results(
    results: list[FlightSearchResult],
    output_directory: Path,
    *,
    passengers: int,
    cabin: str,
    maximum_connections: int,
) -> Path:
    searched_at = datetime.now(timezone.utc)
    payload = {
        "searched_at": searched_at.isoformat(),
        "data_source": "Duffel",
        "mode": "test",
        "prices_are_live_fares": False,
        "search_parameters": {
            "passengers": passengers,
            "passenger_type": "adult",
            "cabin": cabin,
            "maximum_connections": maximum_connections,
        },
        "searches": [
            {
                "origin": result.query.origin,
                "destination": result.query.destination,
                "departure_date": result.query.departure_date.isoformat(),
                "offer_request_id": result.offer_request_id,
                "offers": [_offer_to_dict(offer) for offer in result.offers],
            }
            for result in results
        ],
    }

    output_directory.mkdir(parents=True, exist_ok=True)
    timestamp = searched_at.strftime("%Y%m%dT%H%M%SZ")
    output_path = output_directory / f"search_{timestamp}.json"
    suffix = 1
    while output_path.exists():
        output_path = output_directory / f"search_{timestamp}_{suffix}.json"
        suffix += 1
    output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return output_path


def save_multi_city_search_result(
    offer_request_id: str,
    slices: list[dict[str, str]],
    offers: list,
    output_directory: Path,
    *,
    passengers: int,
    cabin: str,
    maximum_connections: int,
) -> Path:
    searched_at = datetime.now(timezone.utc)
    payload = {
        "searched_at": searched_at.isoformat(),
        "data_source": "Duffel",
        "mode": "test",
        "prices_are_live_fares": False,
        "search_parameters": {
            "passengers": passengers,
            "passenger_type": "adult",
            "cabin": cabin,
            "maximum_connections_per_slice": maximum_connections,
        },
        "offer_request_id": offer_request_id,
        "slices": slices,
        "offers": [_offer_to_dict(offer) for offer in offers],
    }
    output_directory.mkdir(parents=True, exist_ok=True)
    timestamp = searched_at.strftime("%Y%m%dT%H%M%SZ")
    output_path = output_directory / f"multi_city_{timestamp}.json"
    suffix = 1
    while output_path.exists():
        output_path = output_directory / f"multi_city_{timestamp}_{suffix}.json"
        suffix += 1
    output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return output_path


def save_serpapi_search_results(
    searches: list[tuple[str, str, str, list]],
    output_directory: Path,
    *,
    passengers: int,
    cabin: str,
    maximum_connections: int,
) -> Path:
    searched_at = datetime.now(timezone.utc)
    payload = {
        "searched_at": searched_at.isoformat(),
        "data_source": "SerpApi",
        "mode": "live_comparison",
        "prices_are_live_fares": False,
        "booking_verification_required": True,
        "search_parameters": {
            "passengers": passengers,
            "passenger_type": "adult",
            "cabin": cabin,
            "maximum_connections": maximum_connections,
            "currency": "GBP",
            "localisation": "UK",
        },
        "searches": [
            {
                "origin": origin,
                "destination": destination,
                "departure_date": departure_date,
                "offer_request_id": None,
                "offers": [_offer_to_dict(offer) for offer in offers],
            }
            for origin, destination, departure_date, offers in searches
        ],
    }
    output_directory.mkdir(parents=True, exist_ok=True)
    timestamp = searched_at.strftime("%Y%m%dT%H%M%SZ")
    output_path = output_directory / f"serpapi_search_{timestamp}.json"
    suffix = 1
    while output_path.exists():
        output_path = output_directory / f"serpapi_search_{timestamp}_{suffix}.json"
        suffix += 1
    output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return output_path
