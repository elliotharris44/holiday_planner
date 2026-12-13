import hashlib
import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path

from src.airports.catalogue import (
    Airport,
    AirportCatalogueError,
    find_nearest_iata,
)


EARTH_RADIUS_KM = 6371.0088
MAX_NEARBY_RADIUS_KM = 100_000.0


@dataclass(frozen=True)
class NearbyAirport:
    airport: Airport
    distance_km: float


def haversine_km(
    latitude_1: float,
    longitude_1: float,
    latitude_2: float,
    longitude_2: float,
) -> float:
    if not all(
        math.isfinite(value)
        for value in (latitude_1, longitude_1, latitude_2, longitude_2)
    ):
        raise AirportCatalogueError("coordinates must be finite")
    if not -90 <= latitude_1 <= 90 or not -90 <= latitude_2 <= 90:
        raise AirportCatalogueError("latitude must be between -90 and 90 degrees")
    if not -180 <= longitude_1 <= 180 or not -180 <= longitude_2 <= 180:
        raise AirportCatalogueError("longitude must be between -180 and 180 degrees")

    lat_1 = math.radians(latitude_1)
    lat_2 = math.radians(latitude_2)
    delta_lat = lat_2 - lat_1
    delta_lon = math.radians(longitude_2 - longitude_1)

    a = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat_1) * math.cos(lat_2) * math.sin(delta_lon / 2) ** 2
    )
    central_angle = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return EARTH_RADIUS_KM * central_angle


def _catalogue_version(project_root: Path) -> str:
    catalogue_path = Path(project_root) / "data" / "airports" / "airport_catalogue.json"
    if not catalogue_path.is_file():
        return "missing"
    stat = catalogue_path.stat()
    return f"{stat.st_mtime_ns}:{stat.st_size}"


def _cache_key(
    origin: str,
    radius_km: float,
    airport_types: tuple[str, ...],
    countries: tuple[str, ...],
    catalogue_version: str,
) -> str:
    raw = json.dumps(
        {
            "origin": origin,
            "radius_km": radius_km,
            "airport_types": airport_types,
            "countries": countries,
            "catalogue_version": catalogue_version,
        },
        sort_keys=True,
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _read_cache(
    cache_path: Path,
    cache_key: str,
) -> list[NearbyAirport] | None:
    if not cache_path.is_file():
        return None
    try:
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
        cached = payload.get(cache_key)
        if not isinstance(cached, list):
            return None
        result = []
        for row in cached:
            airport = Airport(**row["airport"])
            result.append(NearbyAirport(airport=airport, distance_km=row["distance_km"]))
        return result
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError):
        return None


def _write_cache(
    cache_path: Path,
    cache_key: str,
    nearby: list[NearbyAirport],
) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {}
    if cache_path.is_file():
        try:
            existing = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(existing, dict):
                payload = existing
        except (OSError, json.JSONDecodeError):
            payload = {}
    payload[cache_key] = [
        {"airport": asdict(result.airport), "distance_km": result.distance_km}
        for result in nearby
    ]
    cache_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def find_nearby_airports(
    iata_code: str,
    project_root: Path,
    radius_km: float = 1000.0,
    airport_types: tuple[str, ...] = (),
    countries: tuple[str, ...] = (),
    use_cache: bool = True,
) -> list[NearbyAirport]:
    code = iata_code.strip().upper()
    if len(code) != 3 or not code.isalpha():
        raise AirportCatalogueError("IATA code must be exactly three letters")
    if not math.isfinite(radius_km) or radius_km <= 0:
        raise AirportCatalogueError("radius_km must be a positive finite number")
    if radius_km > MAX_NEARBY_RADIUS_KM:
        raise AirportCatalogueError(
            f"radius_km cannot exceed {MAX_NEARBY_RADIUS_KM:g} km"
        )

    normalised_types = tuple(sorted({value.strip().lower() for value in airport_types if value.strip()}))
    normalised_countries = tuple(sorted({value.strip().upper() for value in countries if value.strip()}))
    root = Path(project_root)
    origin = find_nearest_iata(code, root)
    key = _cache_key(
        code,
        radius_km,
        normalised_types,
        normalised_countries,
        _catalogue_version(root),
    )
    cache_path = root / "data" / "airports" / "nearby_cache.json"
    if use_cache:
        cached = _read_cache(cache_path, key)
        if cached is not None:
            return cached

    from src.airports.catalogue import load_airport_catalogue

    airports = load_airport_catalogue(root)
    latitude_delta = radius_km / (EARTH_RADIUS_KM * math.pi / 180)
    cos_origin = max(abs(math.cos(math.radians(origin.latitude_deg))), 0.01)
    longitude_delta = min(
        180.0,
        radius_km / (EARTH_RADIUS_KM * math.pi / 180 * cos_origin),
    )

    nearby: list[NearbyAirport] = []
    for candidate in airports.values():
        if candidate.iata_code == origin.iata_code:
            continue
        if normalised_types and candidate.airport_type not in normalised_types:
            continue
        if normalised_countries and candidate.iso_country not in normalised_countries:
            continue

        latitude_difference = abs(candidate.latitude_deg - origin.latitude_deg)
        if latitude_difference > latitude_delta:
            continue

        longitude_difference = abs(candidate.longitude_deg - origin.longitude_deg)
        if longitude_difference > 180:
            longitude_difference = 360 - longitude_difference
        if longitude_difference > longitude_delta:
            continue

        distance_km = haversine_km(
            origin.latitude_deg,
            origin.longitude_deg,
            candidate.latitude_deg,
            candidate.longitude_deg,
        )
        if distance_km <= radius_km:
            nearby.append(NearbyAirport(airport=candidate, distance_km=distance_km))

    nearby.sort(key=lambda result: (result.distance_km, result.airport.iata_code))
    if use_cache:
        _write_cache(cache_path, key, nearby)
    return nearby
