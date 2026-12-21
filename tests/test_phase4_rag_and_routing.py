"""Unit tests for Phase 4: cross-lingual policy RAG, routing, and validate loop."""

from pathlib import Path

from services.workflow.nodes.retrieve_policy import (
    HybridPolicyRetriever,
    retrieve_policy_node,
)
from services.workflow.nodes.route import route_node
from services.workflow.nodes.validate import validate_node


def test_cross_lingual_policy_retrieval() -> None:
    retriever = HybridPolicyRetriever.from_json(Path("data/policies/policies.json"))
    # Telugu complaint retrieving English-only water policy
    hits = retriever.retrieve(
        query_original="ఆసుపత్రి దగ్గర నీటి పైపు పగిలింది",
        language_filter="en",
        top_k=2,
        mode="hybrid_reranked",
    )
    assert len(hits) >= 1
    assert hits[0]["department"] == "water_sanitation"
    assert hits[0]["language"] == "en"


def test_route_escalates_without_policy() -> None:
    out = route_node({"ticket_id": "T-NO-POL", "policy_evidence": [], "audit_log": []})
    assert out["department"] == "escalated"
    assert out["cited_policy"] is None
    assert out["needs_human"] is True


def test_validate_retry_and_escalate() -> None:
    # Mismatched department triggers retry up to MAX_RETRIES, then escalates
    state = {
        "ticket_id": "T-VAL",
        "department": "fire_emergency",
        "cited_policy": {"policy_id": "POL-WAT-01", "department": "water_sanitation", "section": "3.2"},
        "policy_evidence": [{"policy_id": "POL-WAT-01", "department": "water_sanitation", "section": "3.2"}],
        "retry_count": 0,
        "audit_log": [],
    }
    r1 = validate_node(state)
    assert r1["validation_passed"] is False
    assert r1["retry_count"] == 1
    assert r1["department"] == "fire_emergency"

    r2 = validate_node(r1)
    assert r2["retry_count"] == 2

    r3 = validate_node(r2)
    assert r3["retry_count"] == 3
    assert r3["department"] == "escalated"
    assert r3["needs_human"] is True


def test_retrieve_and_route_end_to_end() -> None:
    retriever = HybridPolicyRetriever.from_json(Path("data/policies/policies.json"))
    state = {
        "ticket_id": "T-E2E",
        "original_text": "Strong gas leak smell near Madhapur market",
        "masked_text": "Strong gas leak smell near Madhapur market",
        "english_translation": "Strong gas leak smell near Madhapur market",
        "category": "fire_emergency",
        "audit_log": [],
    }
    s1 = retrieve_policy_node(state, retriever=retriever)
    s2 = route_node(s1)
    s3 = validate_node(s2)
    assert s3["department"] == "fire_emergency"
    assert s3["cited_policy"]["policy_id"] == "POL-GAS-01"
    assert s3["validation_passed"] is True
