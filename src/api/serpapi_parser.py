from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from src.models.flight import (
    FlightJourneySlice,
    FlightOffer,
    FlightSegment,
    Layover,
)


def _airport_id(item: dict[str, Any], key: str) -> str | None:
    airport = item.get(key)
    if not isinstance(airport, dict):
        return None
    value = airport.get("id")
    return value if isinstance(value, str) and len(value) == 3 else None


def parse_serpapi_itineraries(
    payload: dict[str, Any],
    passenger_count: int,
    currency: str = "GBP",
    cache_status: str = "network",
    searched_at: str | None = None,
) -> tuple[FlightOffer, ...]:
    offers: list[FlightOffer] = []
    if not isinstance(payload, dict):
        return tuple()

    for result_list_name in ("best_flights", "other_flights"):
        result_list = payload.get(result_list_name)
        if not isinstance(result_list, list):
            continue
        for itinerary in result_list:
            if not isinstance(itinerary, dict):
                continue
            raw_segments = itinerary.get("flights")
            if not isinstance(raw_segments, list) or not raw_segments:
                continue

            segments: list[FlightSegment] = []
            for segment in raw_segments:
                if not isinstance(segment, dict):
                    continue
                departure_airport = segment.get("departure_airport")
                arrival_airport = segment.get("arrival_airport")
                segments.append(
                    FlightSegment(
                        origin=(
                            departure_airport.get("id")
                            if isinstance(departure_airport, dict)
                            else None
                        ),
                        destination=(
                            arrival_airport.get("id")
                            if isinstance(arrival_airport, dict)
                            else None
                        ),
                        departure=(
                            segment.get("departure_time")
                            if isinstance(segment.get("departure_time"), str)
                            else (
                                departure_airport.get("time")
                                if isinstance(departure_airport, dict)
                                and isinstance(departure_airport.get("time"), str)
                                else None
                            )
                        ),
                        arrival=(
                            segment.get("arrival_time")
                            if isinstance(segment.get("arrival_time"), str)
                            else (
                                arrival_airport.get("time")
                                if isinstance(arrival_airport, dict)
                                and isinstance(arrival_airport.get("time"), str)
                                else None
                            )
                        ),
                        marketing_carrier=(
                            segment.get("airline")
                            if isinstance(segment.get("airline"), str)
                            else None
                        ),
                        operating_carrier=(
                            segment.get("airline")
                            if isinstance(segment.get("airline"), str)
                            else None
                        ),
                        flight_number=(
                            segment.get("flight_number")
                            if isinstance(segment.get("flight_number"), str)
                            else None
                        ),
                        duration_minutes=(
                            int(segment["duration"])
                            if isinstance(segment.get("duration"), (int, float))
                            else None
                        ),
                    )
                )
            if not segments:
                continue

            price = itinerary.get("price")
            try:
                total_amount = Decimal(str(price))
            except (InvalidOperation, ValueError):
                continue

            booking_token = itinerary.get("booking_token")
            result_id = booking_token if isinstance(booking_token, str) else None
            booking_url = itinerary.get("booking_url")
            if not isinstance(booking_url, str) or not booking_url.strip():
                search_meta = payload.get("search_metadata")
                if isinstance(search_meta, dict):
                    booking_url = search_meta.get("google_flights_url")
            if not isinstance(booking_url, str) or not booking_url.strip():
                booking_url = None

            origin = segments[0].origin
            destination = segments[-1].destination
            layovers: list[Layover] = []
            raw_layovers = itinerary.get("layovers")
            if isinstance(raw_layovers, list):
                for raw_layover in raw_layovers:
                    if not isinstance(raw_layover, dict):
                        continue
                    airport = raw_layover.get("id")
                    duration = raw_layover.get("duration")
                    if isinstance(airport, str) and isinstance(duration, (int, float)):
                        layovers.append(
                            Layover(
                                airport=airport,
                                duration_minutes=int(duration),
                                overnight=bool(raw_layover.get("overnight", False)),
                            )
                        )
            total_duration = itinerary.get("total_duration")
            offers.append(
                FlightOffer(
                    offer_id=result_id or f"serpapi-{len(offers) + 1}",
                    total_amount=total_amount,
                    currency=currency,
                    expires_at=None,
                    passenger_count=passenger_count,
                    journey_slices=(
                        FlightJourneySlice(
                            origin=origin,
                            destination=destination,
                            segments=tuple(segments),
                        ),
                    ),
                    provider="SerpApi",
                    provider_mode="live_comparison",
                    searched_at=searched_at,
                    raw_result_id=result_id,
                    separate_booking=None,
                    booking_url=booking_url,
                    total_duration_minutes=(
                        int(total_duration)
                        if isinstance(total_duration, (int, float))
                        else None
                    ),
                    layovers=tuple(layovers),
                )
            )
    return tuple(offers)
