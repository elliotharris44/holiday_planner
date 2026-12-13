from src.providers.base import (
    FlightProviderConfigurationError,
    FlightProviderMode,
    FlightProviderName,
)
from src.api.serpapi_client import SerpApiClient
from src.api.serpapi_credit import SerpApiSearchBudget
from src.api.serpapi_parser import parse_serpapi_itineraries
from src.models.flight import FlightOffer
from src.models.itinerary import HolidaySchedule


class SerpApiFlightProvider:
    name = FlightProviderName.SERPAPI
    mode = FlightProviderMode.LIVE_COMPARISON

    def __init__(
        self,
        client: SerpApiClient,
        explicit_confirmation: bool = False,
    ) -> None:
        if not explicit_confirmation:
            raise FlightProviderConfigurationError(
                "SerpApi live-comparison searches require explicit confirmation "
                "with --serpapi-search-confirmed."
            )
        self.client = client
        self.search_budget = None

    def search_schedules(
        self,
        schedules: tuple[HolidaySchedule, ...],
        passengers: int,
        cabin: str,
        maximum_connections: int,
    ) -> tuple[FlightOffer, ...]:
        root = self.client.project_root
        budget = SerpApiSearchBudget(root)
        travel_class = {
            "economy": 1,
            "premium_economy": 2,
            "business": 3,
            "first": 4,
        }.get(cabin, 1)

        queries: dict[tuple[str, str, str], tuple[str, str, str]] = {}
        for schedule in schedules:
            for leg in schedule.flight_legs:
                key = (
                    leg.origin.upper(),
                    leg.destination.upper(),
                    leg.departure_date.isoformat(),
                )
                queries.setdefault(key, key)

        uncached = sum(
            0 if self.client.has_fresh_cache(
                {
                    "engine": "google_flights",
                    "departure_id": key[0],
                    "arrival_id": key[1],
                    "outbound_date": key[2],
                    "adults": passengers,
                    "travel_class": travel_class,
                    "type": 2,
                    "gl": "uk",
                    "hl": "en",
                    "currency": "GBP",
                    "stops": 0 if maximum_connections == 0 else 1 if maximum_connections == 1 else 2,
                }
            ) else 1
            for key in queries
        )
        budget.preflight(uncached)

        offers: list[FlightOffer] = []
        for key in queries:
            parameters = {
                "departure_id": key[0],
                "arrival_id": key[1],
                "outbound_date": key[2],
                "adults": passengers,
                "travel_class": travel_class,
                "type": 2,
                "gl": "uk",
                "hl": "en",
                "currency": "GBP",
                "stops": (
                    0
                    if maximum_connections == 0
                    else 1
                    if maximum_connections == 1
                    else 2
                ),
            }
            payload, cache_status = self.client.search(parameters)
            if cache_status == "network":
                budget.record_request(
                    f"{key[0]}-{key[1]}-{key[2]}",
                    "success",
                    "network",
                    origin=key[0],
                    destination=key[1],
                    departure_date=key[2],
                )
            else:
                budget.record_request(
                    f"{key[0]}-{key[1]}-{key[2]}",
                    "cache_hit",
                    "cache_hit",
                    origin=key[0],
                    destination=key[1],
                    departure_date=key[2],
                )
            offers.extend(
                parse_serpapi_itineraries(
                    payload,
                    passenger_count=passengers,
                    currency="GBP",
                    cache_status=cache_status,
                )
            )
        return tuple(offers)

    def check_availability(self, result: FlightOffer) -> FlightOffer:
        return result
