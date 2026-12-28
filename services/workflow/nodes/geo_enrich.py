"""Workflow node 2: geospatial enrichment (sensitive places, sensors, recent events)."""

import math
from datetime import UTC, datetime, timedelta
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


def _latest_recent_sensors(
    rows: list[Any],
    cutoff: datetime,
) -> list[dict[str, Any]]:
    """Keep only the latest reading per sensor within the recent time window (B14)."""
    latest: dict[str, Any] = {}
    for s in rows:
        ts = s.recorded_at if hasattr(s, "recorded_at") else s.get("recorded_at")
        if ts is not None:
            if isinstance(ts, str):
                ts = datetime.fromisoformat(ts)
            if ts.tzinfo is not None:
                ts = ts.astimezone(UTC).replace(tzinfo=None)
            if ts < cutoff:
                continue
        sid = s.sensor_id if hasattr(s, "sensor_id") else s["sensor_id"]
        prev = latest.get(sid)
        prev_ts = None
        if prev is not None:
            prev_ts = prev[0]
        if prev is None or (ts is not None and (prev_ts is None or ts > prev_ts)):
            latest[sid] = (ts, s)

    result: list[dict[str, Any]] = []
    for _, s in latest.values():
        if hasattr(s, "sensor_id"):
            result.append(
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
            )
        else:
            result.append(dict(s))
    return result


def geo_enrich_node(
    state: dict[str, Any],
    session: Session | None = None,
    sensitive_places: list[dict[str, Any]] | None = None,
    sensor_events: list[dict[str, Any]] | None = None,
    recent_incidents: list[dict[str, Any]] | None = None,
    sensitive_radius_m: float = 500.0,
    sensor_radius_m: float = 1500.0,
    sensor_window_minutes: int = 60,
) -> dict[str, Any]:
    """Attach nearby sensitive places, recent latest sensor readings, and recent events."""
    lat = state["latitude"]
    lon = state["longitude"]
    audit = list(state.get("audit_log", []))
    cutoff = datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=sensor_window_minutes)

    if session is not None:
        is_postgis = (
            session.bind is not None and session.bind.dialect.name == "postgresql"
        )
        if is_postgis:
            from sqlalchemy import func

            # R3 2.3: Use geometry bounding-box prefilter (&& ST_Expand) so the GiST
            # index on `geom` is usable before exact Geography ST_DWithin distance check.
            point = func.ST_SetSRID(func.ST_MakePoint(lon, lat), 4326)
            place_deg = sensitive_radius_m / 111_000.0
            inc_deg = sensor_radius_m / 111_000.0
            place_rows = (
                session.query(SensitivePlace)
                .filter(
                    SensitivePlace.geom.op("&&")(func.ST_Expand(point, place_deg)),
                    func.ST_DWithin(
                        func.Geography(SensitivePlace.geom),
                        func.Geography(point),
                        sensitive_radius_m,
                    ),
                )
                .all()
            )
            inc_rows = (
                session.query(Incident)
                .filter(
                    Incident.geom.op("&&")(func.ST_Expand(point, inc_deg)),
                    func.ST_DWithin(
                        func.Geography(Incident.geom),
                        func.Geography(point),
                        sensor_radius_m,
                    ),
                )
                .all()
            )
        else:
            place_rows = session.query(SensitivePlace).all()
            inc_rows = session.query(Incident).all()

        places = [
            {
                "place_id": p.place_id,
                "name": p.name,
                "place_type": p.place_type,
                "latitude": p.latitude,
                "longitude": p.longitude,
            }
            for p in place_rows
        ]
        sensor_rows = (
            session.query(SensorEvent)
            .filter(SensorEvent.recorded_at >= cutoff)
            .order_by(SensorEvent.recorded_at.desc())
            .all()
        )
        sensors = _latest_recent_sensors(sensor_rows, cutoff)
        incidents = [
            {
                "incident_id": inc.incident_id,
                "title": inc.title,
                "category": inc.category,
                "latitude": inc.latitude,
                "longitude": inc.longitude,
            }
            for inc in inc_rows
        ]
    else:
        places = sensitive_places or []
        sensors = _latest_recent_sensors(sensor_events or [], cutoff)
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
