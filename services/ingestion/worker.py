"""At-least-once Kafka complaint worker with bounded retries and DLQ delivery."""

import json
import logging
import time
from collections.abc import Callable
from typing import Any

import httpx

from services.common.config import get_settings
from services.common.events import EventPublisher
from services.ingestion.kafka_client import KafkaEventPublisher

logger = logging.getLogger(__name__)


class ComplaintWorker:
    """Consume raw complaint records, retry processing, and commit only resolved records."""

    def __init__(
        self,
        consumer: Any,
        dlq_publisher: EventPublisher,
        handler: Callable[[dict[str, Any]], None],
        *,
        dlq_topic: str,
        max_attempts: int = 5,
        retry_delay_seconds: float = 1.0,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("Worker must allow at least one processing attempt.")
        self.consumer = consumer
        self.dlq_publisher = dlq_publisher
        self.handler = handler
        self.dlq_topic = dlq_topic
        self.max_attempts = max_attempts
        self.retry_delay_seconds = retry_delay_seconds

    def run_once(self, timeout: float = 1.0) -> bool:
        message = self.consumer.poll(timeout)
        if message is None:
            return False
        if message.error():
            raise RuntimeError(f"Kafka consumer error: {message.error()}")

        raw_value = message.value()
        try:
            payload = json.loads(raw_value.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            self.dlq_publisher.publish(
                self.dlq_topic,
                {
                    "error_type": type(exc).__name__,
                    "attempts": 0,
                    "raw_payload": raw_value.decode("utf-8", errors="replace"),
                },
            )
            self.consumer.commit(message=message, asynchronous=False)
            return True
        last_error: Exception | None = None
        for attempt in range(1, self.max_attempts + 1):
            try:
                self.handler(payload)
                self.consumer.commit(message=message, asynchronous=False)
                return True
            except Exception as exc:  # noqa: BLE001 - all handler failures follow retry/DLQ policy
                last_error = exc
                if attempt < self.max_attempts:
                    time.sleep(self.retry_delay_seconds * min(2 ** (attempt - 1), 8))

        self.dlq_publisher.publish(
            self.dlq_topic,
            {
                "error_type": type(last_error).__name__ if last_error else "UnknownError",
                "attempts": self.max_attempts,
                "raw_payload": payload,
            },
        )
        self.consumer.commit(message=message, asynchronous=False)
        logger.error(
            "Complaint sent to DLQ after %s attempts (error type: %s)",
            self.max_attempts,
            type(last_error).__name__ if last_error else "UnknownError",
        )
        return True

    def run_forever(self) -> None:
        while True:
            self.run_once()


def build_worker() -> ComplaintWorker:
    """Create the production Kafka consumer and authenticated API processing handler."""
    from confluent_kafka import Consumer

    settings = get_settings()
    if not settings.internal_worker_token:
        raise RuntimeError("INTERNAL_WORKER_TOKEN must be configured for the complaint worker.")

    consumer = Consumer(
        {
            "bootstrap.servers": settings.kafka_bootstrap_servers,
            "group.id": "cityops-complaint-workers",
            "enable.auto.commit": False,
            "auto.offset.reset": "earliest",
        }
    )
    consumer.subscribe([settings.kafka_topic_complaints_raw])
    producer = KafkaEventPublisher()

    def process(payload: dict[str, Any]) -> None:
        message_id = payload.get("message_id")
        complaint = payload.get("complaint")
        if not isinstance(message_id, str) or not isinstance(complaint, dict):
            raise TypeError("Raw complaint record is missing its message id or payload.")
        complaint_payload = {**complaint, "ingestion_id": message_id}
        response = httpx.post(
            f"{settings.api_internal_url.rstrip('/')}/internal/complaints/process",
            headers={"X-CityOps-Worker-Token": settings.internal_worker_token},
            json=complaint_payload,
            timeout=60.0,
        )
        response.raise_for_status()

    return ComplaintWorker(
        consumer,
        producer,
        process,
        dlq_topic=settings.kafka_topic_dlq,
    )
