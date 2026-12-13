from copy import deepcopy
import csv
from datetime import date
import json
from datetime import datetime, timezone

import pytest

from config.trip_config import TRIP_CONFIG, validate_trip_config
from src.optimisation.itinerary_builder import (
    ItineraryBuildError,
    build_holiday_schedules,
)
from src.optimisation.ranking import RankingError, rank_configured_itineraries
from src.output.comparison_report import (
    export_ranked_itineraries,
    format_comparison_table,
    load_search_parameters,
)
from src.optimisation.america_trip import build_america_trip_plan


def test_builds_both_configured_destination_orders_and_respects_durations():
    config = validate_trip_config(TRIP_CONFIG)

    schedules = build_holiday_schedules(config)

    assert schedules
    assert {schedule.route_order for schedule in schedules} == {
        ("southwest_usa", "mexico"),
        ("mexico", "southwest_usa"),
    }
    for schedule in schedules:
        expected_first_stay = (
            14 if schedule.route_order[0] == "southwest_usa" else 7
        )
        assert schedule.destination_stays[0].duration_days == expected_first_stay
        assert schedule.total_duration_days == 21
        assert schedule.return_date <= config.date_window.latest_return
        assert schedule.departure_date >= config.date_window.earliest_departure
        assert schedule.flight_legs[-1].destination == schedule.origin_airport


def test_america_trip_plan_bounds_dates_and_preserves_region_stays():
    config = validate_trip_config(TRIP_CONFIG)

    plan = build_america_trip_plan(
        config,
        date(2027, 7, 5),
        date(2027, 7, 5),
    )

    assert plan.schedules
    assert all(schedule.departure_date == date(2027, 7, 5) for schedule in plan.schedules)
    for schedule in plan.schedules:
        durations = {
            stay.location: stay.duration_days
            for stay in schedule.destination_stays
        }
        assert durations["southwest_usa"] == 14
        assert durations["mexico"] == 7


def test_america_trip_plan_can_exclude_configured_cross_airport_transfer():
    custom = deepcopy(TRIP_CONFIG)
    custom["origin_airports"] = ["LHR"]
    custom["destinations"]["southwest_usa"]["arrival_airports"] = ["SFO"]
    custom["destinations"]["southwest_usa"]["departure_airports"] = ["PHX"]
    custom["surface_preferences"]["excluded_airport_pairs"] = [
        {"arrival_airport": "SFO", "departure_airport": "PHX"}
    ]
    config = validate_trip_config(custom)

    plan = build_america_trip_plan(
        config,
        date(2027, 7, 5),
        date(2027, 7, 5),
    )

    assert all(
        not (
            schedule.destination_stays[0].arrival_airport == "SFO"
            and schedule.destination_stays[0].departure_airport == "PHX"
        )
        for schedule in plan.schedules
    )


def test_includes_alternate_airports_for_each_destination():
    config = validate_trip_config(TRIP_CONFIG)

    schedules = build_holiday_schedules(config)

    assert any(
        schedule.destination_stays[0].arrival_airport == "OAK"
        for schedule in schedules
        if schedule.route_order[0] == "southwest_usa"
    )
    assert any(
        schedule.destination_stays[0].arrival_airport == "NLU"
        for schedule in schedules
        if schedule.route_order[0] == "mexico"
    )


def test_southwest_can_arrive_in_san_francisco_and_depart_from_phoenix():
    config = validate_trip_config(TRIP_CONFIG)

    schedules = build_holiday_schedules(config)
    matching = [
        schedule
        for schedule in schedules
        if schedule.route_order == ("southwest_usa", "mexico")
        and schedule.destination_stays[0].arrival_airport == "SFO"
        and schedule.destination_stays[0].departure_airport == "PHX"
    ]

    assert matching
    schedule = matching[0]
    assert schedule.flight_legs[0].destination == "SFO"
    assert schedule.flight_legs[1].origin == "PHX"
    assert len(schedule.airport_transfers) == 1
    transfer = schedule.airport_transfers[0]
    assert transfer.arrival_airport == "SFO"
    assert transfer.departure_airport == "PHX"
    assert transfer.mode == "ground_transfer"
    assert transfer.estimated_duration_hours is None
    assert transfer.estimated_cost is None
    assert transfer.estimated_cost_currency is None
    assert transfer.road_distance_km is None
    assert transfer.provider is None
    assert transfer.status == "unpriced"


