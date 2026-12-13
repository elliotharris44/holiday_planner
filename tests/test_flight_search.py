from datetime import date
from decimal import Decimal

import pytest

from src.models.flight import FlightOffer
from src.search.flight_search import (
    FlightSearchQuery,
    JourneySliceRequest,
    build_multi_city_request,
    build_one_way_request,
    build_search_matrix,
    search_many,
    search_multi_city,
    search_one_way,
)


class StubDuffelClient:
    def __init__(self, response):
        self.response = response
        self.request_data = None

    def create_offer_request(self, data, return_offers=True):
        self.request_data = data
        assert return_offers is True
        return self.response


def test_builds_one_way_search_for_adult_group():
    request = build_one_way_request(
        "lhr",
        "sfo",
        date(2027, 7, 5),
        passenger_count=5,
        maximum_connections=2,
    )

    assert request["slices"] == [
        {"origin": "LHR", "destination": "SFO", "departure_date": "2027-07-05"}
    ]
    assert request["passengers"] == [{"type": "adult"}] * 5
    assert request["max_connections"] == 2
    assert request["cabin_class"] == "economy"


def test_rejects_more_than_two_connections():
    with pytest.raises(ValueError, match="between zero and two"):
        build_one_way_request(
            "LHR", "SFO", date(2027, 7, 5), passenger_count=5, maximum_connections=3
        )


def test_parses_offer_money_and_flight_segments():
    client = StubDuffelClient(
        {
            "data": {
                "id": "orq_test",
                "offers": [
                    {
                        "id": "off_test",
                        "total_amount": "1250.00",
                        "total_currency": "GBP",
                        "expires_at": "2027-01-01T00:00:00Z",
                        "slices": [
                            {
                                "segments": [
                                    {
                                        "origin": {"iata_code": "LHR"},
                                        "destination": {
                                            "iata_code": "SFO",
                                            "time_zone": "America/Los_Angeles",
                                        },
                                        "departing_at": "2027-07-05T10:00:00",
                                        "arriving_at": "2027-07-05T14:00:00",
                                        "marketing_carrier": {"name": "Example Airways"},
                                        "marketing_carrier_flight_number": "123",
                                    }
                                ]
                            }
                        ],
                    }
                ],
            }
        }
    )

    request_id, offers = search_one_way(
        client, "LHR", "SFO", date(2027, 7, 5), passenger_count=5
    )

    assert request_id == "orq_test"
    assert len(offers) == 1
    assert isinstance(offers[0], FlightOffer)
    assert offers[0].total_amount == Decimal("1250.00")
    assert offers[0].passenger_count == 5
    assert offers[0].segments[0].origin == "LHR"
    assert offers[0].segments[0].destination == "SFO"
    assert offers[0].segments[0].marketing_carrier == "Example Airways"
    assert offers[0].connection_count == 0


def test_builds_two_slice_request_with_each_slice_connection_limit():
    request = build_multi_city_request(
        [
            JourneySliceRequest("LHR", "SFO", date(2027, 7, 5)),
            JourneySliceRequest("SFO", "MEX", date(2027, 7, 19)),
        ],
        passenger_count=5,
        maximum_connections=2,
    )

    assert request["slices"] == [
        {"origin": "LHR", "destination": "SFO", "departure_date": "2027-07-05"},
        {"origin": "SFO", "destination": "MEX", "departure_date": "2027-07-19"},
    ]
    assert request["passengers"] == [{"type": "adult"}] * 5
    assert request["max_connections"] == 2


def test_multi_city_search_preserves_slice_boundaries_and_counts_connections():
    response = {
        "data": {
            "id": "orq_multi",
            "offers": [
                {
                    "id": "off_multi",
                    "total_amount": "1500.00",
                    "total_currency": "GBP",
                    "slices": [
                        {
                            "origin": {"iata_code": "LHR"},
                            "destination": {
                                "iata_code": "SFO",
                                "time_zone": "America/Los_Angeles",
                            },
                            "segments": [
                                {
                                    "origin": {"iata_code": "LHR"},
                                    "destination": {"iata_code": "JFK"},
                                },
                                {
                                    "origin": {"iata_code": "JFK"},
                                    "destination": {"iata_code": "SFO"},
                                },
                            ],
                        },
                        {
                            "origin": {"iata_code": "SFO"},
                            "destination": {"iata_code": "MEX"},
                            "segments": [
                                {
                                    "origin": {"iata_code": "SFO"},
                                    "destination": {"iata_code": "MEX"},
                                }
                            ],
                        },
                    ],
                }
            ],
        }
    }
    client = StubDuffelClient(response)

    request_id, offers = search_multi_city(
        client,
        [
            JourneySliceRequest("LHR", "SFO", date(2027, 7, 5)),
            JourneySliceRequest("SFO", "MEX", date(2027, 7, 19)),
        ],
        passenger_count=5,
    )

    assert request_id == "orq_multi"
    assert len(offers[0].journey_slices) == 2
    assert [len(item.segments) for item in offers[0].journey_slices] == [2, 1]
    assert offers[0].connection_count == 1


