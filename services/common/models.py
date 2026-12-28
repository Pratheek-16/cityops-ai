"""SQLAlchemy ORM models for CityOps AI with PostGIS support."""

import uuid
from datetime import UTC, datetime


def _utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, relationship

try:
    from geoalchemy2 import Geometry  # type: ignore
except ImportError:
    Geometry = None


class PortableGeometry(TypeDecorator):
    """Uses PostGIS Geometry on PostgreSQL and Text (WKT) on SQLite for unit tests."""

    impl = Text
    cache_ok = True

    def __init__(self, geometry_type: str = "POINT", srid: int = 4326):
        super().__init__()
        self.geometry_type = geometry_type
        self.srid = srid

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql" and Geometry is not None:
            return dialect.type_descriptor(
                Geometry(geometry_type=self.geometry_type, srid=self.srid)
            )
        return dialect.type_descriptor(Text())


class Base(DeclarativeBase):
    pass


class Ward(Base):
    __tablename__ = "wards"

    ward_id = Column(String(32), primary_key=True)
    name = Column(String(128), nullable=False)
    population = Column(Integer, nullable=True)
    geom = Column(PortableGeometry("POLYGON", 4326), nullable=False)


class SensitivePlace(Base):
    __tablename__ = "sensitive_places"

    place_id = Column(String(64), primary_key=True)
    name = Column(String(200), nullable=False)
    place_type = Column(String(64), nullable=False)  # school, hospital, fire_station
    ward_id = Column(String(32), ForeignKey("wards.ward_id"), nullable=True)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    geom = Column(PortableGeometry("POINT", 4326), nullable=False)


class Incident(Base):
    __tablename__ = "incidents"

    incident_id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    title = Column(String(256), nullable=False)
    category = Column(String(64), nullable=False, index=True)
    department = Column(String(64), nullable=True, index=True)
    priority = Column(String(8), nullable=False, default="P3", index=True)
    status = Column(String(32), nullable=False, default="open", index=True)
    report_count = Column(Integer, nullable=False, default=1)
    ward_id = Column(String(32), ForeignKey("wards.ward_id"), nullable=True, index=True)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    geom = Column(PortableGeometry("POINT", 4326), nullable=False)
    priority_reasons = Column(JSON, nullable=False, default=list)
    cited_policy = Column(JSON, nullable=True)
    sla_due_at = Column(DateTime, nullable=True)
    assigned_team = Column(String(128), nullable=True)
    assignee = Column(String(128), nullable=True)
    eta_at = Column(DateTime, nullable=True)
    first_response_at = Column(DateTime, nullable=True)
    resolved_at = Column(DateTime, nullable=True)
    closed_at = Column(DateTime, nullable=True)
    resolution_note = Column(Text, nullable=True)
    reopened_count = Column(Integer, nullable=False, default=0)
    recurrence_of = Column(String(36), nullable=True, index=True)
    created_at = Column(DateTime, nullable=False, default=_utc_now)
    updated_at = Column(DateTime, nullable=False, default=_utc_now, onupdate=_utc_now)

    tickets = relationship("Ticket", back_populates="incident")


class Ticket(Base):
    __tablename__ = "tickets"
    __table_args__ = (
        UniqueConstraint("source", "external_id", name="uq_ticket_source_external_id"),
        UniqueConstraint("ingestion_id", name="uq_ticket_ingestion_id"),
    )

    ticket_id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    external_id = Column(String(64), nullable=True)
    ingestion_id = Column(String(64), nullable=True)
    incident_id = Column(String(36), ForeignKey("incidents.incident_id"), nullable=True, index=True)
    source = Column(String(32), nullable=False, default="web")
    original_text = Column(Text, nullable=False)
    masked_text = Column(Text, nullable=False)
    detected_language = Column(String(16), nullable=False, index=True)
    english_translation = Column(Text, nullable=False)
    translation_is_machine = Column(Boolean, nullable=False, default=True)
    category = Column(String(64), nullable=True, index=True)
    category_confidence = Column(Float, nullable=True)
    department = Column(String(64), nullable=True, index=True)
    priority = Column(String(8), nullable=False, default="P3")
    status = Column(String(32), nullable=False, default="open", index=True)
    ward_id = Column(String(32), ForeignKey("wards.ward_id"), nullable=True, index=True)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    geom = Column(PortableGeometry("POINT", 4326), nullable=False)
    is_synthetic = Column(Boolean, nullable=False, default=False)
    needs_human = Column(Boolean, nullable=False, default=False)
    human_decision = Column(String(32), nullable=True)
    pending_merge_of = Column(String(36), nullable=True, index=True)
    audit_log = Column(JSON, nullable=False, default=list)
    reported_at = Column(DateTime, nullable=False, default=_utc_now)
    created_at = Column(DateTime, nullable=False, default=_utc_now)

    incident = relationship("Incident", back_populates="tickets")


class SensorEvent(Base):
    __tablename__ = "sensor_events"

    event_id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    sensor_id = Column(String(64), nullable=False, index=True)
    sensor_type = Column(String(32), nullable=False, index=True)
    ward_id = Column(String(32), ForeignKey("wards.ward_id"), nullable=True, index=True)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    metric_name = Column(String(64), nullable=False)
    value = Column(Float, nullable=False)
    unit = Column(String(32), nullable=False)
    is_anomaly = Column(Boolean, nullable=False, default=False, index=True)
    anomaly_reason = Column(String(256), nullable=True)
    recorded_at = Column(DateTime, nullable=False, default=_utc_now, index=True)


