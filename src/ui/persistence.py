import json
from datetime import date, datetime
from pathlib import Path
from typing import Any


def _json_default(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    raise TypeError(f"Cannot serialize value of type {type(value).__name__}")


def save_holiday_draft(
    project_root: Path,
    draft: dict[str, Any],
    selected_first_leg: dict[str, Any] | None,
    selected_next_leg: dict[str, Any] | None,
    transfer_decisions: dict[str, str],
    transfer_results: dict[str, dict[str, Any]],
    selected_return_leg: dict[str, Any] | None = None,
    filename: str | None = None,
) -> Path:
    draft_directory = Path(project_root) / "data" / "drafts"
    draft_directory.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%dT%H%M%SZ")

    payload = {
        "draft": draft,
        "selected_first_leg": selected_first_leg,
        "selected_next_leg": selected_next_leg,
        "selected_return_leg": selected_return_leg,
        "transfer_decisions": transfer_decisions,
        "transfer_results": transfer_results,
    }
    clean_name = (
        "".join(
            ch if ch.isalnum() or ch in ("-", "_") else "_"
            for ch in (filename or "").strip()
        ).strip("_")
    )
    if clean_name:
        path = draft_directory / f"{clean_name}.json"
    else:
        path = draft_directory / f"saved_holiday_{timestamp}.json"
    suffix = 1
    while path.exists():
        path = draft_directory / f"saved_holiday_{timestamp}_{suffix}.json"
        suffix += 1
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, default=_json_default),
        encoding="utf-8",
    )
    return path


def list_saved_holiday_drafts(project_root: Path) -> list[Path]:
    directory = Path(project_root) / "data" / "drafts"
    if not directory.is_dir():
        return []
    return sorted(
        directory.glob("*.json"),
        key=lambda path: path.name,
        reverse=True,
    )


def _parse_iso_date(value):
    if value is None:
        return None
    if isinstance(value, date):
        return value
    return date.fromisoformat(value)


def load_holiday_draft(path: Path) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Saved holiday draft must contain a JSON object")

    draft = payload.get("draft")
    if not isinstance(draft, dict):
        raise ValueError("Saved holiday draft is missing its draft state")
    if isinstance(draft.get("departure_date"), str):
        draft["departure_date"] = _parse_iso_date(draft["departure_date"])
    destinations = draft.get("destinations")
    if not isinstance(destinations, list):
        raise ValueError("Saved holiday draft has invalid destinations")
    for destination in destinations:
        if not isinstance(destination, dict):
            raise ValueError("Saved holiday draft has an invalid destination")
        for key in ("arrival_date", "departure_date"):
            if key in destination and isinstance(destination[key], str):
                destination[key] = _parse_iso_date(destination[key])

    return {
        "draft": draft,
        "selected_first_leg": payload.get("selected_first_leg"),
        "selected_next_leg": payload.get("selected_next_leg"),
        "selected_return_leg": payload.get("selected_return_leg"),
        "transfer_decisions": payload.get("transfer_decisions", {}),
        "transfer_results": payload.get("transfer_results", {}),
    }
