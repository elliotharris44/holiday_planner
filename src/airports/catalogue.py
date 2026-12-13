import csv
import json
import math
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

import httpx


OURAIRPORTS_URL = "https://ourairports.com/data/airports.csv"
EXCLUDED_TYPES = {"closed", "heliport", "seaplane_base"}


class AirportCatalogueError(ValueError):
    pass


class AirportNotFoundError(AirportCatalogueError):
    pass


@dataclass(frozen=True)
class Airport:
    ident: str
    iata_code: str
    name: str
    airport_type: str
    latitude_deg: float
    longitude_deg: float
    iso_country: str
    iso_region: str
    municipality: str


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def download_airports(
    project_root: Path,
    url: str = OURAIRPORTS_URL,
    timeout_seconds: float = 30.0,
) -> Path:
    root = Path(project_root)
    raw_dir = root / "data" / "airports" / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    destination = raw_dir / f"airports_{utc_timestamp()}.csv"

    try:
        with httpx.stream(
            "GET",
            url,
            headers={"User-Agent": "Americas-Holiday-Optimiser/1.0"},
            timeout=timeout_seconds,
            follow_redirects=True,
        ) as response:
            response.raise_for_status()
            with destination.open("wb") as output:
                for chunk in response.iter_bytes():
                    output.write(chunk)
    except (httpx.HTTPError, OSError) as exc:
        destination.unlink(missing_ok=True)
        raise AirportCatalogueError(
            f"could not download the airport catalogue from {url}: {exc}"
        ) from exc

    if destination.stat().st_size == 0:
        destination.unlink(missing_ok=True)
        raise AirportCatalogueError("downloaded airport catalogue was empty")
    return destination


def _valid_coordinates(row: dict[str, str]) -> tuple[float, float]:
    try:
        latitude = float(row["latitude_deg"])
        longitude = float(row["longitude_deg"])
    except (KeyError, TypeError, ValueError) as exc:
        raise AirportCatalogueError("airport has invalid coordinates") from exc
    if not math.isfinite(latitude) or not math.isfinite(longitude):
        raise AirportCatalogueError("airport has non-finite coordinates")
    if not -90.0 <= latitude <= 90.0 or not -180.0 <= longitude <= 180.0:
        raise AirportCatalogueError("airport coordinates are outside valid ranges")
    return latitude, longitude


def import_airports_csv(
    csv_path: Path,
    project_root: Path,
) -> tuple[Path, int]:
    source = Path(csv_path)
    root = Path(project_root)
    if not source.is_file():
        raise AirportCatalogueError(f"airport CSV not found: {source}")

    airports: list[Airport] = []
    try:
        with source.open("r", encoding="utf-8-sig", newline="") as input_file:
            reader = csv.DictReader(input_file)
            required = {
                "ident",
                "iata_code",
                "type",
                "name",
                "latitude_deg",
                "longitude_deg",
                "iso_country",
                "iso_region",
                "municipality",
            }
            if reader.fieldnames is None or not required.issubset(reader.fieldnames):
                raise AirportCatalogueError(
                    "airport CSV is missing required OurAirports columns"
                )

            for row in reader:
                iata_code = (row.get("iata_code") or "").strip().upper()
                airport_type = (row.get("type") or "").strip().lower()
                if (
                    not iata_code
                    or len(iata_code) != 3
                    or not iata_code.isalpha()
                    or airport_type in EXCLUDED_TYPES
                ):
                    continue
                latitude, longitude = _valid_coordinates(row)
                airports.append(
                    Airport(
                        ident=(row.get("ident") or "").strip(),
                        iata_code=iata_code,
                        name=(row.get("name") or "").strip(),
                        airport_type=airport_type,
                        latitude_deg=latitude,
                        longitude_deg=longitude,
                        iso_country=(row.get("iso_country") or "").strip(),
                        iso_region=(row.get("iso_region") or "").strip(),
                        municipality=(row.get("municipality") or "").strip(),
                    )
                )
    except (OSError, csv.Error) as exc:
        raise AirportCatalogueError(f"could not read airport CSV: {exc}") from exc

    airports.sort(key=lambda airport: airport.iata_code)
    unique_airports: dict[str, Airport] = {}
    for airport in airports:
        unique_airports.setdefault(airport.iata_code, airport)

    import_dir = root / "data" / "airports"
    import_dir.mkdir(parents=True, exist_ok=True)
    import_timestamp = utc_timestamp()
    catalogue_path = import_dir / f"airport_catalogue_{import_timestamp}.json"
    current_path = import_dir / "airport_catalogue.json"
    payload = {
        "provenance": {
            "source": "OurAirports",
            "source_url": OURAIRPORTS_URL,
            "raw_csv": str(source),
            "downloaded_or_imported_at": datetime.now(timezone.utc).isoformat(),
            "excluded_types": sorted(EXCLUDED_TYPES),
        },
        "airports": [asdict(airport) for airport in unique_airports.values()],
    }

    for path in (catalogue_path, current_path):
        with path.open("w", encoding="utf-8") as output:
            json.dump(payload, output, indent=2, ensure_ascii=False)
            output.write("\n")
    return catalogue_path, len(unique_airports)


def load_airport_catalogue(project_root: Path) -> dict[str, Airport]:
    catalogue_path = Path(project_root) / "data" / "airports" / "airport_catalogue.json"
    if not catalogue_path.is_file():
        raise AirportCatalogueError(
            f"airport catalogue not found: {catalogue_path}. "
            "Run the airport catalogue import first."
        )

    try:
        with catalogue_path.open("r", encoding="utf-8") as input_file:
            payload = json.load(input_file)
        return {
            row["iata_code"]: Airport(**row)
            for row in payload["airports"]
        }
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise AirportCatalogueError(
            f"could not load airport catalogue: {exc}"
        ) from exc


def find_nearest_iata(
    iata_code: str,
    project_root: Path,
) -> Airport:
    code = iata_code.strip().upper()
    if len(code) != 3 or not code.isalpha():
        raise AirportCatalogueError("IATA code must be exactly three letters")
    airports = load_airport_catalogue(project_root)
    try:
        return airports[code]
    except KeyError as exc:
        raise AirportNotFoundError(f"no usable IATA airport found for {code}") from exc
