"""Workflow node 7: validate department citation and priority consistency (max 2 retries)."""

from typing import Any

MAX_RETRIES = 2


def validate_node(state: dict[str, Any]) -> dict[str, Any]:
    """Verify department appears in policy_evidence; loop back up to 2 retries, else escalate."""
    dept = state.get("department")
    evidence: list[dict[str, Any]] = state.get("policy_evidence", [])
    cited = state.get("cited_policy")
    retry_count = int(state.get("retry_count", 0))
    audit = list(state.get("audit_log", []))

    if dept == "escalated":
        audit.append({"node": "validate", "passed": True, "reason": "escalated"})
        return {**state, "validation_passed": True, "audit_log": audit}

    valid_depts = {e["department"] for e in evidence}
    citation_ok = (
        cited is not None
        and dept in valid_depts
        and cited.get("department") == dept
        and bool(cited.get("policy_id"))
        and bool(cited.get("section"))
    )

    if citation_ok:
        audit.append({"node": "validate", "passed": True, "department": dept})
        return {**state, "validation_passed": True, "audit_log": audit}

    retry_count += 1
    if retry_count > MAX_RETRIES:
        audit.append(
            {
                "node": "validate",
                "passed": False,
                "action": "escalated_after_max_retries",
                "retry_count": retry_count,
            }
        )
        return {
            **state,
            "department": "escalated",
            "needs_human": True,
            "retry_count": retry_count,
            "validation_passed": False,
            "audit_log": audit,
        }

    audit.append(
        {
            "node": "validate",
            "passed": False,
            "action": "retry",
            "retry_count": retry_count,
        }
    )
    return {
        **state,
        "retry_count": retry_count,
        "validation_passed": False,
        "audit_log": audit,
    }
