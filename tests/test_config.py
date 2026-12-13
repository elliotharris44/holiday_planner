from copy import deepcopy

import pytest

from config.trip_config import TRIP_CONFIG, validate_trip_config


def test_default_config_is_valid():
    config = validate_trip_config(TRIP_CONFIG)

    assert config.passengers == 5
    assert config.currency == "GBP"
    assert config.flight_preferences.maximum_connections == 2


def test_passengers_can_be_configured():
    custom = deepcopy(TRIP_CONFIG)
    custom["passengers"] = 6

    assert validate_trip_config(custom).passengers == 6


def test_invalid_return_date_is_rejected():
    custom = deepcopy(TRIP_CONFIG)
    custom["date_window"]["latest_return"] = "2027-01-01"

    with pytest.raises(ValueError):
        validate_trip_config(custom)


def test_more_than_two_connections_is_rejected():
    custom = deepcopy(TRIP_CONFIG)
    custom["flight_preferences"]["maximum_connections"] = 3

    with pytest.raises(ValueError):
        validate_trip_config(custom)


def test_destination_transfer_pair_must_use_configured_entry_and_exit_airports():
    custom = deepcopy(TRIP_CONFIG)
    custom["destinations"]["southwest_usa"]["permitted_airport_transfers"] = [
        {"arrival_airport": "LHR", "departure_airport": "PHX"}
    ]

    with pytest.raises(ValueError, match="configured arrival and departure"):
        validate_trip_config(custom)


def test_destination_can_set_distinct_arrival_and_departure_airports():
    config = validate_trip_config(TRIP_CONFIG)
    southwest = config.destinations["southwest_usa"]

    assert "SFO" in southwest.entry_airports
    assert "PHX" in southwest.exit_airports
    assert ("SFO", "PHX") in southwest.permitted_entry_exit_pairs()


def test_surface_preferences_reject_invalid_and_duplicate_exclusions():
    custom = deepcopy(TRIP_CONFIG)
    custom["surface_preferences"] = {
        "maximum_straight_line_km": 200,
        "maximum_road_distance_km": 300,
        "maximum_road_duration_minutes": 240,
        "excluded_airport_pairs": [
            {"arrival_airport": "SFO", "departure_airport": "PHX"},
            {"arrival_airport": "sfo", "departure_airport": "phx"},
        ],
    }

    with pytest.raises(ValueError, match="unique"):
        validate_trip_config(custom)


def test_surface_preferences_can_exclude_an_explicit_pair():
    custom = deepcopy(TRIP_CONFIG)
    custom["surface_preferences"]["excluded_airport_pairs"] = [
        {"arrival_airport": "SFO", "departure_airport": "PHX"}
    ]

    config = validate_trip_config(custom)

    assert config.surface_preferences.is_excluded("SFO", "PHX")
    assert not config.surface_preferences.is_excluded("SFO", "OAK")
