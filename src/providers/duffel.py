from src.api.duffel_client import DuffelClient
from src.models.flight import FlightOffer
from src.models.itinerary import HolidaySchedule
from src.providers.base import (
    FlightProviderMode,
    FlightProviderName,
)
from src.search.flight_search import search_one_way


class DuffelFlightProvider:
    name = FlightProviderName.DUFFEL
    mode = FlightProviderMode.TEST

    def __init__(self, client: DuffelClient):
        self.client = client

    def search_schedules(
        self,
        schedules: tuple[HolidaySchedule, ...],
        passengers: int,
        cabin: str,
        maximum_connections: int,
    ) -> tuple[FlightOffer, ...]:
        offers: list[FlightOffer] = []
        seen: set[tuple[str, str, str]] = set()
        for schedule in schedules:
            for leg in schedule.flight_legs:
                key = (
                    leg.origin.upper(),
                    leg.destination.upper(),
                    leg.departure_date.isoformat(),
                )
                if key in seen:
                    continue
                seen.add(key)
                _, leg_offers = search_one_way(
                    client=self.client,
                    origin=leg.origin,
                    destination=leg.destination,
                    departure_date=leg.departure_date,
                    passenger_count=passengers,
                    cabin_class=cabin,
                    maximum_connections=maximum_connections,
                )
                offers.extend(leg_offers)
        return tuple(offers)

    def check_availability(self, result: FlightOffer) -> FlightOffer:
        return result
