from typing import Any
from src.airports.picker import expand_location_id
from decimal import Decimal


def build_first_leg_search(validated_draft: dict[str, Any]) -> dict[str, Any]:
    if not validated_draft["destinations"]:
        raise ValueError("The holiday draft needs a first destination")
    first_destination = validated_draft["destinations"][0]
    travel_class = {
        "economy": 1,
        "premium_economy": 2,
        "business": 3,
        "first": 4,
    }.get(validated_draft["cabin"], 1)
    stops = {
        "nonstop": 1,
        "one_stop_or_fewer": 2,
        "two_stops_or_fewer": 3,
    }.get(validated_draft["maximum_stops"], 2)
    return {
        "departure_id": expand_location_id(validated_draft["origin_airport"]),
        "arrival_id": expand_location_id(first_destination["airport"]),
        "outbound_date": validated_draft["departure_date"].isoformat(),
        "adults": validated_draft["passengers"],
        "travel_class": travel_class,
        "type": 2,
        "gl": "uk",
        "hl": "en",
        "currency": "GBP",
        "stops": stops,
    }


def rank_offers(offers) -> list[Any]:
    def sort_key(offer):
        passengers = max(1, int(offer.passenger_count))
        price_per_person = Decimal(str(offer.total_amount)) / Decimal(passengers)
        duration = (
            offer.total_duration_minutes
            if isinstance(offer.total_duration_minutes, int)
            else 10**9
        )
        return (
            price_per_person,
            duration,
            offer.connection_count,
            offer.offer_id,
        )

    return sorted(offers, key=sort_key)


def compact_offer_rows(offers, limit: int = 10) -> list[dict[str, Any]]:
    rows = []
    ranked_offers = rank_offers(offers)
    for index, offer in enumerate(ranked_offers[:limit], start=1):
        passengers = max(1, int(offer.passenger_count))
        price_per_person = (
            Decimal(str(offer.total_amount)) / Decimal(passengers)
        )
        layovers = ", ".join(
            (
                f"{layover.airport} "
                f"{layover.duration_minutes}m"
                + (" overnight" if layover.overnight else "")
            )
            for layover in offer.layovers
        ) or "None"
        segment_codes = [
            segment.origin
            for slice_offer in offer.journey_slices
            for segment in slice_offer.segments
            if segment.origin
        ]
        final_destinations = [
            segment.destination
            for slice_offer in offer.journey_slices
            for segment in slice_offer.segments
            if segment.destination
        ]
        if final_destinations:
            segment_codes.append(final_destinations[-1])
        segment_route = "-".join(
            code if code else "?"
            for code in segment_codes
        )
        initial_departure = "Unknown"
        if offer.journey_slices and offer.journey_slices[0].segments:
            departing_at = offer.journey_slices[0].segments[0].departure
            if isinstance(departing_at, str) and departing_at:
                if "T" in departing_at:
                    initial_departure = departing_at.split("T", 1)[1][:5]
                elif " " in departing_at:
                    initial_departure = departing_at.split(" ", 1)[1][:5]
                else:
                    initial_departure = departing_at
        rows.append(
            {
                "Option": index,
                "Price / person": f"{price_per_person:.2f} GBP",
                "Total price": f"{offer.total_amount:.2f} GBP",
                "Departure": initial_departure,
                "Duration": (
                    f"{offer.total_duration_minutes} min"
                    if offer.total_duration_minutes is not None
                    else "Unknown"
                ),
                "Stops": offer.connection_count,
                "Layovers": layovers,
                "Route": segment_route,
                "Google Flights": (
                    offer.booking_url
                    if isinstance(getattr(offer, "booking_url", None), str)
                    else "N/A"
                ),
            }
        )
    return rows
