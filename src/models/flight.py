from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo


def _airport_code(airport: Any) -> str | None:
    if isinstance(airport, dict):
        code = airport.get("iata_code")
        return code if isinstance(code, str) else None
    return None


def _carrier_name(carrier: Any) -> str | None:
    if isinstance(carrier, dict):
        name = carrier.get("name")
        return name if isinstance(name, str) else None
    return None


def _optional_string(value: Any) -> str | None:
    return value if isinstance(value, str) else None


@dataclass(frozen=True)
class FlightSegment:
    origin: str | None
    destination: str | None
    departure: str | None
    arrival: str | None
    marketing_carrier: str | None
    operating_carrier: str | None
    flight_number: str | None
    departure_time_zone: str | None = None
    arrival_time_zone: str | None = None
    duration_minutes: int | None = None

    @classmethod
    def from_duffel(cls, data: dict[str, Any]) -> "FlightSegment":
        marketing_carrier = data.get("marketing_carrier")
        operating_carrier = data.get("operating_carrier")
        flight_number = data.get("marketing_carrier_flight_number")
        origin = data.get("origin")
        destination = data.get("destination")
        return cls(
            origin=_airport_code(origin),
            destination=_airport_code(destination),
            departure=_optional_string(data.get("departing_at")),
            arrival=_optional_string(data.get("arriving_at")),
            marketing_carrier=_carrier_name(marketing_carrier),
            operating_carrier=_carrier_name(operating_carrier),
            flight_number=flight_number if isinstance(flight_number, str) else None,
            departure_time_zone=_optional_string(
                origin.get("time_zone") if isinstance(origin, dict) else None
            ),
            arrival_time_zone=_optional_string(
                destination.get("time_zone") if isinstance(destination, dict) else None
            ),
        )


@dataclass(frozen=True)
class IntentionalStopover:
    airport: str
    inbound_slice_index: int
    outbound_slice_index: int
    arrival_at: str | None
    departure_at: str | None
    duration_hours: float | None
    within_configured_duration: bool | None

    @classmethod
    def from_adjacent_slices(
        cls,
        airport: str,
        inbound_slice: "FlightJourneySlice",
        outbound_slice: "FlightJourneySlice",
        inbound_slice_index: int,
        outbound_slice_index: int,
        minimum_days: int,
        maximum_days: int,
    ) -> "IntentionalStopover":
        airport = airport.upper()
        if inbound_slice.destination != airport or outbound_slice.origin != airport:
            raise ValueError(
                f"Stopover airport {airport} must connect the selected adjacent slices."
            )
        if not inbound_slice.segments or not outbound_slice.segments:
            raise ValueError(f"Stopover airport {airport} has incomplete route segments.")

        arriving_segment = inbound_slice.segments[-1]
        departing_segment = outbound_slice.segments[0]
        arrival_at = arriving_segment.arrival
        departure_at = departing_segment.departure
        duration_hours = None
        within_duration = None
        if arrival_at and departure_at:
            arrival = _to_utc(arrival_at, arriving_segment.arrival_time_zone)
            departure = _to_utc(departure_at, departing_segment.departure_time_zone)
            if arrival and departure:
                duration = departure - arrival
                duration_hours = duration.total_seconds() / 3600
                if duration_hours < 0:
                    raise ValueError(
                        f"Offer departs {airport} before the inbound flight arrives."
                    )
                within_duration = (
                    duration_hours >= minimum_days * 24
                    and duration_hours <= maximum_days * 24
                )

        return cls(
            airport=airport,
            inbound_slice_index=inbound_slice_index,
            outbound_slice_index=outbound_slice_index,
            arrival_at=arrival_at,
            departure_at=departure_at,
            duration_hours=duration_hours,
            within_configured_duration=within_duration,
        )


def _to_utc(value: str, time_zone: str | None) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            if not time_zone:
                return None
            parsed = parsed.replace(tzinfo=ZoneInfo(time_zone))
        return parsed.astimezone(timezone.utc)
    except (ValueError, KeyError):
        return None


@dataclass(frozen=True)
class FlightJourneySlice:
    origin: str | None
    destination: str | None
    segments: tuple[FlightSegment, ...]


@dataclass(frozen=True)
class Layover:
    airport: str
    duration_minutes: int
    overnight: bool = False


@dataclass(frozen=True)
class FlightOffer:
    offer_id: str
    total_amount: Decimal
    currency: str
    expires_at: str | None
    passenger_count: int
    journey_slices: tuple[FlightJourneySlice, ...]
    intentional_stopovers: tuple[IntentionalStopover, ...] = ()
    provider: str = "unknown"
    provider_mode: str = "unknown"
    searched_at: str | None = None
    raw_result_id: str | None = None
    separate_booking: bool | None = None
    booking_url: str | None = None
    total_duration_minutes: int | None = None
    layovers: tuple[Layover, ...] = ()

    @property
    def segments(self) -> tuple[FlightSegment, ...]:
        return tuple(
            segment
            for journey_slice in self.journey_slices
            for segment in journey_slice.segments
        )

    @property
    def connection_count(self) -> int:
        return sum(
            max(0, len(journey_slice.segments) - 1)
            for journey_slice in self.journey_slices
        )

    @classmethod
    def from_duffel(cls, data: dict[str, Any], passenger_count: int) -> "FlightOffer":
        offer_id = data.get("id")
        amount = data.get("total_amount")
        currency = data.get("total_currency")
        if not isinstance(offer_id, str) or not offer_id:
            raise ValueError("An offer is missing its ID.")
        if not isinstance(amount, str):
            raise ValueError("An offer is missing its total amount.")
        if not isinstance(currency, str) or not currency:
            raise ValueError("An offer is missing its currency.")
        try:
            total_amount = Decimal(amount)
        except InvalidOperation as exc:
            raise ValueError("An offer has an invalid total amount.") from exc

        slices = data.get("slices")
        if not isinstance(slices, list) or not slices:
            raise ValueError("An offer is missing its journey slices.")

        journey_slices: list[FlightJourneySlice] = []
        for flight_slice in slices:
            if not isinstance(flight_slice, dict):
                raise ValueError("An offer contains an invalid journey slice.")
            slice_segments = flight_slice.get("segments")
            if not isinstance(slice_segments, list):
                raise ValueError("An offer contains a slice without flight segments.")
            parsed_segments = tuple(
                FlightSegment.from_duffel(segment)
                for segment in slice_segments
                if isinstance(segment, dict)
            )
            if not parsed_segments or len(parsed_segments) != len(slice_segments):
                raise ValueError("An offer contains a slice without valid flight segments.")
            journey_slices.append(
                FlightJourneySlice(
                    origin=_airport_code(flight_slice.get("origin")),
                    destination=_airport_code(flight_slice.get("destination")),
                    segments=parsed_segments,
                )
            )
        if not journey_slices:
            raise ValueError("An offer contains no journey slices.")

        return cls(
            offer_id=offer_id,
            total_amount=total_amount,
            currency=currency,
            expires_at=data.get("expires_at")
            if isinstance(data.get("expires_at"), str)
            else None,
            passenger_count=passenger_count,
            journey_slices=tuple(journey_slices),
            provider="Duffel",
            provider_mode="test",
            raw_result_id=offer_id,
            separate_booking=False,
        )
