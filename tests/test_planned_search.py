from datetime import date

import pytest

from config.trip_config import TRIP_CONFIG, validate_trip_config
from src.search.planned_search import build_planned_search_plan


def _small_plan(**kwargs):
    maximum_searches = kwargs.pop("maximum_searches", 50)
    return build_planned_search_plan(
        validate_trip_config(TRIP_CONFIG),
        date(2027, 7, 5),
        date(2027, 7, 5),
        maximum_searches=maximum_searches,
        origins=["LHR"],
        southwest_arrivals=["SFO"],
        southwest_departures=["SFO"],
        mexico_arrivals=["MEX"],
        mexico_departures=["MEX"],
        **kwargs,
    )


def test_plans_unique_searches_for_every_leg_in_both_route_orders():
    plan = _small_plan()

    assert len(plan.schedules) == 2
    assert {schedule.route_order for schedule in plan.schedules} == {
        ("southwest_usa", "mexico"),
        ("mexico", "southwest_usa"),
    }
    assert {
        (query.origin, query.destination, query.departure_date)
        for query in plan.queries
    } == {
        ("LHR", "SFO", date(2027, 7, 5)),
        ("SFO", "MEX", date(2027, 7, 19)),
        ("MEX", "LHR", date(2027, 7, 26)),
        ("LHR", "MEX", date(2027, 7, 5)),
        ("MEX", "SFO", date(2027, 7, 12)),
        ("SFO", "LHR", date(2027, 7, 26)),
    }


def test_planned_search_preflights_full_unique_query_count():
    with pytest.raises(ValueError, match="requires 6 distinct flight searches"):
        _small_plan(maximum_searches=5)


def test_rejects_unconfigured_airports():
    with pytest.raises(ValueError, match="unconfigured Southwest USA arrival"):
        build_planned_search_plan(
            validate_trip_config(TRIP_CONFIG),
            date(2027, 7, 5),
            date(2027, 7, 5),
            maximum_searches=50,
            origins=["LHR"],
            southwest_arrivals=["JFK"],
        )


def test_rejects_dates_outside_configured_window():
    with pytest.raises(ValueError, match="before the configured departure window"):
        build_planned_search_plan(
            validate_trip_config(TRIP_CONFIG),
            date(2027, 7, 4),
            date(2027, 7, 5),
            maximum_searches=50,
        )


def test_planned_search_can_limit_airport_transfers_without_invalid_pairs():
    plan = build_planned_search_plan(
        validate_trip_config(TRIP_CONFIG),
        date(2027, 7, 5),
        date(2027, 7, 5),
        maximum_searches=50,
        origins=["LHR"],
        southwest_arrivals=["SFO"],
        southwest_departures=["PHX"],
        mexico_arrivals=["MEX"],
        mexico_departures=["MEX"],
    )

    southwest_first = next(
        schedule
        for schedule in plan.schedules
        if schedule.route_order == ("southwest_usa", "mexico")
    )
    assert southwest_first.destination_stays[0].arrival_airport == "SFO"
    assert southwest_first.destination_stays[0].departure_airport == "PHX"
    assert southwest_first.flight_legs[1].origin == "PHX"
    assert len(southwest_first.airport_transfers) == 1
