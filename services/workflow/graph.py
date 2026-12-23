"""LangGraph-based CityOps ticket workflow with checkpointed human review."""

from typing import Any, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from models.classifier import MultilingualClassifier
from services.common.config import get_settings
from services.common.embeddings import MultilingualEmbedder
from services.common.events import EventPublisher
from services.common.llm import LLMAdapter
from services.common.models import Incident
from services.common.tracing import traced
from services.common.vector_store import VectorStore
from services.workflow.nodes.classify import classify_node
from services.workflow.nodes.dedupe import dedupe_node
from services.workflow.nodes.dispatch import dispatch_node
from services.workflow.nodes.geo_enrich import geo_enrich_node
from services.workflow.nodes.human_review import human_review_node
from services.workflow.nodes.prioritize import prioritize_node
from services.workflow.nodes.retrieve_policy import (
    HybridPolicyRetriever,
    retrieve_policy_node,
)
from services.workflow.nodes.route import route_node
from services.workflow.nodes.validate import validate_node


class TicketState(TypedDict, total=False):
    ticket_id: str
    source: str
    original_text: str
    masked_text: str
    detected_language: str
    english_translation: str
    normalized: dict[str, Any]
    latitude: float
    longitude: float
    ward_id: str | None
    reported_at: str
    category: str
    category_confidence: float
    classification_source: str
    incident_id: str
    duplicate_of: str | None
    pending_merge_of: str | None
    priority_escalated: bool
    related_history: list[str]
    nearby_sensitive_places: list[dict[str, Any]]
    nearby_sensors: list[dict[str, Any]]
    nearby_recent_events: list[dict[str, Any]]
    candidate_departments: list[str]
    policy_evidence: list[dict[str, Any]]
    cited_policy: dict[str, Any] | None
    department: str
    priority: str
    priority_score: float
    priority_reasons: list[str]
    needs_human: bool
    human_decision: str | None
    interrupted: bool
    status: str
    dispatched: bool
    validation_passed: bool
    retry_count: int
    audit_log: list[dict[str, Any]]


class WorkflowCheckpointer:
    """Expose pending review snapshots from the configured LangGraph saver."""

    def __init__(self, saver: BaseCheckpointSaver) -> None:
        self.saver = saver
        self.graph: Any | None = None

    def bind(self, graph: Any) -> None:
        self.graph = graph

    def load(self, ticket_id: str) -> TicketState | None:
        if self.graph is None:
            raise RuntimeError("Workflow graph is not bound to its checkpointer.")
        snapshot = self.graph.get_state(_thread_config(ticket_id))
        if not snapshot.values:
            return None
        state = dict(snapshot.values)
        state["interrupted"] = self._has_interrupt(snapshot)
        return state

    def list_pending(self) -> list[TicketState]:
        pending: list[TicketState] = []
        seen_threads: set[str] = set()
        for checkpoint in self.saver.list(None):
            configurable = checkpoint.config.get("configurable", {})
            thread_id = configurable.get("thread_id")
            if not thread_id or thread_id in seen_threads:
                continue
            seen_threads.add(thread_id)
            if self.graph is None:
                raise RuntimeError("Workflow graph is not bound to its checkpointer.")
            snapshot = self.graph.get_state(_thread_config(thread_id))
            if self._has_interrupt(snapshot):
                state = dict(snapshot.values)
                state["interrupted"] = True
                pending.append(state)
        return pending

    @staticmethod
    def _has_interrupt(snapshot: Any) -> bool:
        return any(bool(task.interrupts) for task in snapshot.tasks)

    def clear_pending(self) -> None:
        for state in self.list_pending():
            self.saver.delete_thread(state["ticket_id"])


def _thread_config(ticket_id: str) -> dict[str, dict[str, str]]:
    return {"configurable": {"thread_id": ticket_id}}