def test_schedule_exposes_ordered_flight_stay_and_transfer_segments():
    custom = deepcopy(TRIP_CONFIG)
    custom["origin_airports"] = ["LHR"]
    custom["destinations"]["southwest_usa"]["arrival_airports"] = ["SFO"]
    custom["destinations"]["southwest_usa"]["departure_airports"] = ["PHX"]
    custom["destinations"]["southwest_usa"]["permitted_airport_transfers"] = [
        {"arrival_airport": "SFO", "departure_airport": "PHX"}
    ]
    custom["destinations"]["mexico"]["airports"] = ["MEX"]
    config = validate_trip_config(custom)

    schedule = next(
        item
        for item in build_holiday_schedules(config)
        if item.route_order == ("southwest_usa", "mexico")
    )

    assert [segment.kind for segment in schedule.segments] == [
        "flight",
        "stay",
        "road_transfer",
        "flight",
        "stay",
        "flight",
    ]
    assert schedule.segments[1].stay is not None
    assert schedule.segments[2].transfer is not None


def test_unconfigured_airport_pair_is_not_generated():
    custom = deepcopy(TRIP_CONFIG)
    custom["destinations"]["southwest_usa"]["departure_airports"] = ["SFO", "PHX"]
    custom["destinations"]["southwest_usa"]["permitted_airport_transfers"] = []
    config = validate_trip_config(custom)

    schedules = build_holiday_schedules(config)

    assert not any(
        stay.arrival_airport == "SFO" and stay.departure_airport == "PHX"
        for schedule in schedules
        for stay in schedule.destination_stays
    )


def test_return_date_window_filters_departures_that_cannot_fit_trip():
    custom = deepcopy(TRIP_CONFIG)
    custom["date_window"]["latest_return"] = "2027-07-26"
    config = validate_trip_config(custom)

    schedules = build_holiday_schedules(config)

    assert schedules
    assert all(schedule.return_date <= date(2027, 7, 26) for schedule in schedules)
    assert max(schedule.departure_date for schedule in schedules) == date(2027, 7, 5)


def test_configured_optional_stopover_generates_no_stop_and_positive_stay_options():
    custom = deepcopy(TRIP_CONFIG)
    custom["stopover"]["airports"] = ["JFK"]
    config = validate_trip_config(custom)

    schedules = build_holiday_schedules(config)

    stopover_lengths = {
        schedule.stopover_stay.duration_days
        for schedule in schedules
        if schedule.stopover_stay is not None
    }
    assert {1, 2, 3} <= stopover_lengths
    assert any(schedule.stopover_stay is None for schedule in schedules)
    for schedule in schedules:
        if schedule.stopover_stay:
            assert schedule.flight_legs[0].destination == "JFK"
            assert schedule.flight_legs[1].origin == "JFK"
            assert schedule.return_date <= config.date_window.latest_return


def test_invalid_route_order_is_rejected():
    custom = deepcopy(TRIP_CONFIG)
    custom["route_orders"] = [["southwest_usa"]]
    config = validate_trip_config(custom)

    with pytest.raises(ItineraryBuildError, match="every configured destination"):
        build_holiday_schedules(config)


def _write_search_file(path, config):
    schedules = build_holiday_schedules(config)
    schedule = schedules[0]
    searched_at = datetime(2026, 12, 12, 20, 0, tzinfo=timezone.utc)
    searches = []
    for index, leg in enumerate(schedule.flight_legs):
        searches.append(
            {
                "origin": leg.origin,
                "destination": leg.destination,
                "departure_date": leg.departure_date.isoformat(),
                "offers": [
                    {
                        "id": f"offer-{index}",
                        "total_amount": "100.00",
                        "currency": "GBP",
                        "passenger_count": config.passengers,
                        "expires_at": "2026-12-12T23:00:00Z",
                        "segments": [
                            {
                                "origin": leg.origin,
                                "destination": leg.destination,
                                "departure": f"{leg.departure_date.isoformat()}T10:00:00",
                                "arrival": f"{leg.departure_date.isoformat()}T12:00:00",
                            }
                        ],
                    }
                ],
            }
        )
    path.write_text(
        json.dumps(
            {
                "searched_at": searched_at.isoformat(),
                "data_source": "Duffel",
                "mode": "test",
                "search_parameters": {"passengers": config.passengers},
                "searches": searches,
            }
        ),
        encoding="utf-8",
    )
    return schedule, searched_at