def test_explicit_stopover_is_measured_across_local_time_zones():
    response = {
        "data": {
            "id": "orq_stop",
            "offers": [
                {
                    "id": "off_stop",
                    "total_amount": "1200.00",
                    "total_currency": "GBP",
                    "slices": [
                        {
                            "origin": {"iata_code": "LHR"},
                            "destination": {"iata_code": "JFK"},
                            "segments": [
                                {
                                    "origin": {
                                        "iata_code": "LHR",
                                        "time_zone": "Europe/London",
                                    },
                                    "destination": {
                                        "iata_code": "JFK",
                                        "time_zone": "America/New_York",
                                    },
                                    "departing_at": "2027-07-20T10:00:00",
                                    "arriving_at": "2027-07-20T13:00:00",
                                }
                            ],
                        },
                        {
                            "origin": {"iata_code": "JFK"},
                            "destination": {"iata_code": "SFO"},
                            "segments": [
                                {
                                    "origin": {
                                        "iata_code": "JFK",
                                        "time_zone": "America/New_York",
                                    },
                                    "destination": {
                                        "iata_code": "SFO",
                                        "time_zone": "America/Los_Angeles",
                                    },
                                    "departing_at": "2027-07-23T13:00:00",
                                    "arriving_at": "2027-07-23T16:00:00",
                                }
                            ],
                        },
                    ],
                }
            ],
        }
    }
    client = StubDuffelClient(response)

    _, offers = search_multi_city(
        client,
        [
            JourneySliceRequest("LHR", "JFK", date(2027, 7, 20)),
            JourneySliceRequest("JFK", "SFO", date(2027, 7, 23)),
        ],
        passenger_count=5,
        stopover_airports=["JFK"],
        minimum_stopover_days=1,
        maximum_stopover_days=3,
    )

    stopover = offers[0].intentional_stopovers[0]
    assert stopover.airport == "JFK"
    assert stopover.inbound_slice_index == 0
    assert stopover.outbound_slice_index == 1
    assert stopover.duration_hours == 72
    assert stopover.within_configured_duration is True
    assert offers[0].connection_count == 0


def test_stopover_airport_must_match_an_adjacent_slice_boundary():
    client = StubDuffelClient({"data": {"id": "orq_test", "offers": []}})

    with pytest.raises(ValueError, match="connect exactly one pair"):
        search_multi_city(
            client,
            [
                JourneySliceRequest("LHR", "JFK", date(2027, 7, 20)),
                JourneySliceRequest("JFK", "SFO", date(2027, 7, 23)),
            ],
            passenger_count=5,
            stopover_airports=["BOS"],
        )
    assert client.request_data is None


def test_explicit_stopover_must_be_at_least_one_day():
    response = {
        "data": {
            "id": "orq_short_stop",
            "offers": [
                {
                    "id": "off_short_stop",
                    "total_amount": "1200.00",
                    "total_currency": "GBP",
                    "slices": [
                        {
                            "origin": {"iata_code": "LHR"},
                            "destination": {"iata_code": "JFK"},
                            "segments": [
                                {
                                    "origin": {"iata_code": "LHR"},
                                    "destination": {
                                        "iata_code": "JFK",
                                        "time_zone": "America/New_York",
                                    },
                                    "arriving_at": "2027-07-20T13:00:00",
                                }
                            ],
                        },
                        {
                            "origin": {"iata_code": "JFK"},
                            "destination": {"iata_code": "SFO"},
                            "segments": [
                                {
                                    "origin": {
                                        "iata_code": "JFK",
                                        "time_zone": "America/New_York",
                                    },
                                    "destination": {"iata_code": "SFO"},
                                    "departing_at": "2027-07-20T20:00:00",
                                }
                            ],
                        },
                    ],
                }
            ],
        }
    }

    _, offers = search_multi_city(
        StubDuffelClient(response),
        [
            JourneySliceRequest("LHR", "JFK", date(2027, 7, 20)),
            JourneySliceRequest("JFK", "SFO", date(2027, 7, 20)),
        ],
        passenger_count=5,
        stopover_airports=["JFK"],
        minimum_stopover_days=0,
        maximum_stopover_days=3,
    )

    assert offers[0].intentional_stopovers[0].within_configured_duration is False


def test_multi_city_request_requires_ordered_dates_and_valid_slices():
    with pytest.raises(ValueError, match="chronological"):
        build_multi_city_request(
            [
                JourneySliceRequest("LHR", "SFO", date(2027, 7, 19)),
                JourneySliceRequest("SFO", "MEX", date(2027, 7, 5)),
            ],
            passenger_count=5,
        )
    with pytest.raises(ValueError, match="at least two"):
        build_multi_city_request(
            [JourneySliceRequest("LHR", "SFO", date(2027, 7, 5))],
            passenger_count=5,
        )


def test_builds_airport_and_inclusive_date_matrix():
    queries = build_search_matrix(
        ["LHR", "MAN"],
        ["SFO", "OAK"],
        date(2027, 7, 5),
        date(2027, 7, 6),
        maximum_searches=8,
    )

    assert len(queries) == 8
    assert queries[0] == FlightSearchQuery("LHR", "SFO", date(2027, 7, 5))
    assert queries[-1] == FlightSearchQuery("MAN", "OAK", date(2027, 7, 6))


def test_matrix_deduplicates_codes_and_rejects_excessive_search_count():
    queries = build_search_matrix(
        ["LHR", "lhr"],
        ["SFO", "sfo"],
        date(2027, 7, 5),
        date(2027, 7, 5),
        maximum_searches=1,
    )
    assert len(queries) == 1

    with pytest.raises(ValueError, match="exceeding"):
        build_search_matrix(
            ["LHR", "MAN"],
            ["SFO"],
            date(2027, 7, 5),
            date(2027, 7, 6),
            maximum_searches=3,
        )


def test_search_many_deduplicates_identical_queries():
    class CountingClient(StubDuffelClient):
        def __init__(self):
            super().__init__({"data": {"id": "orq_test", "offers": []}})
            self.call_count = 0

        def create_offer_request(self, data, return_offers=True):
            self.call_count += 1
            return super().create_offer_request(data, return_offers)

    client = CountingClient()
    query = FlightSearchQuery("LHR", "SFO", date(2027, 7, 5))

    results = search_many(client, [query, query], passenger_count=5)

    assert len(results) == 1
    assert client.call_count == 1
