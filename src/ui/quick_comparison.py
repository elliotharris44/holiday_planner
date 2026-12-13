from dataclasses import dataclass
from datetime import date, timedelta
from src.airports.picker import expand_location_id


@dataclass(frozen=True)
class RouteComparisonQuery:
    origin: str
    destination: str
    departure_date: date


def parse_iata_codes(value: str) -> list[str]:
    codes = []
    for item in value.split(","):
        expanded = expand_location_id(item)
        for code in expanded.split(","):
            code = code.strip().upper()
            if not code:
                continue
            if len(code) != 3 or not code.isalpha():
                raise ValueError(f"Invalid IATA code: {item.strip()}")
            if code not in codes:
                codes.append(code)
    if not codes:
        raise ValueError("Enter at least one IATA airport code")
    return codes


def build_route_comparison_queries(
    origin: str,
    destinations: list[str],
    departure_date: date,
) -> tuple[RouteComparisonQuery, ...]:
    origin = expand_location_id(origin)
    if not origin or any(len(code) != 3 or not code.isalpha() for code in origin.split(",")):
        raise ValueError("Enter a valid origin airport")
    queries = []
    for destination in destinations:
        destination = expand_location_id(destination)
        if destination == origin:
            continue
        queries.append(
            RouteComparisonQuery(
                origin=origin,
                destination=destination,
                departure_date=departure_date,
            )
        )
    if not queries:
        raise ValueError("No distinct origin/destination routes remain")
    return tuple(queries)


def build_flexible_date_queries(
    origin: str,
    destinations: list[str],
    start_date: date,
    end_date: date,
) -> tuple[RouteComparisonQuery, ...]:
    if end_date < start_date:
        raise ValueError("Flexible end date must not precede start date")
    origin = expand_location_id(origin)
    queries: dict[tuple[str, str, date], RouteComparisonQuery] = {}
    current = start_date
    while current <= end_date:
        for destination in destinations:
            destination = expand_location_id(destination)
            if origin == destination:
                continue
            key = (origin, destination, current)
            queries.setdefault(
                key,
                RouteComparisonQuery(
                    origin=origin,
                    destination=destination,
                    departure_date=current,
                ),
            )
        current += timedelta(days=1)
    if not queries:
        raise ValueError("No flexible-date route combinations remain")
    return tuple(queries.values())
