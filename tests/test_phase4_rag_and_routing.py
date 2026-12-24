"""Unit tests for Phase 4: cross-lingual policy RAG, routing, and validate loop."""

from services.common.vector_store import QdrantVectorStore
from services.workflow.nodes.retrieve_policy import (
    retrieve_policy_node,
)
from services.workflow.nodes.route import route_node
from services.workflow.nodes.validate import validate_node
from tests.fakes import build_test_retriever


def test_cross_lingual_policy_retrieval() -> None:
    retriever = build_test_retriever()
    # Telugu complaint retrieving English-only water policy
    hits = retriever.retrieve(
        query_original="ఆసుపత్రి దగ్గర నీటి పైపు పగిలింది",
        query_english="water pipe burst near hospital",
        language_filter="en",
        top_k=2,
        mode="hybrid_reranked",
    )
    assert len(hits) >= 1
    assert hits[0]["department"] == "water_sanitation"
    assert hits[0]["language"] == "en"


def test_qdrant_search_initializes_empty_collection() -> None:
    class Client:
        def __init__(self) -> None:
            self.collections: set[str] = set()

        def collection_exists(self, collection_name: str) -> bool:
            return collection_name in self.collections

        def create_collection(self, collection_name: str, vectors_config) -> None:
            self.collections.add(collection_name)

        def create_payload_index(self, **kwargs) -> None:
            return None

        def query_points(self, collection_name: str, **kwargs):
            assert collection_name in self.collections
            return type("Resp", (), {"points": []})()

    client = Client()
    store = QdrantVectorStore(vector_size=3, client=client)
    assert store.search("complaints_embeddings", [0.0, 0.0, 1.0]) == []
    assert "complaints_embeddings" in client.collections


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
    retriever = build_test_retriever()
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
