"""Workflow node 9: dispatch department ticket, emit Kafka event, webhook/email stub."""

from datetime import datetime
from typing import Any

from services.common.config import get_settings
from services.ingestion.kafka_client import InMemoryBroker


def dispatch_node(
    state: dict[str, Any],
    broker: InMemoryBroker | None = None,
    dispatched_log: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Emit tickets.events message, trigger webhook/email stub, and finalize audit log."""
    settings = get_settings()
    audit = list(state.get("audit_log", []))

    if state.get("human_decision") == "rejected":
        audit.append({"node": "dispatch", "status": "rejected_by_human"})
        return {**state, "status": "resolved", "dispatched": False, "audit_log": audit}

    event_payload = {
        "ticket_id": state["ticket_id"],
        "incident_id": state.get("incident_id"),
        "department": state.get("department", "escalated"),
        "priority": state.get("priority", "P3"),
        "detected_language": state.get("detected_language", "en"),
        "original_text": state.get("original_text", ""),
        "english_translation": state.get("english_translation", ""),
        "cited_policy": state.get("cited_policy"),
        "dispatched_at": datetime.utcnow().isoformat(),
    }

    if broker is not None:
        broker.publish(settings.kafka_topic_tickets_events, event_payload)

    if dispatched_log is not None:
        dispatched_log.append(
            {
                "channel": "webhook_email_stub",
                "recipient_dept": event_payload["department"],
                "ticket_id": event_payload["ticket_id"],
            }
        )

    audit.append(
        {
            "node": "dispatch",
            "status": "dispatched",
            "department": event_payload["department"],
            "priority": event_payload["priority"],
        }
    )

    return {
        **state,
        "status": "dispatched",
        "dispatched": True,
        "audit_log": audit,
    }