def test_ranks_only_complete_itineraries_from_one_search_run(tmp_path):
    custom = deepcopy(TRIP_CONFIG)
    custom["origin_airports"] = ["LHR"]
    custom["destinations"]["southwest_usa"]["airports"] = ["SFO"]
    custom["destinations"]["mexico"]["airports"] = ["MEX"]
    custom["route_orders"] = [["southwest_usa", "mexico"]]
    custom["date_window"]["latest_return"] = "2027-07-26"
    config = validate_trip_config(custom)
    results_file = tmp_path / "search.json"
    schedule, _ = _write_search_file(results_file, config)

    ranked = rank_configured_itineraries(
        config,
        results_file,
        as_of=datetime(2026, 12, 12, 21, 0, tzinfo=timezone.utc),
    )

    assert len(ranked) == 1
    assert ranked[0].schedule == schedule
    assert ranked[0].total_amount.as_tuple().exponent == -2
    assert str(ranked[0].total_amount) == "300.00"
    assert ranked[0].amount_per_passenger == 60
    assert ranked[0].separate_offer_count == 3
    assert ranked[0].is_test_data is True


def test_incomplete_or_expired_offers_do_not_form_a_ranked_itinerary(tmp_path):
    custom = deepcopy(TRIP_CONFIG)
    custom["origin_airports"] = ["LHR"]
    custom["destinations"]["southwest_usa"]["airports"] = ["SFO"]
    custom["destinations"]["mexico"]["airports"] = ["MEX"]
    custom["route_orders"] = [["southwest_usa", "mexico"]]
    custom["date_window"]["latest_return"] = "2027-07-26"
    config = validate_trip_config(custom)
    results_file = tmp_path / "incomplete.json"
    schedule, _ = _write_search_file(results_file, config)
    payload = json.loads(results_file.read_text(encoding="utf-8"))
    payload["searches"].pop()
    results_file.write_text(json.dumps(payload), encoding="utf-8")

    ranked = rank_configured_itineraries(
        config,
        results_file,
        as_of=datetime(2026, 12, 12, 21, 0, tzinfo=timezone.utc),
    )
    assert ranked == []

    payload = json.loads(results_file.read_text(encoding="utf-8"))
    for search in payload["searches"]:
        search["offers"][0]["expires_at"] = "2026-12-12T20:30:00Z"
    results_file.write_text(json.dumps(payload), encoding="utf-8")
    assert rank_configured_itineraries(
        config,
        results_file,
        as_of=datetime(2026, 12, 12, 21, 0, tzinfo=timezone.utc),
    ) == []


def test_rejects_mismatched_passenger_count_and_missing_currency_data(tmp_path):
    custom = deepcopy(TRIP_CONFIG)
    custom["origin_airports"] = ["LHR"]
    custom["destinations"]["southwest_usa"]["airports"] = ["SFO"]
    custom["destinations"]["mexico"]["airports"] = ["MEX"]
    custom["route_orders"] = [["southwest_usa", "mexico"]]
    custom["date_window"]["latest_return"] = "2027-07-26"
    config = validate_trip_config(custom)
    results_file = tmp_path / "bad.json"
    _write_search_file(results_file, config)

    payload = json.loads(results_file.read_text(encoding="utf-8"))
    payload["search_parameters"]["passengers"] = 4
    results_file.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(RankingError, match="passenger count"):
        rank_configured_itineraries(
            config,
            results_file,
            as_of=datetime(2026, 12, 12, 21, 0, tzinfo=timezone.utc),
        )


