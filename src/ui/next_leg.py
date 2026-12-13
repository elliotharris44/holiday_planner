from datetime import date
from typing import Any
from src.airports.picker import expand_location_id


def build_next_leg_search(
    origin: str,
    destination: str,
    departure_date: date,
    passengers: int,
    cabin: str = "economy",
    maximum_stops: str = "one_stop_or_fewer",
) -> dict[str, Any]:
    origin = expand_location_id(origin)
    destination = expand_location_id(destination)
    if not origin or any(len(code) != 3 or not code.isalpha() for code in origin.split(",")):
        raise ValueError("The next flight needs a valid origin airport")
    if not destination or any(len(code) != 3 or not code.isalpha() for code in destination.split(",")):
        raise ValueError("The next flight needs a valid destination airport")
    if origin == destination:
        raise ValueError("Next-flight origin and destination must be different")
    if passengers < 1:
        raise ValueError("Passengers must be at least one")
    travel_class = {
        "economy": 1,
        "premium_economy": 2,
        "business": 3,
        "first": 4,
    }.get(cabin, 1)
    stops = {
        "nonstop": 1,
        "one_stop_or_fewer": 2,
        "two_stops_or_fewer": 3,
    }.get(maximum_stops, 2)
    return {
        "departure_id": origin,
        "arrival_id": destination,
        "outbound_date": departure_date.isoformat(),
        "adults": passengers,
        "travel_class": travel_class,
        "type": 2,
        "gl": "uk",
        "hl": "en",
        "currency": "GBP",
        "stops": stops,
    }


def build_return_leg_search(
    origin_destination: str,
    return_destination: str,
    return_date: date,
    passengers: int,
    cabin: str = "economy",
    maximum_stops: str = "one_stop_or_fewer",
) -> dict[str, Any]:
    return build_next_leg_search(
        origin=origin_destination,
        destination=return_destination,
        departure_date=return_date,
        passengers=passengers,
        cabin=cabin,
        maximum_stops=maximum_stops,
    )
