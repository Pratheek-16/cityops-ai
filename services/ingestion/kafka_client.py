"""Idempotent Kafka/Redpanda ingestion client with DLQ and in-memory fallback."""

from collections import deque
from dataclasses import dataclass, field
import json
from typing import Any, Callable

from services.common.config import get_settings
from services.common.schemas import ComplaintCreate


@dataclass
class InMemoryBroker:
    """Thread-safe local broker fallback when Redpanda/Kafka is unavailable."""

    topics: dict[str, deque[dict[str, Any]]] = field(default_factory=dict)

    def publish(self, topic: str, payload: dict[str, Any]) -> None:
        self.topics.setdefault(topic, deque()).append(payload)

    def consume(self, topic: str, max_messages: int = 100) -> list[dict[str, Any]]:
        q = self.topics.get(topic)
        if not q:
            return []
        items = []
        while q and len(items) < max_messages:
            items.append(q.popleft())
        return items


class ComplaintIngestor:
    """Ingests complaints idempotently and routes invalid payloads to DLQ."""

    def __init__(
        self,
        broker: InMemoryBroker | None = None,
        kafka_producer: Any | None = None,
    ) -> None:
        self.settings = get_settings()
        self.broker = broker or InMemoryBroker()
        self.kafka_producer = kafka_producer
        self._seen_keys: set[str] = set()

    def _publish(self, topic: str, payload: dict[str, Any]) -> None:
        if self.kafka_producer is not None:
            self.kafka_producer.produce(topic, json.dumps(payload).encode("utf-8"))
            self.kafka_producer.flush(1.0)
        else:
            self.broker.publish(topic, payload)

    def ingest(self, raw_payload: dict[str, Any]) -> dict[str, Any]:
        """Validate, deduplicate by external_id, and publish to complaints.raw or DLQ."""
        try:
            complaint = ComplaintCreate.model_validate(raw_payload)
        except Exception as exc:
            dlq_record = {
                "error": str(exc),
                "raw_payload": raw_payload,
            }
            self._publish(self.settings.kafka_topic_dlq, dlq_record)
            return {"status": "dlq", "error": str(exc)}

        idem_key = complaint.external_id
        if idem_key and idem_key in self._seen_keys:
            return {"status": "duplicate_skipped", "external_id": idem_key}

        if idem_key:
            self._seen_keys.add(idem_key)

        message = complaint.model_dump(mode="json")
        self._publish(self.settings.kafka_topic_complaints_raw, message)
        return {"status": "published", "topic": self.settings.kafka_topic_complaints_raw}

    def consume_raw(
        self, handler: Callable[[dict[str, Any]], Any], max_messages: int = 100
    ) -> int:
        """Consume messages from complaints.raw and send failures to DLQ."""
        messages = self.broker.consume(
            self.settings.kafka_topic_complaints_raw, max_messages=max_messages
        )
        processed = 0
        for msg in messages:
            try:
                handler(msg)
                processed += 1
            except Exception as exc:
                self._publish(
                    self.settings.kafka_topic_dlq,
                    {"error": str(exc), "raw_payload": msg},
                )
        return processed
