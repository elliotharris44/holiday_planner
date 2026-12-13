from enum import Enum
from typing import Protocol

from src.models.flight import FlightOffer
from src.models.itinerary import HolidaySchedule


class FlightProviderName(str, Enum):
    DUFFEL = "duffel"
    SERPAPI = "serpapi"


class FlightProviderMode(str, Enum):
    TEST = "test"
    SANDBOX = "sandbox"
    LIVE_COMPARISON = "live_comparison"
    MANUAL = "manual"


class FlightProviderError(RuntimeError):
    pass


class FlightProviderConfigurationError(FlightProviderError):
    pass


class FlightProvider(Protocol):
    @property
    def name(self) -> FlightProviderName:
        ...

    @property
    def mode(self) -> FlightProviderMode:
        ...

    def search_schedules(
        self,
        schedules: tuple[HolidaySchedule, ...],
        passengers: int,
        cabin: str,
        maximum_connections: int,
    ) -> tuple[FlightOffer, ...]:
        ...

    def check_availability(self, result: FlightOffer) -> FlightOffer:
        ...
