"""Kafka/Redpanda producer and validated complaint-ingestion adapter."""

import hashlib
import json
from typing import Any

from pydantic import ValidationError

from services.common.config import get_settings
from services.common.events import EventPublisher
from services.common.schemas import ComplaintCreate


class KafkaEventPublisher:
    """Publish JSON events to the configured Kafka-compatible broker."""

    def __init__(self, producer: Any | None = None) -> None:
        settings = get_settings()
        if producer is None:
            from confluent_kafka import Producer

            producer = Producer({"bootstrap.servers": settings.kafka_bootstrap_servers})
        self.producer = producer

    def publish(self, topic: str, payload: dict[str, Any]) -> None:
        delivery_errors: list[str] = []

        def delivered(error: Any, message: Any) -> None:
            if error is not None:
                delivery_errors.append(str(error))

        self.producer.produce(
            topic,
            json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            callback=delivered,
        )
        if self.producer.flush(10.0):
            raise TimeoutError(f"Kafka delivery timed out for topic {topic!r}.")
        if delivery_errors:
            raise RuntimeError(f"Kafka delivery failed for topic {topic!r}.")

    def close(self) -> None:
        if self.producer.flush(10.0):
            raise TimeoutError("Kafka producer closed with pending messages.")


class ComplaintIngestor:
    """Validate inbound complaints and publish them to the durable raw topic."""

    def __init__(self, publisher: EventPublisher | None = None) -> None:
        self.settings = get_settings()
        self.publisher = publisher or KafkaEventPublisher()

    def ingest(self, raw_payload: dict[str, Any]) -> dict[str, Any]:
        try:
            complaint = ComplaintCreate.model_validate(raw_payload)
        except ValidationError as exc:
            self.publisher.publish(
                self.settings.kafka_topic_dlq,
                {"error": str(exc), "raw_payload": raw_payload},
            )
            return {"status": "dlq", "error": str(exc)}

        complaint_message = complaint.model_dump(mode="json")
        message_id = hashlib.sha256(
            json.dumps(
                raw_payload,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        self.publisher.publish(
            self.settings.kafka_topic_complaints_raw,
            {"message_id": message_id, "complaint": complaint_message},
        )
        return {
            "status": "published",
            "topic": self.settings.kafka_topic_complaints_raw,
            "external_id": complaint.external_id,
            "message_id": message_id,
        }
