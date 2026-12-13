from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


TRIP_CONFIG = {
    "year": 2027,
    "date_window": {
        "earliest_departure": "2027-07-05",
        "latest_return": "2027-08-31",
    },
    "passengers": 5,
    "currency": "GBP",
    "origin_airports": ["LHR", "LGW", "STN", "LTN", "MAN", "BHX"],
    "destinations": {
        "southwest_usa": {
            "airports": ["SFO", "OAK", "SJC", "LAX", "LAS", "SAN"],
            "arrival_airports": ["SFO", "OAK", "SJC", "LAX", "LAS", "SAN"],
            "departure_airports": ["SFO", "OAK", "SJC", "LAX", "LAS", "SAN", "PHX"],
            "permitted_airport_transfers": [
                {"arrival_airport": "SFO", "departure_airport": "PHX"}
            ],
            "preferred_duration_days": 14,
            "nearby_airport_radius_km": 300,
            "nearby_airport_types": ["large_airport"],
            "nearby_country_codes": ["US"],
        },
        "mexico": {
            "airports": ["MEX", "NLU"],
            "arrival_airports": ["MEX", "NLU"],
            "departure_airports": ["MEX", "NLU"],
            "permitted_airport_transfers": [],
            "preferred_duration_days": 7,
            "nearby_airport_radius_km": 300,
            "nearby_airport_types": ["large_airport"],
            "nearby_country_codes": ["MX"],
        },
    },
    "stopover": {
        "enabled": True,
        "minimum_days": 0,
        "maximum_days": 3,
        "airports": [],
    },
    "flight_preferences": {
        "cabin": "economy",
        "maximum_connections": 2,
    },
    "route_orders": [
        ["southwest_usa", "mexico"],
        ["mexico", "southwest_usa"],
    ],
    "budget": {
        "target_per_person_gbp": 2000,
        "upper_planning_limit_per_person_gbp": 3000,
    },
    "surface_preferences": {
        "maximum_straight_line_km": 300,
        "maximum_road_distance_km": 300,
        "maximum_road_duration_minutes": 240,
        "excluded_airport_pairs": [],
    },
}


class DateWindow(BaseModel):
    earliest_departure: date
    latest_return: date

    @field_validator("latest_return")
    @classmethod
    def return_must_follow_departure(cls, latest_return: date, info):
        earliest = info.data.get("earliest_departure")
        if earliest and latest_return < earliest:
            raise ValueError("latest_return must not precede earliest_departure")
        return latest_return


class AirportTransfer(BaseModel):
    arrival_airport: str
    departure_airport: str


class SurfacePreferences(BaseModel):
    maximum_straight_line_km: float = Field(default=300, gt=0)
    maximum_road_distance_km: float = Field(default=300, gt=0)
    maximum_road_duration_minutes: float = Field(default=240, gt=0)
    excluded_airport_pairs: list[AirportTransfer] = Field(default_factory=list)

    @field_validator("excluded_airport_pairs")
    @classmethod
    def validate_excluded_pairs(cls, pairs):
        seen: set[tuple[str, str]] = set()
        for pair in pairs:
            normalised = (
                pair.arrival_airport.upper(),
                pair.departure_airport.upper(),
            )
            if len(normalised[0]) != 3 or not normalised[0].isalpha():
                raise ValueError("excluded airport pairs must use IATA codes")
            if len(normalised[1]) != 3 or not normalised[1].isalpha():
                raise ValueError("excluded airport pairs must use IATA codes")
            if normalised[0] == normalised[1]:
                raise ValueError("excluded airport pairs must use different airports")
            if normalised in seen:
                raise ValueError("excluded airport pairs must be unique")
            seen.add(normalised)
        return pairs

    def is_excluded(self, origin: str, destination: str) -> bool:
        pair = (origin.upper(), destination.upper())
        return pair in {
            (
                excluded.arrival_airport.upper(),
                excluded.departure_airport.upper(),
            )
            for excluded in self.excluded_airport_pairs
        }


