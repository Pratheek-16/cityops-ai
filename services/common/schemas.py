"""Pydantic schemas for CityOps AI messages, APIs, and domain entities."""

from datetime import UTC, datetime, timedelta
from enum import Enum
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, field_validator


def _utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class LanguageCode(str, Enum):
    EN = "en"
    TE = "te"
    HI = "hi"
    MIXED = "mixed"
    UNKNOWN = "unknown"


class PriorityLevel(str, Enum):
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"
    P4 = "P4"


class TicketStatus(str, Enum):
    OPEN = "open"
    IN_REVIEW = "in_review"
    DISPATCHED = "dispatched"
    RESOLVED = "resolved"
    ESCALATED = "escalated"


class ComplaintCreate(BaseModel):
    """Inbound citizen complaint payload."""

    external_id: str | None = Field(default=None, max_length=64)
    ingestion_id: str | None = Field(default=None, max_length=64, exclude=True)
    source: str = Field(
        default="web",
        max_length=32,
        description=(
            "Ingestion channel: web, online_review, phone, whatsapp, offline_register, other"
        ),
    )
    text: str = Field(..., min_length=3, max_length=5000)
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    language_hint: LanguageCode | None = None
    is_synthetic: bool = False
    reported_at: datetime = Field(default_factory=_utc_now)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("reported_at")
    @classmethod
    def _validate_reported_at(cls, value: datetime) -> datetime:
        """Reject timestamps far in the future or implausibly far in the past (G8)."""
        now = datetime.now(UTC)
        ref = value.astimezone(UTC) if value.tzinfo is not None else value.replace(tzinfo=UTC)
        if ref > now + timedelta(days=1):
            raise ValueError("reported_at cannot be more than 1 day in the future.")
        if ref < now - timedelta(days=3650):
            raise ValueError("reported_at cannot be more than 10 years in the past.")
        return value


class ComplaintNormalized(BaseModel):
    """Normalized complaint stored and published to the workflow."""

    ticket_id: UUID = Field(default_factory=uuid4)
    external_id: str | None = None
    ingestion_id: str | None = None
    source: str = "web"
    original_text: str
    masked_text: str
    detected_language: LanguageCode
    english_translation: str
    translation_is_machine: bool = True
    latitude: float
    longitude: float
    ward_id: str | None = None
    ward_name: str | None = None
    is_synthetic: bool = False
    reported_at: datetime
    created_at: datetime = Field(default_factory=_utc_now)


class SensorReading(BaseModel):
    """Telemetry reading from traffic or water sensors."""

    sensor_id: str
    sensor_type: str = Field(..., pattern="^(traffic|water)$")
    ward_id: str
    latitude: float
    longitude: float
    metric_name: str
    value: float
    unit: str
    is_anomaly: bool = False
    anomaly_reason: str | None = None
    recorded_at: datetime = Field(default_factory=_utc_now)


class PolicyCitation(BaseModel):
    """Retrieved municipal policy chunk with citation metadata."""

    policy_id: str
    title: str
    department: str
    section: str
    effective_date: str
    version: str
    language: str = "en"
    snippet: str
    score: float


class IncidentSummary(BaseModel):
    """Aggregated incident entity grouping duplicate complaints."""

    incident_id: UUID
    title: str
    category: str
    department: str | None = None
    priority: PriorityLevel
    status: TicketStatus
    report_count: int = 1
    ward_id: str | None = None
    latitude: float
    longitude: float
    priority_reasons: list[str] = Field(default_factory=list)
    cited_policy: PolicyCitation | None = None
    created_at: datetime
    updated_at: datetime
