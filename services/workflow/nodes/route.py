"""Workflow node 5: policy-grounded department routing with strict citation guardrail."""

from typing import Any


def route_node(
    state: dict[str, Any],
    min_evidence_score: float = 0.20,
) -> dict[str, Any]:
    """Choose department strictly from retrieved policy_evidence; escalate if unsupported."""
    evidence: list[dict[str, Any]] = state.get("policy_evidence", [])
    audit = list(state.get("audit_log", []))
    needs_human = bool(state.get("needs_human", False))

    if not evidence or evidence[0].get("score", 0.0) < min_evidence_score:
        audit.append({"node": "route", "decision": "escalated_no_policy"})
        return {
            **state,
            "department": "escalated",
            "cited_policy": None,
            "needs_human": True,
            "audit_log": audit,
        }

    top = evidence[0]
    # Check for conflicting departments among top 2 chunks with close scores
    if (
        len(evidence) > 1
        and evidence[1]["department"] != top["department"]
        and (top["score"] - evidence[1]["score"]) < 0.05
    ):
        needs_human = True

    audit.append(
        {
            "node": "route",
            "department": top["department"],
            "cited_policy_id": top["policy_id"],
            "cited_section": top["section"],
            "needs_human": needs_human,
        }
    )

    return {
        **state,
        "department": top["department"],
        "cited_policy": top,
        "candidate_departments": list({e["department"] for e in evidence}),
        "needs_human": needs_human,
        "audit_log": audit,
    }