class PolicyDocument(Base):
    __tablename__ = "policy_documents"

    policy_id = Column(String(64), primary_key=True)
    title = Column(String(256), nullable=False)
    department = Column(String(64), nullable=False, index=True)
    section = Column(String(64), nullable=False)
    effective_date = Column(String(32), nullable=False)
    version = Column(String(16), nullable=False)
    language = Column(String(16), nullable=False, default="en")
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, default=_utc_now)


class Briefing(Base):
    __tablename__ = "briefings"

    briefing_id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    briefing_date = Column(String(16), nullable=False, unique=True)
    summary_markdown = Column(Text, nullable=False)
    html_path = Column(String(256), nullable=True)
    pdf_path = Column(String(256), nullable=True)
    fact_check_passed = Column(Boolean, nullable=False, default=False)
    metrics_snapshot = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime, nullable=False, default=_utc_now)


class IncidentEvent(Base):
    """Append-only lifecycle timeline event for an incident (R3 3.1)."""

    __tablename__ = "incident_events"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    incident_id = Column(String(36), ForeignKey("incidents.incident_id"), nullable=False, index=True)
    event_type = Column(String(64), nullable=False)
    actor = Column(String(255), nullable=False)
    from_status = Column(String(32), nullable=True)
    to_status = Column(String(32), nullable=True)
    note = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, default=_utc_now, index=True)


class WorkOrder(Base):
    """Department work order tied to an incident (R3 3.1)."""

    __tablename__ = "work_orders"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    incident_id = Column(String(36), ForeignKey("incidents.incident_id"), nullable=False, index=True)
    department = Column(String(64), nullable=False, index=True)
    assignee = Column(String(128), nullable=True)
    status = Column(String(32), nullable=False, default="assigned", index=True)
    eta_at = Column(DateTime, nullable=True)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    completion_note = Column(Text, nullable=True)
    completion_asset_id = Column(String(128), nullable=True)
    created_at = Column(DateTime, nullable=False, default=_utc_now)


class Citizen(Base):
    """Separate citizen account table (never mixed with staff users; R3 4.1)."""

    __tablename__ = "citizens"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    login_id = Column(String(255), nullable=False, unique=True, index=True)
    password_hash = Column(String(512), nullable=False)
    display_name = Column(String(128), nullable=True)
    preferred_language = Column(String(8), nullable=False, default="en")
    is_active = Column(Boolean, nullable=False, default=True)
    token_version = Column(Integer, nullable=False, default=0)
    failed_login_count = Column(Integer, nullable=False, default=0)
    locked_until = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=_utc_now)
    last_login_at = Column(DateTime, nullable=True)


class CitizenRecoveryCode(Base):
    """One-time hashed recovery codes for citizen password reset (R3 4.1)."""

    __tablename__ = "citizen_recovery_codes"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    citizen_id = Column(String(36), ForeignKey("citizens.id"), nullable=False, index=True)
    code_hash = Column(String(512), nullable=False)
    used_at = Column(DateTime, nullable=True)


class CitizenComplaint(Base):
    """Website complaint submitted by a citizen account (R3 4.2)."""

    __tablename__ = "citizen_complaints"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    citizen_id = Column(String(36), ForeignKey("citizens.id"), nullable=True, index=True)
    tracking_code = Column(String(16), nullable=False, unique=True, index=True)
    text = Column(Text, nullable=False)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    language_hint = Column(String(8), nullable=True)
    status = Column(String(32), nullable=False, default="queued")
    ticket_id = Column(String(36), nullable=True, index=True)
    created_at = Column(DateTime, nullable=False, default=_utc_now)


class CitizenNotification(Base):
    """In-app notifications only — no email/SMS/WhatsApp (R3 4.5)."""

    __tablename__ = "citizen_notifications"
    __table_args__ = (
        UniqueConstraint(
            "citizen_id",
            "source_event_id",
            "type",
            name="uq_citizen_notif_event_type",
        ),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    citizen_id = Column(String(36), ForeignKey("citizens.id"), nullable=False, index=True)
    ticket_id = Column(String(36), nullable=True)
    incident_id = Column(String(36), nullable=True)
    source_event_id = Column(String(64), nullable=False)
    type = Column(String(64), nullable=False)
    params = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime, nullable=False, default=_utc_now)
    read_at = Column(DateTime, nullable=True)


class AuditEvent(Base):
    """Append-only audit trail for security-sensitive actions (R3 5.2)."""

    __tablename__ = "audit_events"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    actor = Column(String(255), nullable=False)
    action = Column(String(64), nullable=False, index=True)
    target_type = Column(String(64), nullable=False)
    target_id = Column(String(255), nullable=True)
    diff = Column(JSON, nullable=False, default=dict)
    ip = Column(String(64), nullable=True)
    user_agent = Column(String(255), nullable=True)
    created_at = Column(DateTime, nullable=False, default=_utc_now, index=True)


class User(Base):
    """Database-backed user account with Argon2 password hash (S4)."""

    __tablename__ = "users"

    email = Column(String(255), primary_key=True)
    full_name = Column(String(128), nullable=True)
    role = Column(String(64), nullable=False)
    department = Column(String(64), nullable=True)
    password_hash = Column(String(512), nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)
    pending_approval = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False, default=_utc_now)


Index("ix_tickets_reported_at", Ticket.reported_at)
Index("ix_tickets_needs_human_decision", Ticket.needs_human, Ticket.human_decision)
