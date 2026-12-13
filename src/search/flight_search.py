from datetime import date, timedelta
from dataclasses import dataclass, replace
from typing import Any

from src.api.duffel_client import DuffelClient
from src.models.flight import FlightOffer, IntentionalStopover


class FlightSearchError(RuntimeError):
    pass


@dataclass(frozen=True)
class JourneySliceRequest:
    origin: str
    destination: str
    departure_date: date


MAX_SEARCHES_PER_RUN = 250


@dataclass(frozen=True)
class FlightSearchQuery:
    origin: str
    destination: str
    departure_date: date


@dataclass(frozen=True)
class FlightSearchResult:
    query: FlightSearchQuery
    offer_request_id: str
    offers: tuple[FlightOffer, ...]


def build_one_way_request(
    origin: str,
    destination: str,
    departure_date: date,
    passenger_count: int,
    cabin_class: str = "economy",
    maximum_connections: int = 2,
) -> dict[str, Any]:
    if not origin or len(origin) != 3 or not origin.isalpha():
        raise ValueError("origin must be a three-letter IATA airport code")
    if not destination or len(destination) != 3 or not destination.isalpha():
        raise ValueError("destination must be a three-letter IATA airport code")
    if origin.upper() == destination.upper():
        raise ValueError("origin and destination must be different airports")
    if passenger_count < 1:
        raise ValueError("passenger_count must be at least one")
    if maximum_connections not in range(3):
        raise ValueError("maximum_connections must be between zero and two")

    return {
        "slices": [
            {
                "origin": origin.upper(),
                "destination": destination.upper(),
                "departure_date": departure_date.isoformat(),
            }
        ],
        "passengers": [{"type": "adult"} for _ in range(passenger_count)],
        "cabin_class": cabin_class,
        "max_connections": maximum_connections,
    }


def search_one_way(
    client: DuffelClient,
    origin: str,
    destination: str,
    departure_date: date,
    passenger_count: int,
    cabin_class: str = "economy",
    maximum_connections: int = 2,
) -> tuple[str, list[FlightOffer]]:
    request_data = build_one_way_request(
        origin=origin,
        destination=destination,
        departure_date=departure_date,
        passenger_count=passenger_count,
        cabin_class=cabin_class,
        maximum_connections=maximum_connections,
    )
    response = client.create_offer_request(request_data, return_offers=True)
    return parse_offer_request_response(response, passenger_count)


def build_multi_city_request(
    slices: list[JourneySliceRequest],
    passenger_count: int,
    cabin_class: str = "economy",
    maximum_connections: int = 2,
) -> dict[str, Any]:
    if len(slices) < 2:
        raise ValueError("a multi-city search requires at least two journey slices")
    if passenger_count < 1:
        raise ValueError("passenger_count must be at least one")
    if maximum_connections not in range(3):
        raise ValueError("maximum_connections must be between zero and two")

    request_slices: list[dict[str, str]] = []
    previous_departure: date | None = None
    for journey_slice in slices:
        origin = journey_slice.origin.strip().upper()
        destination = journey_slice.destination.strip().upper()
        if len(origin) != 3 or not origin.isalpha():
            raise ValueError("each origin must be a three-letter IATA airport code")
        if len(destination) != 3 or not destination.isalpha():
            raise ValueError("each destination must be a three-letter IATA airport code")
        if origin == destination:
            raise ValueError("a journey slice origin and destination must differ")
        if previous_departure and journey_slice.departure_date < previous_departure:
            raise ValueError("journey slice dates must be in chronological order")
        previous_departure = journey_slice.departure_date
        request_slices.append(
            {
                "origin": origin,
                "destination": destination,
                "departure_date": journey_slice.departure_date.isoformat(),
            }
        )

    return {
        "slices": request_slices,
        "passengers": [{"type": "adult"} for _ in range(passenger_count)],
        "cabin_class": cabin_class,
        "max_connections": maximum_connections,
    }


