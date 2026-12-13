import csv
import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any


def _trip_json_default(value):
    if hasattr(value, "isoformat"):
        return value.isoformat()
    raise TypeError(f"Cannot serialize value of type {type(value).__name__}")


def build_trip_summary(
    draft: dict[str, Any],
    selected_first_leg: dict[str, Any] | None,
    selected_next_leg: dict[str, Any] | None,
    transfer_decisions: dict[str, str],
    transfer_results: dict[str, dict[str, Any]],
    selected_return_leg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    flight_legs = []
    if selected_first_leg:
        flight_legs.append(
            {
                "segment": "first_leg",
                **selected_first_leg,
            }
        )
    if selected_next_leg:
        if isinstance(selected_next_leg, list):
            for index, leg in enumerate(selected_next_leg, start=2):
                flight_legs.append(
                    {
                        "segment": f"leg_{index}",
                        **leg,
                    }
                )
        else:
            flight_legs.append(
                {
                    "segment": "next_leg",
                    **selected_next_leg,
                }
            )
    if selected_return_leg:
        flight_legs.append(
            {
                "segment": "return_leg",
                **selected_return_leg,
            }
        )

    flight_total = sum(
        (
            Decimal(str(leg["price"]))
            for leg in flight_legs
            if leg.get("price") is not None
        ),
        Decimal("0"),
    )
    currencies = {
        leg["currency"]
        for leg in flight_legs
        if leg.get("currency")
    }
    currency = next(iter(currencies)) if len(currencies) == 1 else "GBP"

    transfers = []
    for pair, decision in transfer_decisions.items():
        origin, destination = pair.split("->", 1)
        route = transfer_results.get(pair, {})
        transfers.append(
            {
                "origin": origin,
                "destination": destination,
                "decision": decision,
                "distance_km": route.get("distance_km"),
                "duration_minutes": route.get("duration_minutes"),
                "provider": route.get("provider"),
                "cost_status": "unknown",
                "estimated_cost": None,
            }
        )

    return {
        "draft": draft,
        "flight_legs": flight_legs,
        "stays": draft.get("destinations", []),
        "transfers": transfers,
        "flight_total": str(flight_total),
        "currency": currency,
        "passengers": draft.get("passengers", 1),
        "per_person_flight_total": (
            str(flight_total / draft["passengers"])
            if draft.get("passengers", 0) > 0
            else "0"
        ),
        "booking_verification_required": bool(flight_legs),
        "ground_cost_included": False,
        "separate_ticket_status": "unknown",
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def export_trip_summary_json(
    summary: dict[str, Any],
    output_directory: Path,
) -> Path:
    output_directory.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = output_directory / f"holiday_draft_{timestamp}.json"
    path.write_text(
        json.dumps(summary, indent=2, ensure_ascii=False, default=_trip_json_default),
        encoding="utf-8",
    )
    return path


def export_trip_summary_csv(
    summary: dict[str, Any],
    output_directory: Path,
) -> tuple[Path, Path]:
    output_directory.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    timeline_path = output_directory / f"holiday_timeline_{timestamp}.csv"
    totals_path = output_directory / f"holiday_totals_{timestamp}.csv"

    timeline_rows = []
    for destination in summary["stays"]:
        timeline_rows.append(
            {
                "item_type": "stay",
                "origin": destination["airport"],
                "destination": destination["airport"],
                "start_date": destination["arrival_date"].isoformat(),
                "end_date": destination["departure_date"].isoformat(),
                "nights": destination["nights"],
                "amount": "",
                "currency": summary["currency"],
                "status": "planned",
            }
        )
    for leg in summary["flight_legs"]:
        timeline_rows.append(
            {
                "item_type": "flight",
                "origin": leg["origin"],
                "destination": leg["destination"],
                "start_date": leg["departure_date"],
                "end_date": leg["departure_date"],
                "nights": "",
                "amount": leg["price"],
                "currency": leg["currency"],
                "status": "unverified comparison",
            }
        )
    for transfer in summary["transfers"]:
        timeline_rows.append(
            {
                "item_type": "ground_transfer",
                "origin": transfer["origin"],
                "destination": transfer["destination"],
                "start_date": "",
                "end_date": "",
                "nights": "",
                "amount": "",
                "currency": summary["currency"],
                "status": transfer["decision"] + "; cost unknown",
            }
        )

    timeline_fields = [
        "item_type",
        "origin",
        "destination",
        "start_date",
        "end_date",
        "nights",
        "amount",
        "currency",
        "status",
    ]
    with timeline_path.open("w", newline="", encoding="utf-8-sig") as output:
        writer = csv.DictWriter(output, fieldnames=timeline_fields)
        writer.writeheader()
        writer.writerows(timeline_rows)

    totals_fields = [
        "flight_total",
        "per_person_flight_total",
        "currency",
        "ground_cost_included",
        "booking_verification_required",
        "separate_ticket_status",
        "generated_at",
    ]
    totals_row = {
        "flight_total": summary["flight_total"],
        "per_person_flight_total": summary["per_person_flight_total"],
        "currency": summary["currency"],
        "ground_cost_included": summary["ground_cost_included"],
        "booking_verification_required": summary["booking_verification_required"],
        "separate_ticket_status": summary["separate_ticket_status"],
        "generated_at": summary["generated_at"],
    }
    with totals_path.open("w", newline="", encoding="utf-8-sig") as output:
        writer = csv.DictWriter(output, fieldnames=totals_fields)
        writer.writeheader()
        writer.writerow(totals_row)
    return timeline_path, totals_path
