import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.optimisation.ranking import RankedItinerary


SUMMARY_FIELDS = [
    "rank",
    "route",
    "departure_date",
    "return_date",
    "duration_days",
    "total_flight_amount",
    "amount_per_passenger",
    "currency",
    "passengers",
    "connections",
    "separate_flight_offers",
    "offer_ids",
    "airport_transfers",
    "transfer_cost_status",
    "other_extra_costs_status",
    "data_source",
    "data_mode",
    "searched_at",
    "search_parameters",
    "booking_protection_status",
    "provider",
    "provider_mode",
    "booking_verification_required",
    "separate_booking_risk",
]

DETAIL_FIELDS = [
    "itinerary_rank",
    "route",
    "item_type",
    "purpose",
    "origin",
    "destination",
    "departure_date",
    "amount",
    "currency",
    "offer_id",
    "connection_count",
    "passengers",
    "data_source",
    "data_mode",
    "searched_at",
    "search_parameters",
    "estimated_transfer_duration_hours",
    "estimated_transfer_cost",
    "road_distance_km",
    "surface_provider",
    "surface_cache_timestamp",
    "surface_status",
    "cost_status",
]


def _route_label(itinerary: RankedItinerary) -> str:
    schedule = itinerary.schedule
    labels = [schedule.origin_airport]
    for stay in schedule.destination_stays:
        if stay.arrival_airport == stay.departure_airport:
            labels.append(stay.arrival_airport)
        else:
            labels.append(
                f"{stay.arrival_airport} (stay) -> {stay.departure_airport} (exit)"
            )
    labels.append(schedule.origin_airport)
    return " -> ".join(labels)


def _metadata(itinerary: RankedItinerary, parameters: dict[str, Any]) -> dict[str, str]:
    return {
        "data_source": itinerary.provider,
        "data_mode": itinerary.provider_mode,
        "searched_at": itinerary.searched_at.isoformat(),
        "search_parameters": json.dumps(parameters, sort_keys=True),
    }


def _summary_row(
    rank: int,
    itinerary: RankedItinerary,
    parameters: dict[str, Any],
) -> dict[str, Any]:
    metadata = _metadata(itinerary, parameters)
    schedule = itinerary.schedule
    transfers = [
        f"{transfer.location}:{transfer.arrival_airport}->{transfer.departure_airport}"
        for transfer in schedule.airport_transfers
    ]
    return {
        "rank": rank,
        "route": _route_label(itinerary),
        "departure_date": schedule.departure_date.isoformat(),
        "return_date": schedule.return_date.isoformat(),
        "duration_days": schedule.total_duration_days,
        "total_flight_amount": str(itinerary.total_amount),
        "amount_per_passenger": str(itinerary.amount_per_passenger),
        "currency": itinerary.currency,
        "passengers": itinerary.passenger_count,
        "connections": itinerary.total_connections,
        "separate_flight_offers": itinerary.separate_offer_count,
        "offer_ids": ";".join(offer.offer_id for offer in itinerary.offers),
        "airport_transfers": ";".join(transfers),
        "transfer_cost_status": (
            "unknown; excluded from flight total" if transfers else "not applicable"
        ),
        "other_extra_costs_status": "not estimated or included",
        **metadata,
        "booking_protection_status": (
            "not established; offers are combined for comparison only"
        ),
        "provider": itinerary.provider,
        "provider_mode": itinerary.provider_mode,
        "booking_verification_required": (
            "yes" if itinerary.booking_verification_required else "no"
        ),
        "separate_booking_risk": (
            "yes" if itinerary.separate_booking_risk else "no"
        ),
    }


