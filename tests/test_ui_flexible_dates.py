from datetime import date

import pytest

from src.ui.flexible_dates import rank_flexible_date_results
from src.ui.quick_comparison import build_flexible_date_queries


def test_flexible_dates_create_exact_date_queries_without_duplicates():
    queries = build_flexible_date_queries(
        "lhr",
        ["zag", "ZAG", "dbv"],
        date(2027, 7, 23),
        date(2027, 7, 25),
    )

    assert len(queries) == 6
    assert queries[0].origin == "LHR"
    assert queries[0].destination == "ZAG"
    assert queries[0].departure_date == date(2027, 7, 23)
    assert len({
        (query.origin, query.destination, query.departure_date)
        for query in queries
    }) == 6


def test_flexible_dates_reject_invalid_window():
    with pytest.raises(ValueError, match="end date"):
        build_flexible_date_queries(
            "LHR",
            ["ZAG"],
            date(2027, 7, 25),
            date(2027, 7, 23),
        )


def test_flexible_results_rank_by_price_duration_then_stops():
    rows = [
        {
            "Date": "2027-07-24",
            "cheapest_price": "800",
            "duration_minutes": 400,
            "stops": 1,
            "offers": ["offer"],
        },
        {
            "Date": "2027-07-23",
            "cheapest_price": "800",
            "duration_minutes": 350,
            "stops": 2,
            "offers": ["offer"],
        },
        {
            "Date": "2027-07-25",
            "cheapest_price": "700",
            "duration_minutes": 500,
            "stops": 2,
            "offers": ["offer"],
        },
    ]

    ranked = rank_flexible_date_results(rows)

    assert ranked[0]["Date"] == "2027-07-25"
