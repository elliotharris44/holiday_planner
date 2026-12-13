from pathlib import Path

from src.airports.catalogue import load_airport_catalogue


AGGREGATE_LOCATIONS = {
    "London": ("LHR", "LGW", "LCY", "STN", "LTN", "SEN"),
    "New York": ("JFK", "LGA", "EWR"),
    "SF Bay": ("SFO", "OAK", "SJC"),
    "LA Area": ("LAX", "BUR", "LGB", "SNA"),
    "Paris": ("CDG", "ORY", "BVA"),
    "Tokyo": ("HND", "NRT"),
    "Mexico City": ("MEX", "NLU"),
}

COUNTRY_NAMES = {
    "AR": "Argentina",
    "AT": "Austria",
    "AW": "Aruba",
    "BB": "Barbados",
    "BS": "Bahamas",
    "BZ": "Belize",
    "BO": "Bolivia",
    "CL": "Chile",
    "CO": "Colombia",
    "CR": "Costa Rica",
    "CU": "Cuba",
    "DK": "Denmark",
    "DO": "Dominican Republic",
    "EC": "Ecuador",
    "FI": "Finland",
    "GR": "Greece",
    "GT": "Guatemala",
    "HN": "Honduras",
    "HU": "Hungary",
    "IS": "Iceland",
    "JM": "Jamaica",
    "KY": "Cayman Islands",
    "LU": "Luxembourg",
    "NO": "Norway",
    "PA": "Panama",
    "PE": "Peru",
    "PH": "Philippines",
    "PL": "Poland",
    "PR": "Puerto Rico",
    "PY": "Paraguay",
    "RO": "Romania",
    "SE": "Sweden",
    "SG": "Singapore",
    "SR": "Suriname",
    "SV": "El Salvador",
    "TT": "Trinidad and Tobago",
    "UY": "Uruguay",
    "VE": "Venezuela",
    "GB": "United Kingdom",
    "US": "United States",
    "MX": "Mexico",
    "FR": "France",
    "DE": "Germany",
    "ES": "Spain",
    "IT": "Italy",
    "JP": "Japan",
    "HR": "Croatia",
    "TR": "Turkey",
    "CA": "Canada",
    "BR": "Brazil",
    "AU": "Australia",
    "NZ": "New Zealand",
    "IE": "Ireland",
    "PT": "Portugal",
    "NL": "Netherlands",
    "BE": "Belgium",
}


def expand_location_id(value: str) -> str:
    code = value.strip().upper()
    aggregate = next(
        (
            name
            for name in AGGREGATE_LOCATIONS
            if name.upper() == code
        ),
        None,
    )
    if aggregate:
        return ",".join(AGGREGATE_LOCATIONS[aggregate])
    return code


def airport_options(
    project_root: Path,
    *,
    include_aggregates: bool = True,
    country_code: str | None = None,
    large_airports_only: bool = False,
) -> list[str]:
    airports = load_airport_catalogue(project_root)
    options: list[str] = []

    if include_aggregates:
        for aggregate, codes in AGGREGATE_LOCATIONS.items():
            available = tuple(
                code
                for code in codes
                if code in airports
                and (
                    not large_airports_only
                    or airports[code].airport_type == "large_airport"
                )
            )
            if available:
                options.append(
                    f"{aggregate} - {', '.join(available)}"
                )

    for code, airport in airports.items():
        if country_code and airport.iso_country != country_code:
            continue
        if large_airports_only and airport.airport_type != "large_airport":
            continue
        country_name = COUNTRY_NAMES.get(
            airport.iso_country,
            airport.iso_country,
        )
        label = (
            f"{code} - {airport.municipality or 'Unknown city'}, "
            f"{airport.name} - {country_name}"
        )
        options.append(label)
    return options


def option_to_location(option: str) -> str:
    return option.split(" - ", 1)[0].strip()


def country_name(country_code: str) -> str:
    return COUNTRY_NAMES.get(country_code.strip().upper(), country_code)


def country_options(project_root: Path) -> list[str]:
    airports = load_airport_catalogue(project_root)
    return sorted(
        {airport.iso_country for airport in airports.values() if airport.iso_country}
    )
