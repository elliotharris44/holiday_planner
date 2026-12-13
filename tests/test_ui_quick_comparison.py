from datetime import date

import pytest

from src.ui.quick_comparison import (
    build_route_comparison_queries,
    parse_iata_codes,
)


def test_parse_iata_codes_deduplicates_and_normalizes():
    assert parse_iata_codes("zag, DBV, zag") == ["ZAG", "DBV"]


def test_parse_iata_codes_expands_city_aggregates():
    assert parse_iata_codes("London,ZAG") == [
        "LHR",
        "LGW",
        "LCY",
        "STN",
        "LTN",
        "SEN",
        "ZAG",
    ]


def test_parse_iata_codes_rejects_invalid_code():
    with pytest.raises(ValueError, match="Invalid IATA"):
        parse_iata_codes("ZAG,NotAPlace")


def test_build_route_queries_uses_exact_date_and_removes_origin():
    queries = build_route_comparison_queries(
        "lhr",
        ["ZAG", "DBV", "LHR"],
        date(2027, 7, 23),
    )

    assert [(query.origin, query.destination) for query in queries] == [
        ("LHR", "ZAG"),
        ("LHR", "DBV"),
    ]
