"""9-node CityOps Ticket Workflow with conditional edges, retries, and checkpointing."""

from typing import Any, TypedDict

from models.classifier import MultilingualClassifier
from services.common.embeddings import MultilingualEmbedder
from services.common.llm import LLMAdapter
from services.common.vector_store import VectorStore
from services.ingestion.kafka_client import InMemoryBroker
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
    incident_id: str
    duplicate_of: str | None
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


class CheckpointStore:
    """In-memory / SQLite-compatible checkpointer for paused workflow states."""

    def __init__(self) -> None:
        self._checkpoints: dict[str, TicketState] = {}

    def save(self, ticket_id: str, state: TicketState) -> None:
        self._checkpoints[ticket_id] = dict(state)

    def load(self, ticket_id: str) -> TicketState | None:
        s = self._checkpoints.get(ticket_id)
        return dict(s) if s is not None else None

    def delete(self, ticket_id: str) -> None:
        self._checkpoints.pop(ticket_id, None)

    def clear(self) -> None:
        self._checkpoints.clear()

    def list_pending(self) -> list[TicketState]:
        return [dict(s) for s in self._checkpoints.values() if s.get("interrupted")]


class CityOpsWorkflowGraph:
    """Orchestrates the 9-node ticket pipeline with interrupt-based HITL."""

    def __init__(
        self,
        retriever: HybridPolicyRetriever,
        vector_store: VectorStore | None = None,
        embedder: MultilingualEmbedder | None = None,
        classifier: MultilingualClassifier | None = None,
        llm: LLMAdapter | None = None,
        broker: InMemoryBroker | None = None,
        checkpointer: CheckpointStore | None = None,
        sensitive_places: list[dict[str, Any]] | None = None,
        sensor_events: list[dict[str, Any]] | None = None,
    ) -> None:
        self.retriever = retriever
        self.vector_store = vector_store or VectorStore()
        self.embedder = embedder or MultilingualEmbedder()
        self.classifier = classifier
        self.llm = llm or LLMAdapter()
        self.broker = broker or InMemoryBroker()
        self.checkpointer = checkpointer or CheckpointStore()
        self.sensitive_places = sensitive_places or []
        self.sensor_events = sensor_events or []
        self.incidents_registry: dict[str, dict[str, Any]] = {}
        self.dispatched_log: list[dict[str, Any]] = []

    def run(self, initial_state: TicketState) -> TicketState:
        """Execute workflow up to dispatch or human_review interrupt."""
        state: TicketState = dict(initial_state)
        state.setdefault("audit_log", [])
        state.setdefault("retry_count", 0)

        state = classify_node(state, classifier=self.classifier, llm=self.llm)
        state = geo_enrich_node(
            state,
            sensitive_places=self.sensitive_places,
            sensor_events=self.sensor_events,
        )
        state = dedupe_node(
            state,
            vector_store=self.vector_store,
            embedder=self.embedder,
            incidents_registry=self.incidents_registry,
        )

        # Conditional edge: duplicate complaints skip routing & only re-prioritize
        if state.get("duplicate_of"):
            inc_id = state["duplicate_of"]
            rep_count = self.incidents_registry.get(inc_id, {}).get("report_count", 2)
            state = prioritize_node(state, report_count=rep_count)
            state["department"] = self.incidents_registry.get(inc_id, {}).get(
                "department", state.get("category", "escalated")
            )
            state = human_review_node(state)
            if state.get("interrupted"):
                self.checkpointer.save(state["ticket_id"], state)
                return state
            return dispatch_node(state, broker=self.broker, dispatched_log=self.dispatched_log)

        # Non-duplicate path: retrieve_policy -> route -> prioritize -> validate (max 2 retries)
        for _ in range(3):
            state = retrieve_policy_node(state, retriever=self.retriever)
            state = route_node(state)
            state = prioritize_node(state)
            state = validate_node(state)
            if state.get("validation_passed") or state.get("department") == "escalated":
                break

        inc_id = state.get("incident_id")
        if inc_id and inc_id in self.incidents_registry:
            self.incidents_registry[inc_id]["department"] = state.get("department")
            self.incidents_registry[inc_id]["priority"] = state.get("priority")

        state = human_review_node(state)
        if state.get("interrupted"):
            self.checkpointer.save(state["ticket_id"], state)
            return state

        return dispatch_node(state, broker=self.broker, dispatched_log=self.dispatched_log)

    def resume(
        self,
        ticket_id: str,
        human_decision: str,
        department_override: str | None = None,
        priority_override: str | None = None,
    ) -> TicketState:
        """Resume an interrupted ticket from checkpoint after operator decision."""
        state = self.checkpointer.load(ticket_id)
        if state is None:
            raise KeyError(f"No checkpoint found for ticket_id={ticket_id}")

        state["human_decision"] = human_decision
        if department_override:
            state["department"] = department_override
        if priority_override:
            state["priority"] = priority_override

        state = human_review_node(state)
        result = dispatch_node(state, broker=self.broker, dispatched_log=self.dispatched_log)
        self.checkpointer.delete(ticket_id)
        return result
