from typing import Any


VALID_TRANSFER_DECISIONS = {
    "approved",
    "excluded",
    "unpriced",
}


def normalize_pair(origin: str, destination: str) -> tuple[str, str]:
    origin = origin.strip().upper()
    destination = destination.strip().upper()
    if len(origin) != 3 or not origin.isalpha():
        raise ValueError("Transfer origin must be a three-letter IATA code")
    if len(destination) != 3 or not destination.isalpha():
        raise ValueError("Transfer destination must be a three-letter IATA code")
    if origin == destination:
        raise ValueError("Transfer origin and destination must be different")
    return origin, destination


def set_transfer_decision(
    session_state,
    origin: str,
    destination: str,
    decision: str,
) -> dict[str, str]:
    if decision not in VALID_TRANSFER_DECISIONS:
        raise ValueError("Invalid surface-transfer decision")
    origin, destination = normalize_pair(origin, destination)
    if "surface_transfer_decisions" not in session_state:
        session_state["surface_transfer_decisions"] = {}
    pair = f"{origin}->{destination}"
    session_state["surface_transfer_decisions"][pair] = decision
    return session_state["surface_transfer_decisions"]


def get_transfer_decision(
    session_state,
    origin: str,
    destination: str,
) -> str:
    origin, destination = normalize_pair(origin, destination)
    decisions = session_state.get("surface_transfer_decisions", {})
    return decisions.get(f"{origin}->{destination}", "unpriced")


def transfer_summary(
    origin: str,
    destination: str,
    route_result: dict[str, Any] | None,
) -> dict[str, Any]:
    origin, destination = normalize_pair(origin, destination)
    return {
        "origin": origin,
        "destination": destination,
        "distance_km": (
            route_result.get("distance_km")
            if route_result is not None
            else None
        ),
        "duration_minutes": (
            route_result.get("duration_minutes")
            if route_result is not None
            else None
        ),
        "provider": (
            route_result.get("provider")
            if route_result is not None
            else None
        ),
        "cost_status": "unknown",
        "ticket_status": "unpriced",
    }
