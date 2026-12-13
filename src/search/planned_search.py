from dataclasses import dataclass
from datetime import date

from config.trip_config import TripConfig
from src.models.itinerary import HolidaySchedule
from src.optimisation.itinerary_builder import build_holiday_schedules
from src.search.flight_search import (
    MAX_SEARCHES_PER_RUN,
    FlightSearchQuery,
)


@dataclass(frozen=True)
class PlannedSearchPlan:
    schedules: tuple[HolidaySchedule, ...]
    queries: tuple[FlightSearchQuery, ...]


def build_planned_search_plan(
    config: TripConfig,
    start_date: date,
    end_date: date,
    *,
    maximum_searches: int,
    origins: list[str] | None = None,
    southwest_arrivals: list[str] | None = None,
    southwest_departures: list[str] | None = None,
    mexico_arrivals: list[str] | None = None,
    mexico_departures: list[str] | None = None,
) -> PlannedSearchPlan:
    if start_date < config.date_window.earliest_departure:
        raise ValueError("start_date is before the configured departure window")
    if end_date > config.date_window.latest_return:
        raise ValueError("end_date is after the configured return window")
    if end_date < start_date:
        raise ValueError("end_date must not precede start_date")
    if not 1 <= maximum_searches <= MAX_SEARCHES_PER_RUN:
        raise ValueError(
            f"maximum_searches must be between 1 and {MAX_SEARCHES_PER_RUN}"
        )

    config_data = config.model_dump(mode="python")
    selected_origins = _select_codes(
        "origin", config.origin_airports, origins, allow_any=True
    )
    config_data["origin_airports"] = selected_origins
    _filter_destination_airports(
        config_data["destinations"]["southwest_usa"],
        arrivals=southwest_arrivals,
        departures=southwest_departures,
        label="Southwest USA",
    )
    _filter_destination_airports(
        config_data["destinations"]["mexico"],
        arrivals=mexico_arrivals,
        departures=mexico_departures,
        label="Mexico",
    )
    selected_config = type(config).model_validate(config_data)

    schedules = [
        schedule
        for schedule in build_holiday_schedules(selected_config)
        if start_date <= schedule.departure_date <= end_date
    ]
    if not schedules:
        raise ValueError("no valid holiday schedules fall within the selected dates")

    unique_queries: dict[tuple[str, str, date], FlightSearchQuery] = {}
    for schedule in schedules:
        for leg in schedule.flight_legs:
            key = (leg.origin.upper(), leg.destination.upper(), leg.departure_date)
            unique_queries.setdefault(
                key,
                FlightSearchQuery(
                    origin=key[0],
                    destination=key[1],
                    departure_date=key[2],
                ),
            )

    queries = tuple(unique_queries.values())
    if len(queries) > maximum_searches:
        raise ValueError(
            f"The selected schedule set requires {len(queries)} distinct flight "
            f"searches, exceeding the {maximum_searches}-search limit. Narrow "
            "the dates or airport selections, or increase --max-searches "
            f"(up to {MAX_SEARCHES_PER_RUN}). No API requests were made."
        )
    return PlannedSearchPlan(schedules=tuple(schedules), queries=queries)


def _select_codes(
    label: str,
    configured: list[str],
    selected: list[str] | None,
    *,
    allow_any: bool,
) -> list[str]:
    available = list(dict.fromkeys(code.upper() for code in configured))
    if not selected:
        if allow_any and not available:
            raise ValueError(f"no configured {label} airports are available")
        return available
    requested = list(dict.fromkeys(code.strip().upper() for code in selected))
    unknown = sorted(set(requested) - set(available))
    if unknown:
        raise ValueError(
            f"unconfigured {label} airport(s): {', '.join(unknown)}"
        )
    return requested


def _filter_destination_airports(
    destination: dict,
    *,
    arrivals: list[str] | None,
    departures: list[str] | None,
    label: str,
) -> None:
    configured_arrivals = (
        destination["arrival_airports"]
        if destination["arrival_airports"] is not None
        else destination["airports"]
    )
    configured_departures = (
        destination["departure_airports"]
        if destination["departure_airports"] is not None
        else destination["airports"]
    )
    selected_arrivals = _select_codes(
        f"{label} arrival", configured_arrivals, arrivals, allow_any=False
    )
    selected_departures = _select_codes(
        f"{label} departure", configured_departures, departures, allow_any=False
    )

    permitted_pairs = destination["permitted_airport_transfers"]
    destination["arrival_airports"] = selected_arrivals
    destination["departure_airports"] = selected_departures
    destination["permitted_airport_transfers"] = [
        transfer
        for transfer in permitted_pairs
        if transfer["arrival_airport"].upper() in selected_arrivals
        and transfer["departure_airport"].upper() in selected_departures
    ]
