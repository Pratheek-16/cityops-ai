"""Event-publisher interface shared by workflow and ingestion adapters."""

from typing import Any, Protocol


class EventPublisher(Protocol):
    def publish(self, topic: str, payload: dict[str, Any]) -> None: ...
