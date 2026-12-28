"""Workflow node 9: dispatch department ticket, emit Kafka event, webhook/email stub."""

from datetime import UTC, datetime
from typing import Any

from services.common.config import get_settings
from services.common.events import EventPublisher


def dispatch_node(
    state: dict[str, Any],
    broker: EventPublisher,
) -> dict[str, Any]:
    """Emit a durable department-dispatch event and finalize the audit log."""
    settings = get_settings()
    audit = list(state.get("audit_log", []))

    if state.get("human_decision") == "rejected":
        audit.append({"node": "dispatch", "status": "rejected_by_human"})
        return {**state, "status": "rejected", "dispatched": False, "audit_log": audit}

    event_payload = {
        "ticket_id": state["ticket_id"],
        "incident_id": state.get("incident_id"),
        "department": state.get("department", "escalated"),
        "priority": state.get("priority", "P3"),
        "detected_language": state.get("detected_language", "en"),
        "masked_text": state.get("masked_text", state.get("original_text", "")),
        "english_translation": state.get("english_translation", ""),
        "cited_policy": state.get("cited_policy"),
        "dispatched_at": datetime.now(UTC).isoformat(),
    }

    if hasattr(broker, "publish_confirmed"):
        broker.publish_confirmed(settings.kafka_topic_tickets_events, event_payload)
    else:
        broker.publish(settings.kafka_topic_tickets_events, event_payload)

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
