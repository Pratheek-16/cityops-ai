"""Workflow node 8: human-in-the-loop interrupt & resume."""

from typing import Any

from services.common.config import get_settings


def should_interrupt(state: dict[str, Any]) -> bool:
    """Return True when human review is required and not yet decided.

    R1 (B8): Only the first report of an incident, a priority escalation,
    a gray-zone merge candidate, or a low-confidence/validation failure may
    request review. Plain duplicates of an existing incident attach silently
    and update counts/priority without flooding the review queue.
    """
    if state.get("human_decision"):
        return False
    if state.get("pending_merge_of"):
        return True
    if state.get("duplicate_of") and not state.get("priority_escalated"):
        return False
    if state.get("needs_human") or state.get("priority_escalated"):
        return True
    threshold = get_settings().classifier_confidence_threshold
    low_conf = float(state.get("category_confidence", 1.0)) < threshold
    return bool(state.get("priority") == "P1" or low_conf)


def human_review_node(state: dict[str, Any]) -> dict[str, Any]:
    """Pause for operator approval if required, or record human decision."""
    audit = list(state.get("audit_log", []))
    decision = state.get("human_decision")

    if should_interrupt(state):
        audit.append({"node": "human_review", "status": "interrupted_for_review"})
        return {
            **state,
            "needs_human": True,
            "status": "in_review",
            "interrupted": True,
            "audit_log": audit,
        }

    audit.append(
        {
            "node": "human_review",
            "status": "cleared",
            "human_decision": decision or "auto_approved",
        }
    )
    return {
        **state,
        "interrupted": False,
        "audit_log": audit,
    }
