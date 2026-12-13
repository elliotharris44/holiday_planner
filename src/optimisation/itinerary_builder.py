from datetime import date, timedelta
from itertools import product
from typing import Iterator

from config.trip_config import TripConfig
from src.models.itinerary import (
    HolidaySchedule,
    PlannedAirportTransfer,
    PlannedFlightLeg,
    PlannedStay,
    ScheduledSegment,
)


class ItineraryBuildError(ValueError):
    pass


def _validate_route_orders(config: TripConfig) -> None:
    destination_names = set(config.destinations)
    if not config.route_orders:
        raise ItineraryBuildError("at least one destination route order is required")
    for route_order in config.route_orders:
        if len(route_order) != len(destination_names) or set(route_order) != destination_names:
            raise ItineraryBuildError(
                "each route order must include every configured destination exactly once"
            )


def _stopover_options(config: TripConfig) -> list[tuple[str | None, int]]:
    options: list[tuple[str | None, int]] = [(None, 0)]
    stopover = config.stopover
    if not stopover.enabled or stopover.maximum_days == 0:
        return options

    first_duration = max(1, stopover.minimum_days)
    options.extend(
        (airport.upper(), duration)
        for airport in dict.fromkeys(code.upper() for code in stopover.airports)
        for duration in range(first_duration, stopover.maximum_days + 1)
    )
    return options


def _build_schedule(
    config: TripConfig,
    origin: str,
    route_order: tuple[str, ...],
    selected_airport_pairs: tuple[tuple[str, str], ...],
    departure_date: date,
    stopover_airport: str | None,
    stopover_days: int,
) -> HolidaySchedule:
    flight_legs: list[PlannedFlightLeg] = []
    destination_stays: list[PlannedStay] = []
    airport_transfers: list[PlannedAirportTransfer] = []
    segments: list[ScheduledSegment] = []
    cursor = departure_date

    first_destination = route_order[0]
    first_airport = selected_airport_pairs[0][0]
    if stopover_airport:
        outbound_leg = PlannedFlightLeg(
            origin,
            stopover_airport,
            cursor,
            "outbound to stopover",
        )
        flight_legs.append(outbound_leg)
        segments.append(
            ScheduledSegment(
                kind="flight",
                start_date=cursor,
                end_date=cursor,
                origin=origin,
                destination=stopover_airport,
                label="outbound to stopover",
                flight_leg=outbound_leg,
            )
        )
        stopover_departure = cursor + timedelta(days=stopover_days)
        stopover_stay = PlannedStay(
            location=stopover_airport,
            arrival_airport=stopover_airport,
            departure_airport=stopover_airport,
            kind="intentional_stopover",
            arrival_flight_date=cursor,
            departure_flight_date=stopover_departure,
            duration_days=stopover_days,
        )
        segments.append(
            ScheduledSegment(
                kind="stay",
                start_date=cursor,
                end_date=stopover_departure,
                origin=stopover_airport,
                destination=stopover_airport,
                label="intentional stopover",
                stay=stopover_stay,
            )
        )
        stopover_leg = PlannedFlightLeg(
            stopover_airport,
            first_airport,
            stopover_departure,
            "stopover to first destination",
        )
        flight_legs.append(stopover_leg)
        segments.append(
            ScheduledSegment(
                kind="flight",
                start_date=stopover_departure,
                end_date=stopover_departure,
                origin=stopover_airport,
                destination=first_airport,
                label="stopover to first destination",
                flight_leg=stopover_leg,
            )
        )
        cursor = stopover_departure
    else:
        stopover_stay = None
        outbound_leg = PlannedFlightLeg(
            origin,
            first_airport,
            cursor,
            "outbound to first destination",
        )
        flight_legs.append(outbound_leg)
        segments.append(
            ScheduledSegment(
                kind="flight",
                start_date=cursor,
                end_date=cursor,
                origin=origin,
                destination=first_airport,
                label="outbound to first destination",
                flight_leg=outbound_leg,
            )
        )

    for index, (destination_name, airport_pair) in enumerate(
        zip(route_order, selected_airport_pairs)
    ):
        arrival_airport, departure_airport = airport_pair
        duration_days = config.destinations[destination_name].preferred_duration_days
        departure_from_destination = cursor + timedelta(days=duration_days)
        stay = PlannedStay(
            location=destination_name,
            arrival_airport=arrival_airport,
            departure_airport=departure_airport,
            kind="core_destination",
            arrival_flight_date=cursor,
            departure_flight_date=departure_from_destination,
            duration_days=duration_days,
        )
        destination_stays.append(stay)
        segments.append(
            ScheduledSegment(
                kind="stay",
                start_date=cursor,
                end_date=departure_from_destination,
                origin=arrival_airport,
                destination=departure_airport,
                label=f"{destination_name} stay",
                stay=stay,
            )
        )
        if arrival_airport != departure_airport:
            transfer = PlannedAirportTransfer(
                location=destination_name,
                arrival_airport=arrival_airport,
                departure_airport=departure_airport,
            )
            airport_transfers.append(transfer)
            segments.append(
                ScheduledSegment(
                    kind="road_transfer",
                    start_date=departure_from_destination,
                    end_date=departure_from_destination,
                    origin=arrival_airport,
                    destination=departure_airport,
                    label=f"{destination_name} airport transfer",
                    transfer=transfer,
                )
            )
        if index + 1 < len(route_order):
            next_airport = selected_airport_pairs[index + 1][0]
            leg = PlannedFlightLeg(
                departure_airport,
                next_airport,
                departure_from_destination,
                "between core destinations",
            )
            flight_legs.append(leg)
            segments.append(
                ScheduledSegment(
                    kind="flight",
                    start_date=departure_from_destination,
                    end_date=departure_from_destination,
                    origin=departure_airport,
                    destination=next_airport,
                    label="between core destinations",
                    flight_leg=leg,
                )
            )
        else:
            leg = PlannedFlightLeg(
                departure_airport,
                origin,
                departure_from_destination,
                "return to origin",
            )
            flight_legs.append(leg)
            segments.append(
                ScheduledSegment(
                    kind="flight",
                    start_date=departure_from_destination,
                    end_date=departure_from_destination,
                    origin=departure_airport,
                    destination=origin,
                    label="return to origin",
                    flight_leg=leg,
                )
            )
        cursor = departure_from_destination

    return HolidaySchedule(
        origin_airport=origin,
        route_order=route_order,
        departure_date=departure_date,
        return_date=cursor,
        flight_legs=tuple(flight_legs),
        destination_stays=tuple(destination_stays),
        stopover_stay=stopover_stay,
        airport_transfers=tuple(airport_transfers),
        segments=tuple(segments),
    )


