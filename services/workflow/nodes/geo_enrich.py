"""Workflow node 2: geospatial enrichment (sensitive places, sensors, recent events)."""

import math
from typing import Any

from sqlalchemy.orm import Session

from services.common.models import Incident, SensitivePlace, SensorEvent


def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in meters between two WGS84 points."""
    r = 6_371_000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    )
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def geo_enrich_node(
    state: dict[str, Any],
    session: Session | None = None,
    sensitive_places: list[dict[str, Any]] | None = None,
    sensor_events: list[dict[str, Any]] | None = None,
    recent_incidents: list[dict[str, Any]] | None = None,
    sensitive_radius_m: float = 500.0,
    sensor_radius_m: float = 1500.0,
) -> dict[str, Any]:
    """Attach nearby sensitive places, sensor anomalies, and recent events."""
    lat = state["latitude"]
    lon = state["longitude"]
    audit = list(state.get("audit_log", []))

    if session is not None:
        places = [
            {
                "place_id": p.place_id,
                "name": p.name,
                "place_type": p.place_type,
                "latitude": p.latitude,
                "longitude": p.longitude,
            }
            for p in session.query(SensitivePlace).all()
        ]
        sensors = [
            {
                "sensor_id": s.sensor_id,
                "sensor_type": s.sensor_type,
                "latitude": s.latitude,
                "longitude": s.longitude,
                "value": s.value,
                "unit": s.unit,
                "is_anomaly": s.is_anomaly,
                "anomaly_reason": s.anomaly_reason,
            }
            for s in session.query(SensorEvent).all()
        ]
        incidents = [
            {
                "incident_id": inc.incident_id,
                "title": inc.title,
                "category": inc.category,
                "latitude": inc.latitude,
                "longitude": inc.longitude,
            }
            for inc in session.query(Incident).all()
        ]
    else:
        places = sensitive_places or []
        sensors = sensor_events or []
        incidents = recent_incidents or []

    nearby_places = []
    for p in places:
        dist = haversine_meters(lat, lon, p["latitude"], p["longitude"])
        if dist <= sensitive_radius_m:
            nearby_places.append({**p, "distance_m": round(dist, 1)})

    nearby_sensors = []
    for s in sensors:
        dist = haversine_meters(lat, lon, s["latitude"], s["longitude"])
        if dist <= sensor_radius_m:
            nearby_sensors.append({**s, "distance_m": round(dist, 1)})

    nearby_events = []
    for inc in incidents:
        dist = haversine_meters(lat, lon, inc["latitude"], inc["longitude"])
        if dist <= sensor_radius_m:
            nearby_events.append({**inc, "distance_m": round(dist, 1)})

    audit.append(
        {
            "node": "geo_enrich",
            "nearby_sensitive_count": len(nearby_places),
            "nearby_sensor_anomalies": sum(1 for s in nearby_sensors if s.get("is_anomaly")),
        }
    )

    return {
        **state,
        "nearby_sensitive_places": nearby_places,
        "nearby_sensors": nearby_sensors,
        "nearby_recent_events": nearby_events,
        "audit_log": audit,
    }
