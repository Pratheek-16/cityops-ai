"""Incident lifecycle state machine (Round-3 Phase 3.1)."""

INCIDENT_STATUSES = (
    "new",
    "in_review",
    "dispatched",
    "assigned",
    "in_progress",
    "resolved",
    "closed",
    "reopened",
)

# Explicit allowed-transition table; legacy 'open' is treated as equivalent to 'new'.
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "new": {"in_review", "dispatched", "assigned"},
    "open": {"in_review", "dispatched", "assigned"},
    "in_review": {"dispatched", "assigned"},
    "dispatched": {"assigned", "in_progress"},
    "assigned": {"in_progress", "resolved"},
    "in_progress": {"resolved"},
    "resolved": {"closed", "reopened"},
    "closed": {"reopened"},
    "reopened": {"assigned", "in_progress", "resolved"},
}


class IllegalTransitionError(ValueError):
    """Raised when an incident status transition violates the state machine."""


def validate_transition(from_status: str, to_status: str) -> None:
    """Raise IllegalTransitionError if from_status -> to_status is not permitted."""
    allowed = ALLOWED_TRANSITIONS.get(from_status, set())
    if to_status not in allowed:
        raise IllegalTransitionError(
            f"Transition from {from_status!r} to {to_status!r} is not allowed."
        )
