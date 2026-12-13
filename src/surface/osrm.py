import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from src.airports.catalogue import AirportCatalogueError, find_nearest_iata
from src.airports.nearby import haversine_km


OSRM_SERVER = "https://router.project-osrm.org"
PUBLIC_PROVIDER = "FOSSGIS public OSRM prototype"
MAX_SHORTLIST_DISTANCE_KM = 2000.0
CACHE_EXPIRY_DAYS = 30


class OSRMError(RuntimeError):
    pass


@dataclass(frozen=True)
class SurfaceRoute:
    origin_iata: str
    destination_iata: str
    distance_km: float | None
    duration_minutes: float | None
    status: str
    provider: str
    queried_at: str
    cache_status: str
    source_date: str | None = None
    attribution: str = "OpenStreetMap contributors"
    estimated_cost_gbp: float | None = None
    cost_currency: str | None = None


def utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _cache_path(project_root: Path) -> Path:
    return Path(project_root) / "data" / "surface" / "osrm_cache.sqlite"


def _connect(project_root: Path) -> sqlite3.Connection:
    path = _cache_path(project_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS routes (
            origin_iata TEXT NOT NULL,
            destination_iata TEXT NOT NULL,
            profile TEXT NOT NULL,
            distance_metres REAL,
            duration_seconds REAL,
            status TEXT NOT NULL,
            queried_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            source_date TEXT,
            PRIMARY KEY (origin_iata, destination_iata, profile)
        )
        """
    )
    return connection


def _read_cache(
    project_root: Path,
    origin: str,
    destination: str,
) -> SurfaceRoute | None:
    with _connect(project_root) as connection:
        row = connection.execute(
            """
            SELECT distance_metres, duration_seconds, status, queried_at,
                   expires_at, source_date
            FROM routes
            WHERE origin_iata = ? AND destination_iata = ? AND profile = 'driving'
            """,
            (origin, destination),
        ).fetchone()
    if row is None:
        return None

    distance_metres, duration_seconds, status, queried_at, expires_at, source_date = row
    if datetime.fromisoformat(expires_at) <= datetime.now(timezone.utc):
        cache_status = "stale"
    else:
        cache_status = "cache_hit"

    return SurfaceRoute(
        origin_iata=origin,
        destination_iata=destination,
        distance_km=(
            float(distance_metres) / 1000.0
            if distance_metres is not None
            else None
        ),
        duration_minutes=(
            float(duration_seconds) / 60.0
            if duration_seconds is not None
            else None
        ),
        status=status,
        provider=PUBLIC_PROVIDER,
        queried_at=queried_at,
        cache_status=cache_status,
        source_date=source_date,
    )


def _write_cache(
    project_root: Path,
    origin: str,
    destination: str,
    route: SurfaceRoute,
) -> None:
    queried = datetime.now(timezone.utc)
    expires = queried + timedelta(days=CACHE_EXPIRY_DAYS)
    with _connect(project_root) as connection:
        connection.execute(
            """
            INSERT OR REPLACE INTO routes (
                origin_iata, destination_iata, profile, distance_metres,
                duration_seconds, status, queried_at, expires_at, source_date
            ) VALUES (?, ?, 'driving', ?, ?, ?, ?, ?, ?)
            """,
            (
                origin,
                destination,
                route.distance_km * 1000 if route.distance_km is not None else None,
                route.duration_minutes * 60 if route.duration_minutes is not None else None,
                route.status,
                queried.isoformat(),
                expires.isoformat(),
                route.source_date,
            ),
        )


def get_surface_route(
    project_root: Path,
    origin_iata: str,
    destination_iata: str,
    timeout_seconds: float = 15.0,
    allow_expired_cache: bool = True,
    max_straight_line_km: float = MAX_SHORTLIST_DISTANCE_KM,
) -> SurfaceRoute:
    origin = origin_iata.strip().upper()
    destination = destination_iata.strip().upper()
    if (
        len(origin) != 3
        or not origin.isalpha()
        or len(destination) != 3
        or not destination.isalpha()
    ):
        raise OSRMError("origin and destination must be three-letter IATA codes")
    if origin == destination:
        raise OSRMError("surface route origin and destination must be different")

    root = Path(project_root)
    try:
        origin_airport = find_nearest_iata(origin, root)
        destination_airport = find_nearest_iata(destination, root)
    except AirportCatalogueError as exc:
        raise OSRMError(str(exc)) from exc

    straight_line_km = haversine_km(
        origin_airport.latitude_deg,
        origin_airport.longitude_deg,
        destination_airport.latitude_deg,
        destination_airport.longitude_deg,
    )
    if not 0 < max_straight_line_km <= MAX_SHORTLIST_DISTANCE_KM:
        raise OSRMError(
            f"straight-line limit must be positive and no more than "
            f"{MAX_SHORTLIST_DISTANCE_KM:g} km"
        )
    if straight_line_km > max_straight_line_km:
        raise OSRMError(
            f"{origin}->{destination} is {straight_line_km:.1f} km straight-line; "
            f"the public-OSRM prototype rejects pairs beyond "
            f"{max_straight_line_km:g} km"
        )

    cached = _read_cache(root, origin, destination)
    if cached is not None:
        if cached.cache_status == "cache_hit":
            return cached

    url = (
        f"{OSRM_SERVER}/route/v1/driving/"
        f"{origin_airport.longitude_deg},{origin_airport.latitude_deg};"
        f"{destination_airport.longitude_deg},{destination_airport.latitude_deg}"
    )
    try:
        with httpx.Client(timeout=timeout_seconds, follow_redirects=True) as client:
            response = client.get(
                url,
                headers={"User-Agent": "Americas-Holiday-Optimiser/1.0"},
                params={"overview": "false", "steps": "false"},
            )
            response.raise_for_status()
            payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        fallback = cached
        if fallback is not None:
            return SurfaceRoute(
                origin_iata=fallback.origin_iata,
                destination_iata=fallback.destination_iata,
                distance_km=fallback.distance_km,
                duration_minutes=fallback.duration_minutes,
                status=fallback.status,
                provider=fallback.provider,
                queried_at=fallback.queried_at,
                cache_status="stale_fallback",
                source_date=fallback.source_date,
            )
        route = SurfaceRoute(
            origin_iata=origin,
            destination_iata=destination,
            distance_km=None,
            duration_minutes=None,
            status=f"unknown - OSRM request failed: {exc}",
            provider=PUBLIC_PROVIDER,
            queried_at=utc_iso(),
            cache_status="miss",
            source_date=None,
        )
        _write_cache(root, origin, destination, route)
        return route

    routes = payload.get("routes") if isinstance(payload, dict) else None
    if not routes:
        route = SurfaceRoute(
            origin_iata=origin,
            destination_iata=destination,
            distance_km=None,
            duration_minutes=None,
            status="unknown - no route returned",
            provider=PUBLIC_PROVIDER,
            queried_at=utc_iso(),
            cache_status="miss",
            source_date=utc_iso(),
        )
        _write_cache(root, origin, destination, route)
        return route

    try:
        distance_metres = float(routes[0]["distance"])
        duration_seconds = float(routes[0]["duration"])
    except (KeyError, TypeError, ValueError) as exc:
        raise OSRMError(f"OSRM returned an invalid route response: {exc}") from exc

    route = SurfaceRoute(
        origin_iata=origin,
        destination_iata=destination,
        distance_km=distance_metres / 1000.0,
        duration_minutes=duration_seconds / 60.0,
        status="route_found",
        provider=PUBLIC_PROVIDER,
        queried_at=utc_iso(),
        cache_status="network",
        source_date=utc_iso(),
    )
    _write_cache(root, origin, destination, route)
    return route
