"""Sensor anomaly detection and 24h SQL metrics aggregation for daily briefings."""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from services.common.models import Incident, SensorEvent, Ticket


def _to_naive_utc(dt: datetime) -> datetime:
    if dt.tzinfo is not None:
        return dt.astimezone(UTC).replace(tzinfo=None)
    return dt


def detect_sensor_anomaly(sensor_type: str, value: float) -> tuple[bool, str | None]:
    """Flag traffic (<10 km/h) or water pressure (<15 psi) anomalies."""
    if sensor_type == "traffic" and value < 10.0:
        return True, f"Severe congestion ({value} km/h < 10 km/h)"
    if sensor_type == "water" and value < 15.0:
        return True, f"Sudden pressure drop ({value} psi < 15 psi)"
    return False, None


def gather_24h_sql_metrics(
    session: Session, now: datetime | None = None
) -> dict[str, Any]:
    """Query last 24h incidents, tickets, SLA breaches, and sensor anomalies from SQL."""
    ref = _to_naive_utc(now or datetime.now(UTC))
    cutoff = ref - timedelta(hours=24)

    tickets = session.query(Ticket).filter(Ticket.reported_at >= cutoff).all()
    incidents = session.query(Incident).filter(Incident.created_at >= cutoff).all()
    sensors = session.query(SensorEvent).filter(SensorEvent.recorded_at >= cutoff).all()

    p1_tickets = sum(1 for t in tickets if t.priority == "P1")
    p1_incidents = sum(1 for inc in incidents if inc.priority == "P1")
    sla_breaches = sum(
        1
        for inc in incidents
        if inc.sla_due_at is not None and inc.sla_due_at < ref and inc.status != "resolved"
    )

    anomalies = [
        s
        for s in sensors
        if s.is_anomaly or detect_sensor_anomaly(s.sensor_type, s.value)[0]
    ]

    by_category: dict[str, int] = {}
    by_ward: dict[str, int] = {}
    by_language: dict[str, int] = {}
    for t in tickets:
        cat = t.category or "unclassified"
        by_category[cat] = by_category.get(cat, 0) + 1
        if t.ward_id:
            by_ward[t.ward_id] = by_ward.get(t.ward_id, 0) + 1
        by_language[t.detected_language] = by_language.get(t.detected_language, 0) + 1

    top_wards = sorted(by_ward.items(), key=lambda x: x[1], reverse=True)[:3]

    return {
        "window_hours": 24,
        "total_tickets": len(tickets),
        "total_incidents": len(incidents),
        "p1_tickets": p1_tickets,
        "p1_incidents": p1_incidents,
        "sla_breaches": sla_breaches,
        "sensor_readings": len(sensors),
        "sensor_anomalies": len(anomalies),
        "by_category": by_category,
        "by_ward": by_ward,
        "by_language": by_language,
        "top_wards": top_wards,
        "anomaly_samples": [
            {
                "sensor_id": s.sensor_id,
                "ward_id": s.ward_id,
                "value": s.value,
                "unit": s.unit,
                "reason": s.anomaly_reason or detect_sensor_anomaly(s.sensor_type, s.value)[1],
            }
            for s in anomalies[:5]
        ],
    }
