from dataclasses import dataclass
from datetime import date
from pathlib import Path

from config.trip_config import TripConfig
from src.airports.nearby import NearbyAirport, find_nearby_airports
from src.models.itinerary import HolidaySchedule
from src.optimisation.itinerary_builder import build_holiday_schedules


@dataclass(frozen=True)
class RegionalAirportCandidates:
    region: str
    origin_iata: str
    candidates: tuple[NearbyAirport, ...]


@dataclass(frozen=True)
class AmericaTripPlan:
    schedules: tuple[HolidaySchedule, ...]
    regional_candidates: tuple[RegionalAirportCandidates, ...]
    start_date: date
    end_date: date


def build_america_trip_plan(
    config: TripConfig,
    start_date: date,
    end_date: date,
    project_root: Path | None = None,
) -> AmericaTripPlan:
    if end_date < start_date:
        raise ValueError("end_date must not precede start_date")
    if start_date < config.date_window.earliest_departure:
        raise ValueError("start_date precedes the configured travel date window")
    if end_date > config.date_window.latest_return:
        raise ValueError("end_date exceeds the configured travel date window")

    schedules = tuple(
        schedule
        for schedule in build_holiday_schedules(config)
        if start_date <= schedule.departure_date <= end_date
        and all(
            not config.surface_preferences.is_excluded(
                transfer.arrival_airport,
                transfer.departure_airport,
            )
            for transfer in schedule.airport_transfers
        )
    )

    regional_candidates: list[RegionalAirportCandidates] = []
    if project_root is not None:
        root = Path(project_root)
        for region_name in ("southwest_usa", "mexico"):
            region = config.destinations[region_name]
            for origin in region.entry_airports:
                candidates = find_nearby_airports(
                    origin,
                    root,
                    radius_km=min(
                        region.nearby_airport_radius_km,
                        config.surface_preferences.maximum_straight_line_km,
                    ),
                    airport_types=tuple(region.nearby_airport_types),
                    countries=tuple(region.nearby_country_codes),
                )
                regional_candidates.append(
                    RegionalAirportCandidates(
                        region=region_name,
                        origin_iata=origin.upper(),
                        candidates=tuple(candidates),
                    )
                )

    return AmericaTripPlan(
        schedules=schedules,
        regional_candidates=tuple(regional_candidates),
        start_date=start_date,
        end_date=end_date,
    )