class CityOpsWorkflowGraph:
    """Compile and run the ticket workflow with LangGraph checkpoint semantics."""

    def __init__(
        self,
        retriever: HybridPolicyRetriever,
        *,
        broker: EventPublisher,
        checkpointer: BaseCheckpointSaver,
        vector_store: VectorStore | None = None,
        embedder: MultilingualEmbedder | None = None,
        classifier: MultilingualClassifier | None = None,
        llm: LLMAdapter | None = None,
        session_factory: Any | None = None,
        sensitive_places: list[dict[str, Any]] | None = None,
        sensor_events: list[dict[str, Any]] | None = None,
    ) -> None:
        self.retriever = retriever
        self.vector_store = vector_store or retriever.vector_store
        self.embedder = embedder or retriever.embedder
        self.classifier = classifier
        self.llm = llm or LLMAdapter()
        self.broker = broker
        self.session_factory = session_factory
        self.checkpointer = WorkflowCheckpointer(checkpointer)
        self._test_sensitive_places = sensitive_places
        self._test_sensor_events = sensor_events
        self._ephemeral_incidents: dict[str, dict[str, Any]] = {}
        self.graph = self._compile(checkpointer)
        self.checkpointer.bind(self.graph)

    def _geo_enrich(self, state: TicketState) -> dict[str, Any]:
        window_min = get_settings().sensor_window_minutes
        if self.session_factory is not None:
            with self.session_factory() as db:
                return geo_enrich_node(
                    state,
                    session=db,
                    sensor_window_minutes=window_min,
                )
        return geo_enrich_node(
            state,
            sensitive_places=self._test_sensitive_places or [],
            sensor_events=self._test_sensor_events or [],
            sensor_window_minutes=window_min,
        )

    def _compile(self, saver: BaseCheckpointSaver) -> Any:
        builder = StateGraph(TicketState)

        builder.add_node(
            "classify",
            lambda state: classify_node(state, classifier=self.classifier, llm=self.llm),
        )
        builder.add_node("geo_enrich", self._geo_enrich)
        builder.add_node(
            "dedupe",
            lambda state: dedupe_node(
                state,
                vector_store=self.vector_store,
                embedder=self.embedder,
                incidents_registry=(
                    None if self.session_factory is not None else self._ephemeral_incidents
                ),
            ),
        )
        builder.add_node("duplicate_priority", self._prioritize_duplicate)
        builder.add_node(
            "retrieve_policy",
            lambda state: retrieve_policy_node(state, retriever=self.retriever),
        )
        builder.add_node("route", route_node)
        builder.add_node("prioritize", self._prioritize_incident)
        builder.add_node("validate", validate_node)
        builder.add_node("human_review", self._human_review)
        builder.add_node("dispatch", self._dispatch)

        builder.add_edge(START, "classify")
        builder.add_edge("classify", "geo_enrich")
        builder.add_edge("geo_enrich", "dedupe")
        builder.add_conditional_edges(
            "dedupe",
            lambda state: "duplicate_priority" if state.get("duplicate_of") else "retrieve_policy",
            {
                "duplicate_priority": "duplicate_priority",
                "retrieve_policy": "retrieve_policy",
            },
        )
        builder.add_edge("duplicate_priority", "human_review")
        builder.add_edge("retrieve_policy", "route")
        builder.add_edge("route", "prioritize")
        builder.add_edge("prioritize", "validate")
        builder.add_conditional_edges(
            "validate",
            lambda state: (
                "human_review"
                if state.get("validation_passed") or state.get("department") == "escalated"
                else "retrieve_policy"
            ),
            {"human_review": "human_review", "retrieve_policy": "retrieve_policy"},
        )
        builder.add_edge("human_review", "dispatch")
        builder.add_edge("dispatch", END)
        return builder.compile(checkpointer=saver)

    @traced("cityops.workflow.run")
    def run(self, initial_state: TicketState) -> TicketState:
        """Run until dispatch or a checkpointed human-review interrupt."""
        ticket_id = initial_state.get("ticket_id")
        if not ticket_id:
            raise ValueError("A ticket_id is required to checkpoint workflow state.")
        state: TicketState = dict(initial_state)
        state.setdefault("audit_log", [])
        state.setdefault("retry_count", 0)
        result = self.graph.invoke(state, _thread_config(ticket_id))
        result["interrupted"] = bool(result.get("__interrupt__"))
        return result

    @traced("cityops.workflow.review_resume")
    def resume(
        self,
        ticket_id: str,
        human_decision: str,
        department_override: str | None = None,
        priority_override: str | None = None,
    ) -> TicketState:
        """Resume a pending LangGraph interrupt from its durable checkpoint."""
        state = self.checkpointer.load(ticket_id)
        if state is None or not state.get("interrupted"):
            raise KeyError(f"No pending review checkpoint found for ticket_id={ticket_id}")
        decision = {
            "decision": human_decision,
            "department_override": department_override,
            "priority_override": priority_override,
        }
        return self.graph.invoke(
            Command(resume=decision),
            _thread_config(ticket_id),
        )

    def clear_complaint_vectors(self) -> None:
        self.vector_store.clear("complaints_embeddings")
        self._ephemeral_incidents.clear()

    def _load_existing_incident(self, incident_id: str) -> dict[str, Any]:
        # R6: Read incident state from Postgres/DB as the single source of truth.
        if self.session_factory is not None:
            with self.session_factory() as db:
                inc = db.get(Incident, incident_id)
                if inc is not None:
                    return {
                        "department": inc.department,
                        "priority": inc.priority,
                        "priority_reasons": list(inc.priority_reasons or []),
                        "report_count": int(inc.report_count or 1) + 1,
                    }
        return self._ephemeral_incidents.get(incident_id, {})

    def _prioritize_duplicate(self, state: TicketState) -> dict[str, Any]:
        incident_id = state["duplicate_of"]
        existing = self._load_existing_incident(incident_id)
        report_count = existing.get("report_count", 2)
        prev_priority = existing.get("priority")
        prev_reasons = existing.get("priority_reasons")
        dup_state = dict(state)
        if prev_priority:
            dup_state["existing_priority"] = prev_priority
        if prev_reasons:
            dup_state["priority_reasons"] = list(prev_reasons)
        updated = prioritize_node(dup_state, report_count=report_count)
        rank = {"P1": 4, "P2": 3, "P3": 2, "P4": 1}
        escalated = bool(
            prev_priority is not None
            and rank.get(updated.get("priority", "P4"), 0) > rank.get(prev_priority, 0)
        )
        updated["priority_escalated"] = escalated
        updated["department"] = existing.get(
            "department", state.get("category", "escalated")
        )
        if self.session_factory is None and incident_id in self._ephemeral_incidents:
            self._ephemeral_incidents[incident_id]["priority"] = updated.get("priority")
            self._ephemeral_incidents[incident_id]["priority_reasons"] = updated.get(
                "priority_reasons", []
            )
        return updated

    def _prioritize_incident(self, state: TicketState) -> dict[str, Any]:
        updated = prioritize_node(state)
        incident_id = updated.get("incident_id")
        if (
            self.session_factory is None
            and incident_id
            and incident_id in self._ephemeral_incidents
        ):
            self._ephemeral_incidents[incident_id]["department"] = updated.get("department")
            self._ephemeral_incidents[incident_id]["priority"] = updated.get("priority")
            self._ephemeral_incidents[incident_id]["priority_reasons"] = updated.get(
                "priority_reasons", []
            )
        return updated

    @staticmethod
    def _human_review(state: TicketState) -> dict[str, Any]:
        reviewed = human_review_node(state)
        if not reviewed.get("interrupted"):
            return reviewed
        decision = interrupt(
            {
                "ticket_id": reviewed["ticket_id"],
                "priority": reviewed.get("priority"),
                "department": reviewed.get("department"),
                "priority_reasons": reviewed.get("priority_reasons", []),
            }
        )
        if not isinstance(decision, dict):
            raise TypeError("Review resume payload must be an object.")
        human_decision = decision.get("decision")
        if human_decision not in {"approved", "edited", "rejected", "merge", "keep_separate"}:
            raise ValueError(
                "Review decision must be approved, edited, rejected, merge, or keep_separate."
            )
        audit = list(reviewed.get("audit_log", []))
        audit.append({"node": "human_review", "status": "decision_received", "decision": human_decision})
        return {
            **reviewed,
            "human_decision": human_decision,
            "department": decision.get("department_override") or reviewed.get("department"),
            "priority": decision.get("priority_override") or reviewed.get("priority"),
            "interrupted": False,
            "audit_log": audit,
        }

    def _dispatch(self, state: TicketState) -> dict[str, Any]:
        return dispatch_node(state, broker=self.broker)
