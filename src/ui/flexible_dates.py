from decimal import Decimal
from typing import Any


def rank_flexible_date_results(
    rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    ranked = []
    for row in rows:
        if row.get("offers") in (None, []):
            continue
        try:
            price = Decimal(str(row["cheapest_price"]))
        except Exception:
            continue
        ranked.append(
            {
                **row,
                "_price": price,
            }
        )
    ranked.sort(
        key=lambda row: (
            row["_price"],
            row.get("duration_minutes")
            if isinstance(row.get("duration_minutes"), int)
            else 10**9,
            row.get("stops")
            if isinstance(row.get("stops"), int)
            else 10**9,
        )
    )
    return [
        {key: value for key, value in row.items() if key != "_price"}
        for row in ranked
    ]