def iter_holiday_schedules(config: TripConfig) -> Iterator[HolidaySchedule]:
    """Generate date-valid schedule candidates without making flight API calls.

    Destination stay lengths use the configured preferred durations. Schedule
    dates are planned departure-date intervals; actual arrival times and flight
    feasibility must be checked against returned offers in the next phase.
    """
    _validate_route_orders(config)
    if not config.origin_airports:
        raise ItineraryBuildError("at least one origin airport is required")
    if any(
        not destination.entry_airports or not destination.exit_airports
        for destination in config.destinations.values()
    ):
        raise ItineraryBuildError(
            "every configured destination needs arrival and departure airports"
        )
    all_airport_codes = [
        *config.origin_airports,
        *(
            airport
            for destination in config.destinations.values()
            for airport in (
                *destination.airports,
                *destination.entry_airports,
                *destination.exit_airports,
            )
        ),
        *config.stopover.airports,
    ]
    if any(len(code) != 3 or not code.isalpha() for code in all_airport_codes):
        raise ItineraryBuildError("configured airports must be three-letter IATA codes")
    if any(not route for route in config.route_orders):
        raise ItineraryBuildError("route orders cannot be empty")

    stopover_options = _stopover_options(config)
    origins = tuple(dict.fromkeys(code.upper() for code in config.origin_airports))
    route_orders = tuple(dict.fromkeys(tuple(order) for order in config.route_orders))
    current_date = config.date_window.earliest_departure
    last_departure = config.date_window.latest_return

    while current_date <= last_departure:
        for origin in origins:
            for route_order in route_orders:
                for selected_airport_pairs in product(
                    *(
                        config.destinations[name].permitted_entry_exit_pairs()
                        for name in route_order
                    )
                ):
                    selected_airports = {
                        airport
                        for pair in selected_airport_pairs
                        for airport in pair
                    }
                    for stopover_airport, stopover_days in stopover_options:
                        if stopover_airport and (
                            stopover_airport.upper() == origin.upper()
                            or stopover_airport.upper() in selected_airports
                        ):
                            continue
                        schedule = _build_schedule(
                            config=config,
                            origin=origin.upper(),
                            route_order=route_order,
                            selected_airport_pairs=tuple(
                                (arrival.upper(), departure.upper())
                                for arrival, departure in selected_airport_pairs
                            ),
                            departure_date=current_date,
                            stopover_airport=(
                                stopover_airport.upper() if stopover_airport else None
                            ),
                            stopover_days=stopover_days,
                        )
                        if schedule.return_date <= config.date_window.latest_return:
                            yield schedule
        current_date += timedelta(days=1)


def build_holiday_schedules(config: TripConfig) -> list[HolidaySchedule]:
    return list(iter_holiday_schedules(config))
