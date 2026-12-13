from dataclasses import dataclass
from datetime import date
from typing import Literal


@dataclass(frozen=True)
class PlannedStay:
    location: str
    arrival_airport: str
    departure_airport: str
    kind: str
    arrival_flight_date: date
    departure_flight_date: date
    duration_days: int

    @property
    def airport(self) -> str:
        return self.arrival_airport


@dataclass(frozen=True)
class PlannedAirportTransfer:
    location: str
    arrival_airport: str
    departure_airport: str
    mode: str = "ground_transfer"
    estimated_duration_hours: float | None = None
    estimated_cost: float | None = None
    estimated_cost_currency: str | None = None
    road_distance_km: float | None = None
    provider: str | None = None
    cache_timestamp: str | None = None
    status: str = "unpriced"


@dataclass(frozen=True)
class PlannedFlightLeg:
    origin: str
    destination: str
    departure_date: date
    purpose: str


ScheduleSegmentKind = Literal["flight", "road_transfer", "stay"]


@dataclass(frozen=True)
class ScheduledSegment:
    kind: ScheduleSegmentKind
    start_date: date
    end_date: date
    origin: str
    destination: str
    label: str
    flight_leg: PlannedFlightLeg | None = None
    stay: PlannedStay | None = None
    transfer: PlannedAirportTransfer | None = None


@dataclass(frozen=True)
class HolidaySchedule:
    origin_airport: str
    route_order: tuple[str, ...]
    departure_date: date
    return_date: date
    flight_legs: tuple[PlannedFlightLeg, ...]
    destination_stays: tuple[PlannedStay, ...]
    stopover_stay: PlannedStay | None
    airport_transfers: tuple[PlannedAirportTransfer, ...] = ()
    segments: tuple[ScheduledSegment, ...] = ()

    @property
    def total_duration_days(self) -> int:
        return (self.return_date - self.departure_date).days

    def __post_init__(self) -> None:
        if not self.segments:
            return
        previous_end: date | None = None
        for segment in self.segments:
            if segment.end_date < segment.start_date:
                raise ValueError("schedule segment cannot end before it starts")
            if previous_end is not None and segment.start_date < previous_end:
                raise ValueError("schedule segments overlap in time")
            if segment.kind == "stay" and segment.stay is None:
                raise ValueError("stay segment must contain a planned stay")
            if segment.kind == "flight" and segment.flight_leg is None:
                raise ValueError("flight segment must contain a planned flight leg")
            if segment.kind == "road_transfer" and segment.transfer is None:
                raise ValueError("road-transfer segment must contain a planned transfer")
            previous_end = segment.end_date