def _detail_rows(
    rank: int,
    itinerary: RankedItinerary,
    parameters: dict[str, Any],
) -> list[dict[str, Any]]:
    metadata = _metadata(itinerary, parameters)
    route = _route_label(itinerary)
    rows: list[dict[str, Any]] = []
    for offer in itinerary.offers:
        rows.append(
            {
                "itinerary_rank": rank,
                "route": route,
                "item_type": "flight_offer",
                "purpose": "",
                "origin": offer.origin,
                "destination": offer.destination,
                "departure_date": offer.departure_date.isoformat(),
                "amount": str(offer.amount),
                "currency": offer.currency,
                "offer_id": offer.offer_id,
                "connection_count": offer.connection_count,
                "passengers": offer.passenger_count,
                **metadata,
                "estimated_transfer_duration_hours": "",
                "estimated_transfer_cost": "",
                "road_distance_km": "",
                "surface_provider": "",
                "surface_cache_timestamp": "",
                "surface_status": "",
                "cost_status": "offer amount; separate from other legs",
            }
        )
    for transfer in itinerary.schedule.airport_transfers:
        rows.append(
            {
                "itinerary_rank": rank,
                "route": route,
                "item_type": "ground_transfer",
                "purpose": transfer.location,
                "origin": transfer.arrival_airport,
                "destination": transfer.departure_airport,
                "departure_date": "",
                "amount": "",
                "currency": itinerary.currency,
                "offer_id": "",
                "connection_count": "",
                "passengers": itinerary.passenger_count,
                **metadata,
                "estimated_transfer_duration_hours": (
                    transfer.estimated_duration_hours
                    if transfer.estimated_duration_hours is not None
                    else ""
                ),
                "estimated_transfer_cost": (
                    transfer.estimated_cost
                    if transfer.estimated_cost is not None
                    else ""
                ),
                "road_distance_km": (
                    transfer.road_distance_km
                    if transfer.road_distance_km is not None
                    else ""
                ),
                "surface_provider": transfer.provider or "",
                "surface_cache_timestamp": transfer.cache_timestamp or "",
                "surface_status": transfer.status,
                "cost_status": "unknown; excluded from flight total",
            }
        )
    return rows


def _write_csv(path: Path, fields: list[str], rows: list[dict[str, Any]]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=fields, extrasaction="raise")
        writer.writeheader()
        writer.writerows(rows)


def export_ranked_itineraries(
    itineraries: list[RankedItinerary],
    output_directory: Path,
    *,
    search_parameters: dict[str, Any],
) -> tuple[Path, Path]:
    output_directory.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    suffix = 0
    while True:
        tail = f"_{suffix}" if suffix else ""
        summary_path = output_directory / f"itinerary_comparison_{timestamp}{tail}.csv"
        details_path = output_directory / f"itinerary_flights_{timestamp}{tail}.csv"
        if not summary_path.exists() and not details_path.exists():
            break
        suffix += 1

    summary_rows = [
        _summary_row(rank, itinerary, search_parameters)
        for rank, itinerary in enumerate(itineraries, start=1)
    ]
    detail_rows = [
        row
        for rank, itinerary in enumerate(itineraries, start=1)
        for row in _detail_rows(rank, itinerary, search_parameters)
    ]
    _write_csv(summary_path, SUMMARY_FIELDS, summary_rows)
    try:
        _write_csv(details_path, DETAIL_FIELDS, detail_rows)
    except OSError:
        summary_path.unlink(missing_ok=True)
        raise
    return summary_path, details_path


def format_comparison_table(itineraries: list[RankedItinerary]) -> str:
    if not itineraries:
        return "No complete itinerary matches to compare."

    rows = [
        [
            str(rank),
            _route_label(itinerary),
            (
                f"{itinerary.schedule.departure_date} to "
                f"{itinerary.schedule.return_date}"
            ),
            f"{itinerary.total_amount:.2f} {itinerary.currency}",
            f"{itinerary.amount_per_passenger:.2f} {itinerary.currency}",
            str(itinerary.schedule.total_duration_days),
            str(itinerary.total_connections),
            "yes" if itinerary.has_unpriced_airport_transfers else "no",
        ]
        for rank, itinerary in enumerate(itineraries, start=1)
    ]
    headers = [
        "Rank",
        "Route",
        "Dates",
        "Total flight cost",
        "Per person",
        "Days",
        "Connections",
        "Unpriced transfer",
    ]
    widths = [
        max(len(headers[column]), *(len(row[column]) for row in rows))
        for column in range(len(headers))
    ]
    lines = [
        " | ".join(header.ljust(widths[index]) for index, header in enumerate(headers)),
        "-+-".join("-" * width for width in widths),
    ]
    lines.extend(
        " | ".join(value.ljust(widths[index]) for index, value in enumerate(row))
        for row in rows
    )
    return "\n".join(lines)


def load_search_parameters(results_file: Path) -> dict[str, Any]:
    try:
        payload = json.loads(results_file.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"Could not read results file '{results_file}': {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"Results file '{results_file}' is not valid JSON.") from exc
    parameters = payload.get("search_parameters") if isinstance(payload, dict) else None
    if not isinstance(parameters, dict):
        raise ValueError("Results file does not contain search parameters.")
    return parameters
