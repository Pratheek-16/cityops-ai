"""Kafka/Redpanda producer and validated complaint-ingestion adapter."""

import hashlib
import json
import logging
import threading
from typing import Any

from prometheus_client import Counter
from pydantic import ValidationError

from services.common.config import get_settings
from services.common.events import EventPublisher
from services.common.schemas import ComplaintCreate
from services.normalizer.pii import mask_pii

logger = logging.getLogger(__name__)

KAFKA_DELIVERY_FAILURES = Counter(
    "cityops_kafka_delivery_failures_total",
    "Total Kafka/Redpanda delivery failures",
    ["topic"],
)


class DeliveryError(RuntimeError):
    """Raised when a Kafka/Redpanda message fails delivery or times out."""


class KafkaEventPublisher:
    """Publish JSON events to the configured Kafka-compatible broker."""

    def __init__(self, producer: Any | None = None) -> None:
        settings = get_settings()
        if producer is None:
            from confluent_kafka import Producer

            producer = Producer(
                {
                    "bootstrap.servers": settings.kafka_bootstrap_servers,
                    "acks": "all",
                    "enable.idempotence": True,
                    "linger.ms": 20,
                    "retries": 5,
                }
            )
        self.producer = producer

    def _on_telemetry_delivery(self, error: Any, message: Any) -> None:
        if error is not None:
            topic = message.topic() if message is not None else "unknown"
            KAFKA_DELIVERY_FAILURES.labels(topic=topic).inc()
            logger.error("Telemetry Kafka delivery failed for topic %r: %s", topic, error)

    def publish_confirmed(
        self,
        topic: str,
        payload: dict[str, Any],
        timeout_seconds: float = 3.0,
    ) -> None:
        """Publish and block until THIS specific message's broker callback fires (R3 1.2)."""
        done = threading.Event()
        outcome: dict[str, Any] = {"error": None}

        def _on_done(error: Any, _message: Any) -> None:
            outcome["error"] = error
            done.set()

        self.producer.produce(
            topic,
            json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            callback=_on_done,
        )
        deadline = threading.Event()
        waited = 0.0
        step = 0.05
        while not done.is_set() and waited < timeout_seconds:
            remaining = max(0.0, timeout_seconds - waited)
            self.producer.poll(min(step, remaining))
            if done.is_set():
                break
            waited += step
        _ = deadline

        if not done.is_set():
            KAFKA_DELIVERY_FAILURES.labels(topic=topic).inc()
            raise DeliveryError(
                f"Kafka delivery timed out after {timeout_seconds}s for topic {topic!r}."
            )
        if outcome["error"] is not None:
            KAFKA_DELIVERY_FAILURES.labels(topic=topic).inc()
            raise DeliveryError(
                f"Kafka delivery failed for topic {topic!r}: {outcome['error']}"
            )

    def publish(self, topic: str, payload: dict[str, Any]) -> None:
        """Non-blocking publish for optional telemetry events; records failures via Prometheus."""
        self.producer.produce(
            topic,
            json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            callback=self._on_telemetry_delivery,
        )
        self.producer.poll(0)

    def close(self) -> None:
        if self.producer.flush(10.0):
            raise TimeoutError("Kafka producer closed with pending messages.")


class ComplaintIngestor:
    """Validate inbound complaints and publish them to the durable raw topic."""

    def __init__(self, publisher: EventPublisher | None = None) -> None:
        self.settings = get_settings()
        self.publisher = publisher or KafkaEventPublisher()

    def _publish_durable(self, topic: str, payload: dict[str, Any]) -> None:
        if hasattr(self.publisher, "publish_confirmed"):
            self.publisher.publish_confirmed(topic, payload)
        else:
            self.publisher.publish(topic, payload)

    def ingest(self, raw_payload: dict[str, Any]) -> dict[str, Any]:
        try:
            complaint = ComplaintCreate.model_validate(raw_payload)
        except ValidationError as exc:
            raw_text = str(raw_payload.get("text", ""))
            self._publish_durable(
                self.settings.kafka_topic_dlq,
                {
                    "error_type": "ValidationError",
                    "attempts": 0,
                    "masked_text": mask_pii(raw_text) if raw_text else "",
                },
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
        self._publish_durable(
            self.settings.kafka_topic_complaints_raw,
            {"message_id": message_id, "complaint": complaint_message},
        )
        return {
            "status": "published",
            "topic": self.settings.kafka_topic_complaints_raw,
            "external_id": complaint.external_id,
            "message_id": message_id,
        }
