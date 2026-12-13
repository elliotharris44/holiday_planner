import pytest

from src.ui.transfers import (
    get_transfer_decision,
    set_transfer_decision,
    transfer_summary,
)


class SessionState(dict):
    pass


def test_transfer_decision_is_persistent_per_pair():
    state = SessionState()

    set_transfer_decision(state, "sfo", "PHX", "approved")

    assert get_transfer_decision(state, "SFO", "PHX") == "approved"
    assert get_transfer_decision(state, "SFO", "OAK") == "unpriced"


def test_transfer_decision_rejects_invalid_value():
    state = SessionState()

    with pytest.raises(ValueError, match="Invalid"):
        set_transfer_decision(state, "SFO", "PHX", "maybe")


def test_transfer_summary_never_invents_cost():
    summary = transfer_summary(
        "SFO",
        "PHX",
        {
            "distance_km": 1014.2,
            "duration_minutes": 650.0,
            "provider": "FOSSGIS public OSRM prototype",
        },
    )

    assert summary["cost_status"] == "unknown"
    assert summary["ticket_status"] == "unpriced"
