from datetime import date, timedelta
from typing import Any


AGGREGATE_LOCATIONS = {
    "London": ("LHR", "LGW", "LCY", "STN", "LTN", "SEN"),
    "New York": ("JFK", "LGA", "EWR"),
    "SF Bay": ("SFO", "OAK", "SJC"),
    "LA Area": ("LAX", "BUR", "LGB", "SNA"),
    "Paris": ("CDG", "ORY", "BVA"),
    "Tokyo": ("HND", "NRT"),
    "Mexico City": ("MEX", "NLU"),
}


def expand_location_id(value: str) -> str:
    code = value.strip().upper()
    aggregate = next(
        (
            name
            for name in AGGREGATE_LOCATIONS
            if name.upper() == code
        ),
        None,
    )
    if aggregate:
        return ",".join(AGGREGATE_LOCATIONS[aggregate])
    return code


def normalize_iata(value: str) -> str:
    code = value.strip().upper()
    aggregate = next(
        (
            name
            for name in AGGREGATE_LOCATIONS
            if name.upper() == code
        ),
        None,
    )
    if aggregate:
        return aggregate
    if len(code) != 3 or not code.isalpha():
        raise ValueError("Each airport must be a three-letter IATA code")
    return code


def validate_holiday_draft(draft: dict[str, Any]) -> dict[str, Any]:
    origin = normalize_iata(str(draft.get("origin_airport", "")))
    departure = draft.get("departure_date")
    if not isinstance(departure, date):
        raise ValueError("Choose a valid outbound departure date")

    passengers = draft.get("passengers", 1)
    if not isinstance(passengers, int) or passengers < 1:
        raise ValueError("Passengers must be at least one")

    destinations = draft.get("destinations")
    if not isinstance(destinations, list) or not destinations:
        raise ValueError("Add at least one destination")

    normalized_destinations = []
    cursor = departure
    for index, destination in enumerate(destinations):
        if not isinstance(destination, dict):
            raise ValueError("Destination entries must contain airport and stay details")
        airport = normalize_iata(str(destination.get("airport", "")))
        nights = destination.get("nights")
        if not isinstance(nights, int) or nights < 0:
            raise ValueError("Every destination stay must have zero or more nights")
        arrival = departure if index == 0 else cursor
        departure_from_destination = arrival + timedelta(days=nights)
        normalized_destinations.append(
            {
                "airport": airport,
                "arrival_date": arrival,
                "nights": nights,
                "departure_date": departure_from_destination,
            }
        )
        cursor = departure_from_destination

    return {
        "origin_airport": origin,
        "departure_date": departure,
        "passengers": passengers,
        "cabin": draft.get("cabin", "economy"),
        "maximum_stops": draft.get("maximum_stops", "one_stop_or_fewer"),
        "destinations": normalized_destinations,
        "return_date": cursor,
    }


def suggested_next_destination(
    draft: dict[str, Any],
) -> tuple[str, date]:
    validated = validate_holiday_draft(draft)
    last_destination = validated["destinations"][-1]
    return last_destination["airport"], last_destination["departure_date"]
