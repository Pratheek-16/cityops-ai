"""Generate all sample datasets and seed them into the database idempotently."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from data.generators.generate_complaints import generate_complaints
from data.generators.generate_geo import generate_sensitive_places, generate_wards
from data.generators.generate_policies import generate_policies
from data.generators.generate_sensors import generate_sensor_readings
from services.common.database import session_scope
from services.common.models import (
    Incident,
    PolicyDocument,
    SensitivePlace,
    SensorEvent,
    Ticket,
    Ward,
)
from services.common.schemas import LanguageCode
from services.normalizer.translator import Translator
from services.workflow.nodes.retrieve_policy import HybridPolicyRetriever


def _polygon_to_wkt(coords: list[list[list[float]]]) -> str:
    ring = ", ".join(f"{lon} {lat}" for lon, lat in coords[0])
    return f"POLYGON(({ring}))"


def seed_database(
    session: Session,
    data_dir: Path = Path("data"),
    *,
    translator: Translator | None = None,
    retriever: HybridPolicyRetriever | None = None,
    include_complaints: bool = True,
) -> dict[str, int]:
    """Generate sample artifacts on disk and insert records idempotently."""
    geo_dir = data_dir / "geo"
    pol_dir = data_dir / "policies"

    wards_geojson = generate_wards(geo_dir)
    places = generate_sensitive_places(geo_dir)
    pol_data = generate_policies(pol_dir)
    complaints = (
        generate_complaints(count=120, output_path=data_dir / "sample_complaints.json")
        if include_complaints
        else []
    )
    sensors = generate_sensor_readings(count=60, output_path=data_dir / "sample_sensors.json")

    counts = {
        "wards": 0,
        "sensitive_places": 0,
        "policies": 0,
        "incidents": 0,
        "tickets": 0,
        "sensors": 0,
    }

    for feat in wards_geojson["features"]:
        props = feat["properties"]
        existing_ward = session.get(Ward, props["ward_id"])
        if existing_ward is None:
            session.add(
                Ward(
                    ward_id=props["ward_id"],
                    name=props["name"],
                    population=props.get("population"),
                    geom=_polygon_to_wkt(feat["geometry"]["coordinates"]),
                )
            )
            counts["wards"] += 1
        else:
            existing_ward.name = props["name"]
            existing_ward.population = props.get("population")
            existing_ward.geom = _polygon_to_wkt(feat["geometry"]["coordinates"])

    session.flush()

    for p in places:
        existing_place = session.get(SensitivePlace, p["place_id"])
        if existing_place is None:
            session.add(
                SensitivePlace(
                    place_id=p["place_id"],
                    name=p["name"],
                    place_type=p["place_type"],
                    ward_id=p["ward_id"],
                    latitude=p["latitude"],
                    longitude=p["longitude"],
                    geom=f"POINT({p['longitude']} {p['latitude']})",
                )
            )
            counts["sensitive_places"] += 1
        else:
            existing_place.name = p["name"]
            existing_place.place_type = p["place_type"]
            existing_place.ward_id = p["ward_id"]
            existing_place.latitude = p["latitude"]
            existing_place.longitude = p["longitude"]
            existing_place.geom = f"POINT({p['longitude']} {p['latitude']})"

    for pol in pol_data["policies"]:
        existing_policy = session.get(PolicyDocument, pol["policy_id"])
        if existing_policy is None:
            session.add(
                PolicyDocument(
                    policy_id=pol["policy_id"],
                    title=pol["title"],
                    department=pol["department"],
                    section=pol["section"],
                    effective_date=pol["effective_date"],
                    version=pol["version"],
                    language=pol["language"],
                    content=pol["content"],
                )
            )
            counts["policies"] += 1
        else:
            existing_policy.title = pol["title"]
            existing_policy.department = pol["department"]
            existing_policy.section = pol["section"]
            existing_policy.effective_date = pol["effective_date"]
            existing_policy.version = pol["version"]
            existing_policy.language = pol["language"]
            existing_policy.content = pol["content"]

    translator = translator or Translator()
    retriever = retriever or HybridPolicyRetriever()
    retriever.index_policies(pol_data["policies"])
    now = datetime.now(UTC).replace(tzinfo=None)

    # Build/reuse deterministic incidents per cluster_id so seeded data populates map & queues
    cluster_to_incident: dict[str, Incident] = {}
    for c in complaints:
        cluster_key = c.get("cluster_id") or c["external_id"]
        inc_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"cityops.incident.{cluster_key}"))
        existing_inc = session.get(Incident, inc_id)
        if existing_inc is not None:
            lang_enum = (
                LanguageCode(c["language"])
                if c["language"] in ("en", "te", "hi", "mixed")
                else LanguageCode.EN
            )
            en_text, _ = translator.translate(c["text"], lang_enum)
            existing_inc.title = en_text[:180]
            existing_inc.category = c["expected_category"]
            existing_inc.priority = c["expected_priority"]
            existing_inc.ward_id = c["ward_id"]
            existing_inc.latitude = c["latitude"]
            existing_inc.longitude = c["longitude"]
            existing_inc.geom = f"POINT({c['longitude']} {c['latitude']})"
            existing_inc.created_at = datetime.fromisoformat(c["reported_at"])
            existing_inc.updated_at = now
            cluster_to_incident[cluster_key] = existing_inc
            continue

        lang_enum = (
            LanguageCode(c["language"])
            if c["language"] in ("en", "te", "hi", "mixed")
            else LanguageCode.EN
        )
        en_text, _ = translator.translate(c["text"], lang_enum)
        if cluster_key in cluster_to_incident:
            cluster_to_incident[cluster_key].report_count += 1
            continue

        hits = retriever.retrieve(
            query_original=c["text"],
            query_english=en_text,
            department_filter=c["expected_category"],
            top_k=1,
        )
        cited = hits[0] if hits else None
        dept = cited["department"] if cited else c["expected_category"]
        prio = c["expected_priority"]
        needs_review = prio == "P1"
        status = "in_review" if needs_review else "dispatched"
        reasons = [
            f"Category base severity ({c['expected_category']})",
            f"Policy rule: {cited['policy_id']} ({cited['section']})"
            if cited
            else "Default routing rule",
        ]
        if prio == "P1":
            reasons.append("High-severity emergency flagged for operator review")
        sla_hours = {"P1": 2, "P2": 4, "P3": 24, "P4": 48}.get(prio, 24)
        created_at = datetime.fromisoformat(c["reported_at"])

        inc = Incident(
            incident_id=inc_id,
            title=en_text[:180],
            category=c["expected_category"],
            department=dept,
            priority=prio,
            status=status,
            report_count=1,
            ward_id=c["ward_id"],
            latitude=c["latitude"],
            longitude=c["longitude"],
            geom=f"POINT({c['longitude']} {c['latitude']})",
            priority_reasons=reasons,
            cited_policy=cited,
            sla_due_at=created_at + timedelta(hours=sla_hours),
            created_at=created_at,
            updated_at=now,
        )
        session.add(inc)
        cluster_to_incident[cluster_key] = inc
        counts["incidents"] += 1

    session.flush()

    for c in complaints:
        cluster_key = c.get("cluster_id") or c["external_id"]
        inc = cluster_to_incident.get(cluster_key)
        lang_enum = (
            LanguageCode(c["language"])
            if c["language"] in ("en", "te", "hi", "mixed")
            else LanguageCode.EN
        )
        en_text, is_machine = translator.translate(c["text"], lang_enum)
        exists = session.query(Ticket).filter(Ticket.external_id == c["external_id"]).first()
        if not exists:
            session.add(
                Ticket(
                    external_id=c["external_id"],
                    incident_id=inc.incident_id if inc else None,
                    source=c["source"],
                    original_text=c["text"],
                    masked_text=c["text"],
                    detected_language=c["language"],
                    english_translation=en_text,
                    translation_is_machine=is_machine,
                    category=c["expected_category"],
                    category_confidence=0.92,
                    department=inc.department if inc else c["expected_category"],
                    priority=c["expected_priority"],
                    status=inc.status if inc else "open",
                    ward_id=c["ward_id"],
                    latitude=c["latitude"],
                    longitude=c["longitude"],
                    geom=f"POINT({c['longitude']} {c['latitude']})",
                    is_synthetic=c["is_synthetic"],
                    needs_human=(inc.status == "in_review") if inc else False,
                    audit_log=[
                        {
                            "node": "seed",
                            "action": "initialized",
                            "incident_id": inc.incident_id if inc else None,
                        }
                    ],
                    reported_at=datetime.fromisoformat(c["reported_at"]),
                )
            )
            counts["tickets"] += 1
        elif exists.incident_id is None and inc is not None:
            # Backfill existing tickets seeded before incident clustering was added
            exists.incident_id = inc.incident_id
            exists.department = inc.department
            exists.status = inc.status
            exists.needs_human = inc.status == "in_review"
            if not exists.english_translation:
                exists.english_translation = en_text
                exists.translation_is_machine = is_machine
            exists.reported_at = datetime.fromisoformat(c["reported_at"])
        else:
            exists.original_text = c["text"]
            exists.masked_text = c["text"]
            exists.detected_language = c["language"]
            exists.english_translation = en_text
            exists.translation_is_machine = is_machine
            exists.category = c["expected_category"]
            exists.priority = c["expected_priority"]
            exists.department = inc.department if inc else c["expected_category"]
            exists.status = inc.status if inc else "open"
            exists.ward_id = c["ward_id"]
            exists.latitude = c["latitude"]
            exists.longitude = c["longitude"]
            exists.geom = f"POINT({c['longitude']} {c['latitude']})"
            exists.is_synthetic = c["is_synthetic"]
            exists.needs_human = (inc.status == "in_review") if inc else False
            exists.reported_at = datetime.fromisoformat(c["reported_at"])

    for s in sensors:
        rec_at = datetime.fromisoformat(s["recorded_at"])
        event_id = s.get("event_id")
        existing_sensor = session.get(SensorEvent, event_id) if event_id else None
        if existing_sensor is None:
            if event_id:
                session.add(
                    SensorEvent(
                        event_id=event_id,
                        sensor_id=s["sensor_id"],
                        sensor_type=s["sensor_type"],
                        ward_id=s["ward_id"],
                        latitude=s["latitude"],
                        longitude=s["longitude"],
                        metric_name=s["metric_name"],
                        value=s["value"],
                        unit=s["unit"],
                        is_anomaly=s["is_anomaly"],
                        anomaly_reason=s["anomaly_reason"],
                        recorded_at=rec_at,
                    )
                )
                counts["sensors"] += 1
        else:
            existing_sensor.sensor_id = s["sensor_id"]
            existing_sensor.sensor_type = s["sensor_type"]
            existing_sensor.ward_id = s["ward_id"]
            existing_sensor.latitude = s["latitude"]
            existing_sensor.longitude = s["longitude"]
            existing_sensor.metric_name = s["metric_name"]
            existing_sensor.value = s["value"]
            existing_sensor.unit = s["unit"]
            existing_sensor.is_anomaly = s["is_anomaly"]
            existing_sensor.anomaly_reason = s["anomaly_reason"]
            existing_sensor.recorded_at = rec_at

    return counts


def main(
    database_url: str | None = None, *, include_complaints: bool = True
) -> dict[str, int]:
    with session_scope(database_url) as session:
        return seed_database(session, include_complaints=include_complaints)


if __name__ == "__main__":
    from services.common.config import get_settings

    url = get_settings().database_url
    result = main(url)
    print(f"Seeded database ({url}): {json.dumps(result)}")
