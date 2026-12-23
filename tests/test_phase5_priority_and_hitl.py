"""Unit tests for Phase 5: priority scoring, HITL interrupt/resume, and dispatch."""

from langgraph.checkpoint.memory import InMemorySaver

from services.workflow.graph import CityOpsWorkflowGraph
from services.workflow.nodes.prioritize import prioritize_node
from tests.fakes import InMemoryBroker, build_test_retriever


def test_prioritize_reasons_and_p1() -> None:
    state = {
        "category": "water_sanitation",
        "original_text": "Water main burst near hospital",
        "english_translation": "Water main burst near hospital",
        "nearby_sensitive_places": [{"name": "City General Hospital"}],
        "nearby_sensors": [{"is_anomaly": True}],
        "audit_log": [],
    }
    out = prioritize_node(state, report_count=3, weather_alert=True)
    assert out["priority"] == "P1"
    from services.workflow.nodes.human_review import should_interrupt

    assert should_interrupt(out) is True
    assert len(out["priority_reasons"]) >= 4


def test_workflow_p1_interrupt_checkpoint_resume_and_dispatch() -> None:
    retriever = build_test_retriever()
    graph = CityOpsWorkflowGraph(
        retriever=retriever,
        broker=InMemoryBroker(),
        checkpointer=InMemorySaver(),
        sensitive_places=[
            {
                "place_id": "SP01",
                "name": "City General Hospital",
                "place_type": "hospital",
                "latitude": 17.3725,
                "longitude": 78.4625,
            }
        ],
    )

    # 1. Gas leak -> P1 -> interrupts for human review
    paused = graph.run(
        {
            "ticket_id": "T-HITL-1",
            "original_text": "Strong gas leak smell near Madhapur market!",
            "masked_text": "Strong gas leak smell near Madhapur market!",
            "english_translation": "Strong gas leak smell near Madhapur market!",
            "detected_language": "en",
            "latitude": 17.3730,
            "longitude": 78.5365,
            "reported_at": "2026-12-14T11:00:00",
        }
    )
    assert paused["priority"] == "P1"
    assert paused.get("interrupted") is True
    assert len(graph.checkpointer.list_pending()) == 1

    # 2. Operator approves -> resumes from checkpoint and dispatches
    resumed = graph.resume("T-HITL-1", human_decision="approved")
    assert resumed["status"] == "dispatched"
    assert resumed["dispatched"] is True
    assert len(graph.checkpointer.list_pending()) == 0
    assert len(graph.broker.topics["tickets.events"]) == 1


def test_duplicate_skips_routing_and_reprioritizes() -> None:
    retriever = build_test_retriever()
    graph = CityOpsWorkflowGraph(
        retriever=retriever,
        broker=InMemoryBroker(),
        checkpointer=InMemorySaver(),
    )

    # First complaint (P3 solid waste) -> auto-dispatches
    first = graph.run(
        {
            "ticket_id": "T-DUP-1",
            "original_text": "Garbage bin overflowing outside Kukatpally Govt School.",
            "masked_text": "Garbage bin overflowing outside Kukatpally Govt School.",
            "english_translation": "Garbage bin overflowing outside Kukatpally Govt School.",
            "detected_language": "en",
            "latitude": 17.3982,
            "longitude": 78.4875,
            "reported_at": "2026-12-14T11:00:00",
        }
    )
    assert first["dispatched"] is True
    assert first["department"] == "solid_waste"

    # Cross-language Telugu duplicate -> skips retrieve_policy & route
    second = graph.run(
        {
            "ticket_id": "T-DUP-2",
            "original_text": "కూకట్‌పల్లి ప్రభుత్వ పాఠశాల బయట చెత్త డబ్బా మూడు రోజులుగా పొంగిపొర్లుతోంది.",
            "masked_text": "కూకట్‌పల్లి ప్రభుత్వ పాఠశాల బయట చెత్త డబ్బా మూడు రోజులుగా పొంగిపొర్లుతోంది.",
            "english_translation": "Garbage bin overflowing outside Kukatpally Govt School.",
            "detected_language": "te",
            "latitude": 17.3983,
            "longitude": 78.4876,
            "reported_at": "2026-12-14T11:15:00",
        }
    )
    assert second["duplicate_of"] == first["incident_id"]
    nodes_run = [entry["node"] for entry in second["audit_log"]]
    assert "retrieve_policy" not in nodes_run
    assert "route" not in nodes_run
    assert "prioritize" in nodes_run
