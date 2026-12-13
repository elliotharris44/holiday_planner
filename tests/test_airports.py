import csv
import json

import pytest

from src.airports.catalogue import (
    AirportCatalogueError,
    AirportNotFoundError,
    find_nearest_iata,
    import_airports_csv,
)
from src.airports.nearby import find_nearby_airports, haversine_km
from src.surface.osrm import OSRMError, get_surface_route


def write_airport_csv(path, rows):
    fieldnames = [
        "ident",
        "iata_code",
        "type",
        "name",
        "latitude_deg",
        "longitude_deg",
        "iso_country",
        "iso_region",
        "municipality",
    ]
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def test_imports_known_airports_and_excludes_unusable_types(tmp_path):
    source = tmp_path / "airports.csv"
    write_airport_csv(
        source,
        [
            {
                "ident": "KSFO",
                "iata_code": "SFO",
                "type": "large_airport",
                "name": "San Francisco International Airport",
                "latitude_deg": "37.61899948",
                "longitude_deg": "-122.375",
                "iso_country": "US",
                "iso_region": "US-CA",
                "municipality": "San Francisco",
            },
            {
                "ident": "MMMX",
                "iata_code": "MEX",
                "type": "large_airport",
                "name": "Benito Juarez International Airport",
                "latitude_deg": "19.4363",
                "longitude_deg": "-99.0721",
                "iso_country": "MX",
                "iso_region": "MX-CMX",
                "municipality": "Mexico City",
            },
            {
                "ident": "closed",
                "iata_code": "ABC",
                "type": "closed",
                "name": "Closed Airport",
                "latitude_deg": "10",
                "longitude_deg": "10",
                "iso_country": "XX",
                "iso_region": "XX-XX",
                "municipality": "Nowhere",
            },
        ],
    )

    _, count = import_airports_csv(source, tmp_path)

    assert count == 2
    airport = find_nearest_iata("SFO", tmp_path)
    assert airport.name == "San Francisco International Airport"
    assert airport.iso_region == "US-CA"
    with pytest.raises(AirportNotFoundError):
        find_nearest_iata("ABC", tmp_path)


def test_import_rejects_out_of_range_coordinates(tmp_path):
    source = tmp_path / "airports.csv"
    write_airport_csv(
        source,
        [
            {
                "ident": "TEST",
                "iata_code": "BAD",
                "type": "small_airport",
                "name": "Bad Coordinates Airport",
                "latitude_deg": "91",
                "longitude_deg": "0",
                "iso_country": "XX",
                "iso_region": "XX-XX",
                "municipality": "Test",
            }
        ],
    )

    with pytest.raises(AirportCatalogueError, match="outside valid ranges"):
        import_airports_csv(source, tmp_path)


def test_catalogue_payload_records_provenance(tmp_path):
    source = tmp_path / "airports.csv"
    write_airport_csv(
        source,
        [
            {
                "ident": "EGLL",
                "iata_code": "LHR",
                "type": "large_airport",
                "name": "London Heathrow Airport",
                "latitude_deg": "51.4706",
                "longitude_deg": "-0.461941",
                "iso_country": "GB",
                "iso_region": "GB-ENG",
                "municipality": "London",
            }
        ],
    )

    catalogue_path, _ = import_airports_csv(source, tmp_path)
    payload = json.loads(catalogue_path.read_text(encoding="utf-8"))

    assert payload["provenance"]["source"] == "OurAirports"
    assert payload["provenance"]["source_url"].startswith("https://")


def test_haversine_calculates_one_degree_near_the_equator():
    distance = haversine_km(0, 0, 0, 1)

    assert 110.0 < distance < 112.0


def test_nearby_finder_filters_and_sorts(tmp_path):
    source = tmp_path / "airports.csv"
    write_airport_csv(
        source,
        [
            {
                "ident": "A",
                "iata_code": "AAA",
                "type": "large_airport",
                "name": "Origin",
                "latitude_deg": "0",
                "longitude_deg": "0",
                "iso_country": "US",
                "iso_region": "US-XX",
                "municipality": "Origin",
            },
            {
                "ident": "B",
                "iata_code": "BBB",
                "type": "medium_airport",
                "name": "Nearby",
                "latitude_deg": "0",
                "longitude_deg": "1",
                "iso_country": "US",
                "iso_region": "US-XX",
                "municipality": "Nearby",
            },
            {
                "ident": "C",
                "iata_code": "CCC",
                "type": "medium_airport",
                "name": "Foreign",
                "latitude_deg": "0",
                "longitude_deg": "0.5",
                "iso_country": "MX",
                "iso_region": "MX-XX",
                "municipality": "Foreign",
            },
            {
                "ident": "D",
                "iata_code": "DDD",
                "type": "small_airport",
                "name": "Far",
                "latitude_deg": "0",
                "longitude_deg": "20",
                "iso_country": "US",
                "iso_region": "US-XX",
                "municipality": "Far",
            },
        ],
    )
    import_airports_csv(source, tmp_path)

    nearby = find_nearby_airports(
        "AAA",
        tmp_path,
        radius_km=200,
        airport_types=("medium_airport",),
        countries=("US",),
    )

    assert [result.airport.iata_code for result in nearby] == ["BBB"]
    assert 110 < nearby[0].distance_km < 112