def test_ranking_rejects_timezone_naive_comparison_time(tmp_path):
    custom = deepcopy(TRIP_CONFIG)
    custom["origin_airports"] = ["LHR"]
    custom["destinations"]["southwest_usa"]["airports"] = ["SFO"]
    custom["destinations"]["mexico"]["airports"] = ["MEX"]
    custom["route_orders"] = [["southwest_usa", "mexico"]]
    custom["date_window"]["latest_return"] = "2027-07-26"
    config = validate_trip_config(custom)
    results_file = tmp_path / "search.json"
    _write_search_file(results_file, config)

    with pytest.raises(ValueError, match="timezone-aware"):
        rank_configured_itineraries(
            config,
            results_file,
            as_of=datetime(2026, 12, 12, 21, 0),
        )


def test_exports_ranked_summary_and_flight_details_with_provenance(tmp_path):
    custom = deepcopy(TRIP_CONFIG)
    custom["origin_airports"] = ["LHR"]
    custom["destinations"]["southwest_usa"]["airports"] = ["SFO", "PHX"]
    custom["destinations"]["southwest_usa"]["arrival_airports"] = ["SFO"]
    custom["destinations"]["southwest_usa"]["departure_airports"] = ["SFO", "PHX"]
    custom["destinations"]["southwest_usa"]["permitted_airport_transfers"] = [
        {"arrival_airport": "SFO", "departure_airport": "PHX"}
    ]
    custom["destinations"]["mexico"]["airports"] = ["MEX"]
    custom["route_orders"] = [["southwest_usa", "mexico"]]
    custom["date_window"]["latest_return"] = "2027-07-26"
    config = validate_trip_config(custom)
    results_file = tmp_path / "search.json"
    schedules = build_holiday_schedules(config)
    schedule = next(
        item
        for item in schedules
        if item.destination_stays[0].arrival_airport == "SFO"
        and item.destination_stays[0].departure_airport == "PHX"
    )
    _, searched_at = _write_search_file_for_schedule(results_file, config, schedule)
    ranked = rank_configured_itineraries(
        config,
        results_file,
        as_of=datetime(2026, 12, 12, 21, 0, tzinfo=timezone.utc),
    )

    params = load_search_parameters(results_file)
    summary_path, details_path = export_ranked_itineraries(
        ranked,
        tmp_path / "exports",
        search_parameters=params,
    )
    with summary_path.open(encoding="utf-8-sig", newline="") as file:
        summary = list(csv.DictReader(file))
    with details_path.open(encoding="utf-8-sig", newline="") as file:
        details = list(csv.DictReader(file))

    assert len(summary) == 1
    assert summary[0]["data_mode"] == "test"
    assert summary[0]["searched_at"] == searched_at.isoformat()
    assert summary[0]["airport_transfers"] == "southwest_usa:SFO->PHX"
    assert summary[0]["transfer_cost_status"] == "unknown; excluded from flight total"
    assert len(details) == 4
    transfer_row = next(row for row in details if row["item_type"] == "ground_transfer")
    assert transfer_row["origin"] == "SFO"
    assert transfer_row["destination"] == "PHX"
    assert transfer_row["amount"] == ""
    assert "unpriced transfer" in format_comparison_table(ranked).lower()


def _write_search_file_for_schedule(path, config, schedule):
    searched_at = datetime(2026, 12, 12, 20, 0, tzinfo=timezone.utc)
    searches = []
    for index, leg in enumerate(schedule.flight_legs):
        searches.append(
            {
                "origin": leg.origin,
                "destination": leg.destination,
                "departure_date": leg.departure_date.isoformat(),
                "offers": [
                    {
                        "id": f"offer-{index}",
                        "total_amount": "100.00",
                        "currency": "GBP",
                        "passenger_count": config.passengers,
                        "expires_at": "2026-12-12T23:00:00Z",
                        "segments": [
                            {
                                "origin": leg.origin,
                                "destination": leg.destination,
                                "departure": f"{leg.departure_date.isoformat()}T10:00:00",
                                "arrival": f"{leg.departure_date.isoformat()}T12:00:00",
                            }
                        ],
                    }
                ],
            }
        )
    path.write_text(
        json.dumps(
            {
                "searched_at": searched_at.isoformat(),
                "data_source": "Duffel",
                "mode": "test",
                "search_parameters": {
                    "passengers": config.passengers,
                    "cabin": "economy",
                },
                "searches": searches,
            }
        ),
        encoding="utf-8",
    )
    return schedule, searched_at