def search_multi_city(
    client: DuffelClient,
    slices: list[JourneySliceRequest],
    passenger_count: int,
    cabin_class: str = "economy",
    maximum_connections: int = 2,
    stopover_airports: list[str] | None = None,
    minimum_stopover_days: int = 0,
    maximum_stopover_days: int = 3,
) -> tuple[str, list[FlightOffer]]:
    request_data = build_multi_city_request(
        slices=slices,
        passenger_count=passenger_count,
        cabin_class=cabin_class,
        maximum_connections=maximum_connections,
    )
    selected_stopovers = [airport.upper() for airport in (stopover_airports or [])]
    if any(len(airport) != 3 or not airport.isalpha() for airport in selected_stopovers):
        raise ValueError("each stopover must be a three-letter IATA airport code")
    if len(selected_stopovers) != len(set(selected_stopovers)):
        raise ValueError("stopover airports must not be repeated")
    if minimum_stopover_days < 0 or maximum_stopover_days < minimum_stopover_days:
        raise ValueError("stopover duration bounds are invalid")

    stopover_slice_indexes: dict[str, int] = {}
    for airport in selected_stopovers:
        matching_connections = [
            index
            for index in range(len(slices) - 1)
            if slices[index].destination.upper() == airport
            and slices[index + 1].origin.upper() == airport
        ]
        if len(matching_connections) != 1:
            raise ValueError(
                f"Stopover airport {airport} must connect exactly one pair of "
                "adjacent requested slices."
            )
        stopover_slice_indexes[airport] = matching_connections[0]

    response = client.create_offer_request(request_data, return_offers=True)
    request_id, offers = parse_offer_request_response(response, passenger_count)
    annotated_offers: list[FlightOffer] = []
    for offer in offers:
        if len(offer.journey_slices) != len(slices):
            raise FlightSearchError(
                "Duffel offer slice count does not match the requested itinerary."
            )
        stopovers: list[IntentionalStopover] = []
        for airport in selected_stopovers:
            slice_index = stopover_slice_indexes[airport]
            minimum_days = max(1, minimum_stopover_days)
            stopovers.append(
                IntentionalStopover.from_adjacent_slices(
                    airport=airport,
                    inbound_slice=offer.journey_slices[slice_index],
                    outbound_slice=offer.journey_slices[slice_index + 1],
                    inbound_slice_index=slice_index,
                    outbound_slice_index=slice_index + 1,
                    minimum_days=minimum_days,
                    maximum_days=maximum_stopover_days,
                )
            )
        annotated_offers.append(replace(offer, intentional_stopovers=tuple(stopovers)))
    return request_id, annotated_offers


def parse_offer_request_response(
    response: dict[str, Any],
    passenger_count: int,
) -> tuple[str, list[FlightOffer]]:
    data = response.get("data")
    if not isinstance(data, dict):
        raise FlightSearchError("Duffel returned an invalid offer-request response.")

    request_id = data.get("id")
    raw_offers = data.get("offers")
    if not isinstance(request_id, str) or not request_id:
        raise FlightSearchError("Duffel response did not include an offer-request ID.")
    if not isinstance(raw_offers, list):
        raise FlightSearchError("Duffel response did not include an offers list.")

    try:
        offers = [
            FlightOffer.from_duffel(offer, passenger_count)
            for offer in raw_offers
            if isinstance(offer, dict)
        ]
    except ValueError as exc:
        raise FlightSearchError(f"Duffel returned an incomplete flight offer: {exc}") from exc
    if len(offers) != len(raw_offers):
        raise FlightSearchError("Duffel returned an invalid item in the offers list.")
    return request_id, offers


def build_search_matrix(
    origins: list[str],
    destinations: list[str],
    start_date: date,
    end_date: date,
    maximum_searches: int = MAX_SEARCHES_PER_RUN,
) -> list[FlightSearchQuery]:
    if end_date < start_date:
        raise ValueError("end_date must not precede start_date")
    if not 1 <= maximum_searches <= MAX_SEARCHES_PER_RUN:
        raise ValueError(
            f"maximum_searches must be between 1 and {MAX_SEARCHES_PER_RUN}"
        )
    if not origins or not destinations:
        raise ValueError("at least one origin and one destination are required")

    queries: list[FlightSearchQuery] = []
    seen: set[tuple[str, str, date]] = set()
    current_date = start_date
    while current_date <= end_date:
        for origin in origins:
            for destination in destinations:
                key = (origin.upper(), destination.upper(), current_date)
                if key in seen:
                    continue
                if key[0] == key[1]:
                    raise ValueError(
                        f"origin and destination are both {key[0]} for {current_date}"
                    )
                seen.add(key)
                queries.append(
                    FlightSearchQuery(
                        origin=key[0],
                        destination=key[1],
                        departure_date=current_date,
                    )
                )
        current_date += timedelta(days=1)

    if len(queries) > maximum_searches:
        raise ValueError(
            f"This matrix needs {len(queries)} searches, exceeding the "
            f"{maximum_searches}-search limit. Narrow the date/airport selection "
            "or explicitly raise --max-searches (up to 250)."
        )
    return queries


def search_many(
    client: DuffelClient,
    queries: list[FlightSearchQuery],
    passenger_count: int,
    cabin_class: str = "economy",
    maximum_connections: int = 2,
) -> list[FlightSearchResult]:
    unique_queries = list(
        dict.fromkeys(
            FlightSearchQuery(
                origin=query.origin.upper(),
                destination=query.destination.upper(),
                departure_date=query.departure_date,
            )
            for query in queries
        )
    )
    if len(unique_queries) > MAX_SEARCHES_PER_RUN:
        raise ValueError(f"searches cannot exceed {MAX_SEARCHES_PER_RUN} per run")

    results: list[FlightSearchResult] = []
    for query in unique_queries:
        request_id, offers = search_one_way(
            client=client,
            origin=query.origin,
            destination=query.destination,
            departure_date=query.departure_date,
            passenger_count=passenger_count,
            cabin_class=cabin_class,
            maximum_connections=maximum_connections,
        )
        results.append(
            FlightSearchResult(
                query=query,
                offer_request_id=request_id,
                offers=tuple(offers),
            )
        )
    return results