def test_nearby_results_are_cached(tmp_path):
    source = tmp_path / "airports.csv"
    write_airport_csv(
        source,
        [
            {
                "ident": "A",
                "iata_code": "AAA",
                "type": "large_airport",
                "name": "Origin",
                "latitude_deg": "0",
                "longitude_deg": "0",
                "iso_country": "US",
                "iso_region": "US-XX",
                "municipality": "Origin",
            },
            {
                "ident": "B",
                "iata_code": "BBB",
                "type": "medium_airport",
                "name": "Nearby",
                "latitude_deg": "0",
                "longitude_deg": "1",
                "iso_country": "US",
                "iso_region": "US-XX",
                "municipality": "Nearby",
            },
        ],
    )
    import_airports_csv(source, tmp_path)

    first = find_nearby_airports("AAA", tmp_path, radius_km=200)
    second = find_nearby_airports("AAA", tmp_path, radius_km=200)

    assert first == second
    assert (tmp_path / "data" / "airports" / "nearby_cache.json").is_file()


def test_surface_route_uses_osrm_and_caches_result(tmp_path, monkeypatch):
    source = tmp_path / "airports.csv"
    write_airport_csv(
        source,
        [
            {
                "ident": "KSFO",
                "iata_code": "SFO",
                "type": "large_airport",
                "name": "San Francisco International",
                "latitude_deg": "37.618999",
                "longitude_deg": "-122.375",
                "iso_country": "US",
                "iso_region": "US-CA",
                "municipality": "San Francisco",
            },
            {
                "ident": "KOAK",
                "iata_code": "OAK",
                "type": "large_airport",
                "name": "Oakland Airport",
                "latitude_deg": "37.721278",
                "longitude_deg": "-122.220722",
                "iso_country": "US",
                "iso_region": "US-CA",
                "municipality": "Oakland",
            },
        ],
    )
    import_airports_csv(source, tmp_path)

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"routes": [{"distance": 25000.0, "duration": 1800.0}]}

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, *args, **kwargs):
            return FakeResponse()

    monkeypatch.setattr("src.surface.osrm.httpx.Client", FakeClient)

    first = get_surface_route(tmp_path, "SFO", "OAK")
    second = get_surface_route(tmp_path, "SFO", "OAK")

    assert first.status == "route_found"
    assert first.distance_km == 25.0
    assert first.duration_minutes == 30.0
    assert second.cache_status == "cache_hit"
    assert (tmp_path / "data" / "surface" / "osrm_cache.sqlite").is_file()


def test_surface_route_rejects_distant_pair_before_network(tmp_path):
    source = tmp_path / "airports.csv"
    write_airport_csv(
        source,
        [
            {
                "ident": "LHR",
                "iata_code": "LHR",
                "type": "large_airport",
                "name": "London Heathrow",
                "latitude_deg": "51.4706",
                "longitude_deg": "-0.461941",
                "iso_country": "GB",
                "iso_region": "GB-ENG",
                "municipality": "London",
            },
            {
                "ident": "MEX",
                "iata_code": "MEX",
                "type": "large_airport",
                "name": "Mexico City",
                "latitude_deg": "19.4363",
                "longitude_deg": "-99.0721",
                "iso_country": "MX",
                "iso_region": "MX-CMX",
                "municipality": "Mexico City",
            },
        ],
    )
    import_airports_csv(source, tmp_path)

    with pytest.raises(OSRMError, match="rejects pairs beyond"):
        get_surface_route(tmp_path, "LHR", "MEX")


def test_surface_route_honours_configurable_internal_limit(tmp_path):
    source = tmp_path / "airports.csv"
    write_airport_csv(
        source,
        [
            {
                "ident": "AAA",
                "iata_code": "AAA",
                "type": "large_airport",
                "name": "Airport A",
                "latitude_deg": "51.4706",
                "longitude_deg": "-0.461941",
                "iso_country": "GB",
                "iso_region": "GB-ENG",
                "municipality": "London",
            },
            {
                "ident": "BBB",
                "iata_code": "BBB",
                "type": "large_airport",
                "name": "Airport B",
                "latitude_deg": "49.0",
                "longitude_deg": "-0.46",
                "iso_country": "GB",
                "iso_region": "GB-ENG",
                "municipality": "Test",
            },
        ],
    )
    import_airports_csv(source, tmp_path)

    with pytest.raises(OSRMError, match="beyond 200 km"):
        get_surface_route(
            tmp_path,
            "AAA",
            "BBB",
            max_straight_line_km=200,
        )
