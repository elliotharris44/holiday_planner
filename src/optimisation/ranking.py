import json
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from src.models.itinerary import HolidaySchedule
from src.optimisation.itinerary_builder import build_holiday_schedules


class RankingError(ValueError):
    pass


@dataclass(frozen=True)
class FlightOfferReference:
    offer_id: str
    origin: str
    destination: str
    departure_date: date
    amount: Decimal
    currency: str
    passenger_count: int
    expires_at: datetime | None
    connection_count: int
    provider: str
    provider_mode: str
    separate_booking: bool
    booking_url: str | None


@dataclass(frozen=True)
class RankedItinerary:
    schedule: HolidaySchedule
    total_amount: Decimal
    currency: str
    passenger_count: int
    offers: tuple[FlightOfferReference, ...]
    total_connections: int
    searched_at: datetime
    is_test_data: bool
    provider: str
    provider_mode: str
    separate_booking_risk: bool
    booking_verification_required: bool

    @property
    def amount_per_passenger(self) -> Decimal:
        return self.total_amount / self.passenger_count

    @property
    def separate_offer_count(self) -> int:
        return len(self.offers)

    @property
    def has_unpriced_airport_transfers(self) -> bool:
        return bool(self.schedule.airport_transfers)


def _parse_datetime(value: Any, field: str) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise RankingError(f"Result field '{field}' must be an ISO datetime string.")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise RankingError(f"Result field '{field}' is not a valid ISO datetime.") from exc
    if parsed.tzinfo is None:
        raise RankingError(f"Result field '{field}' must include a time zone.")
    return parsed.astimezone(timezone.utc)


def _load_offers(
    results_file: Path,
    expected_passengers: int,
    expected_currency: str,
    as_of: datetime,
) -> tuple[
    datetime,
    bool,
    str,
    str,
    dict[tuple[str, str, date], list[FlightOfferReference]],
]:
    try:
        payload = json.loads(results_file.read_text(encoding="utf-8"))
    except OSError as exc:
        raise RankingError(f"Could not read results file '{results_file}': {exc}") from exc
    except json.JSONDecodeError as exc:
        raise RankingError(f"Results file '{results_file}' is not valid JSON.") from exc

    if not isinstance(payload, dict):
        raise RankingError("Results file must contain a JSON object.")
    provider = payload.get("data_source")
    if provider not in {"Duffel", "SerpApi"}:
        raise RankingError(
            "Results must explicitly identify Duffel or SerpApi provenance."
        )
    mode = payload.get("mode")
    if mode not in {"test", "live_comparison", "live"}:
        raise RankingError("Results file must explicitly identify test or live mode.")
    if provider != "Duffel" and mode != "live_comparison":
        raise RankingError("SerpApi results must use live_comparison mode.")
    if provider == "Duffel" and mode not in {"test", "live"}:
        raise RankingError("Duffel results must use test or live mode.")
    searched_at = _parse_datetime(payload.get("searched_at"), "searched_at")
    if searched_at is None:
        raise RankingError("Results file is missing its search timestamp.")
    parameters = payload.get("search_parameters")
    if not isinstance(parameters, dict):
        raise RankingError("Results file is missing search parameters.")
    if parameters.get("passengers") != expected_passengers:
        raise RankingError(
            "Results passenger count does not match the configured trip passenger count."
        )
    searches = payload.get("searches")
    if not isinstance(searches, list) or not searches:
        raise RankingError(
            "Results file has no one-way searches; provide a saved flexible-search result."
        )

    offers_by_route: dict[
        tuple[str, str, date], list[FlightOfferReference]
    ] = {}
    for search in searches:
        if not isinstance(search, dict):
            raise RankingError("Results contain an invalid search record.")
        try:
            origin = search["origin"].upper()
            destination = search["destination"].upper()
            departure_date = date.fromisoformat(search["departure_date"])
        except (KeyError, AttributeError, TypeError, ValueError) as exc:
            raise RankingError("A search is missing a valid route or departure date.") from exc

        raw_offers = search.get("offers")
        if not isinstance(raw_offers, list):
            raise RankingError("A search record is missing its offers list.")
        key = (origin, destination, departure_date)
        route_offers = offers_by_route.setdefault(key, [])
        for raw_offer in raw_offers:
            if not isinstance(raw_offer, dict):
                raise RankingError("Results contain an invalid offer record.")
            if raw_offer.get("passenger_count") != expected_passengers:
                raise RankingError(
                    "An offer passenger count does not match the configured trip."
                )
            currency = raw_offer.get("currency")
            if currency != expected_currency:
                continue
            try:
                amount = Decimal(raw_offer["total_amount"])
            except (KeyError, InvalidOperation, TypeError) as exc:
                raise RankingError("An offer is missing a valid total amount.") from exc
            if not amount.is_finite() or amount < 0:
                raise RankingError("An offer total must be a finite non-negative amount.")

            expires_at = _parse_datetime(raw_offer.get("expires_at"), "expires_at")
            if provider == "Duffel":
                if expires_at is None or expires_at <= as_of:
                    continue

            segments = raw_offer.get("segments")
            if not isinstance(segments, list) or not segments:
                raise RankingError("An offer is missing its flight segments.")
            try:
                segment_origins = [segment["origin"].upper() for segment in segments]
                segment_destinations = [
                    segment["destination"].upper() for segment in segments
                ]
                first_departure = datetime.fromisoformat(
                    segments[0]["departure"].replace("Z", "+00:00")
                )
            except (AttributeError, KeyError, TypeError, ValueError) as exc:
                raise RankingError("An offer contains incomplete flight segments.") from exc
            if (
                segment_origins[0] != origin
                or segment_destinations[-1] != destination
                or first_departure.date() != departure_date
            ):
                continue

            route_offers.append(
                FlightOfferReference(
                    offer_id=str(raw_offer.get("id", "")),
                    origin=origin,
                    destination=destination,
                    departure_date=departure_date,
                    amount=amount,
                    currency=currency,
                    passenger_count=expected_passengers,
                    expires_at=expires_at,
                    connection_count=max(0, len(segments) - 1),
                    provider=provider,
                    provider_mode=mode,
                    separate_booking=bool(raw_offer.get("separate_booking", True)),
                    booking_url=(
                        raw_offer.get("booking_url")
                        if isinstance(raw_offer.get("booking_url"), str)
                        else None
                    ),
                )
            )

    return searched_at, mode == "test", provider, mode, offers_by_route