class DestinationConfig(BaseModel):
    airports: list[str]
    arrival_airports: list[str] | None = None
    departure_airports: list[str] | None = None
    permitted_airport_transfers: list[AirportTransfer] = Field(default_factory=list)
    preferred_duration_days: int = Field(ge=1)
    nearby_airport_radius_km: float = Field(default=300, gt=0)
    nearby_airport_types: list[str] = Field(
        default_factory=lambda: ["large_airport"]
    )
    nearby_country_codes: list[str] = Field(default_factory=list)

    @property
    def entry_airports(self) -> list[str]:
        return (
            self.arrival_airports
            if self.arrival_airports is not None
            else self.airports
        )

    @property
    def exit_airports(self) -> list[str]:
        return (
            self.departure_airports
            if self.departure_airports is not None
            else self.airports
        )

    @model_validator(mode="after")
    def validate_airport_choices(self):
        codes = [
            *self.airports,
            *self.entry_airports,
            *self.exit_airports,
            *(
                code
                for transfer in self.permitted_airport_transfers
                for code in (transfer.arrival_airport, transfer.departure_airport)
            ),
        ]
        if any(len(code) != 3 or not code.isalpha() for code in codes):
            raise ValueError("destination airports must be three-letter IATA codes")
        if not self.entry_airports or not self.exit_airports:
            raise ValueError("destinations need at least one arrival and departure airport")
        entries = {code.upper() for code in self.entry_airports}
        exits = {code.upper() for code in self.exit_airports}
        seen: set[tuple[str, str]] = set()
        for transfer in self.permitted_airport_transfers:
            pair = (
                transfer.arrival_airport.upper(),
                transfer.departure_airport.upper(),
            )
            if pair[0] not in entries or pair[1] not in exits:
                raise ValueError(
                    "permitted transfer airport pairs must use configured arrival "
                    "and departure airports"
                )
            if pair[0] == pair[1]:
                raise ValueError("airport transfer pairs must have different airports")
            if pair in seen:
                raise ValueError("permitted airport transfer pairs must be unique")
            seen.add(pair)
        return self

    def permitted_entry_exit_pairs(self) -> list[tuple[str, str]]:
        pairs = [
            (arrival.upper(), arrival.upper())
            for arrival in self.entry_airports
            if arrival.upper() in {exit_code.upper() for exit_code in self.exit_airports}
        ]
        pairs.extend(
            (
                transfer.arrival_airport.upper(),
                transfer.departure_airport.upper(),
            )
            for transfer in self.permitted_airport_transfers
        )
        return list(dict.fromkeys(pairs))


class StopoverConfig(BaseModel):
    enabled: bool
    minimum_days: int = Field(ge=0)
    maximum_days: int = Field(ge=0)
    airports: list[str]

    @field_validator("maximum_days")
    @classmethod
    def maximum_not_below_minimum(cls, maximum_days: int, info):
        minimum = info.data.get("minimum_days")
        if minimum is not None and maximum_days < minimum:
            raise ValueError("maximum_days must not be below minimum_days")
        return maximum_days


class FlightPreferences(BaseModel):
    cabin: Literal["economy", "premium_economy", "business", "first"]
    maximum_connections: int = Field(ge=0, le=2)


class BudgetConfig(BaseModel):
    target_per_person_gbp: float = Field(gt=0)
    upper_planning_limit_per_person_gbp: float = Field(gt=0)


class TripConfig(BaseModel):
    year: int = Field(ge=2027)
    date_window: DateWindow
    passengers: int = Field(ge=1)
    currency: Literal["GBP"]
    origin_airports: list[str]
    destinations: dict[str, DestinationConfig]
    stopover: StopoverConfig
    flight_preferences: FlightPreferences
    route_orders: list[list[str]]
    budget: BudgetConfig
    surface_preferences: SurfacePreferences = Field(default_factory=SurfacePreferences)
    flight_provider: Literal["duffel", "serpapi"] = "duffel"



def validate_trip_config(config: dict | None = None) -> TripConfig:
    """Validate and normalise a trip configuration dictionary."""
    return TripConfig.model_validate(config or TRIP_CONFIG)