def rank_complete_itineraries(
    schedules: list[HolidaySchedule],
    results_file: Path,
    *,
    expected_passengers: int,
    expected_currency: str = "GBP",
    as_of: datetime | None = None,
) -> list[RankedItinerary]:
    """Rank schedules only when every leg has a current offer in one results run."""
    ranking_time = as_of or datetime.now(timezone.utc)
    if ranking_time.tzinfo is None:
        raise ValueError("as_of must be timezone-aware")
    searched_at, is_test_data, provider, mode, offers_by_route = _load_offers(
        results_file=results_file,
        expected_passengers=expected_passengers,
        expected_currency=expected_currency,
        as_of=ranking_time.astimezone(timezone.utc),
    )

    ranked: list[RankedItinerary] = []
    for schedule in schedules:
        selected_offers: list[FlightOfferReference] = []
        for leg in schedule.flight_legs:
            route_key = (leg.origin, leg.destination, leg.departure_date)
            available_offers = offers_by_route.get(route_key, [])
            if not available_offers:
                break
            selected_offers.append(min(available_offers, key=lambda offer: offer.amount))
        else:
            currencies = {offer.currency for offer in selected_offers}
            if len(currencies) != 1:
                continue
            ranked.append(
                RankedItinerary(
                    schedule=schedule,
                    total_amount=sum(
                        (offer.amount for offer in selected_offers), Decimal("0")
                    ),
                    currency=selected_offers[0].currency,
                    passenger_count=expected_passengers,
                    offers=tuple(selected_offers),
                    total_connections=sum(
                        offer.connection_count for offer in selected_offers
                    ),
                    searched_at=searched_at,
                    is_test_data=is_test_data,
                    provider=provider,
                    provider_mode=mode,
                    separate_booking_risk=(
                        any(
                            offer.provider == "SerpApi"
                            and (
                                offer.separate_booking
                                or offer.separate_booking is None
                            )
                            for offer in selected_offers
                        )
                        or len(selected_offers) > 1
                    ),
                    booking_verification_required=(
                        any(offer.provider == "SerpApi" for offer in selected_offers)
                    ),
                )
            )

    return sorted(
        ranked,
        key=lambda item: (
            item.total_amount,
            item.amount_per_passenger,
            item.schedule.total_duration_days,
            item.total_connections,
            item.separate_offer_count,
        ),
    )


def rank_configured_itineraries(
    config,
    results_file: Path,
    *,
    as_of: datetime | None = None,
) -> list[RankedItinerary]:
    schedules = build_holiday_schedules(config)
    return rank_complete_itineraries(
        schedules,
        results_file,
        expected_passengers=config.passengers,
        expected_currency=config.currency,
        as_of=as_of,
    )
