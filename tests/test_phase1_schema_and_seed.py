"""Unit tests for Phase 1: config, schemas, ORM models, data generators, and seeding."""

from datetime import datetime
from pathlib import Path

import yaml

from data.generators.generate_complaints import generate_complaints
from data.generators.generate_geo import generate_sensitive_places, generate_wards
from data.generators.generate_policies import generate_policies
from data.generators.generate_sensors import generate_sensor_readings
from data.generators.seed_all import seed_database
from services.common.config import Settings, get_settings
from services.common.database import get_engine, get_session_factory
from services.common.models import (
    Base,
    Incident,
    PolicyDocument,
    SensitivePlace,
    SensorEvent,
    Ticket,
    Ward,
)
from services.common.schemas import ComplaintCreate, LanguageCode, SensorReading
from services.common.tracing import traced
from services.normalizer.translator import Translator
from tests.fakes import InMemoryTranslationCache, build_test_retriever, fixture_translate


def test_settings_language_list() -> None:
    s = Settings(supported_languages="en, te, hi, mixed")
    assert s.language_list == ["en", "te", "hi", "mixed"]


def test_tracing_is_disabled_without_credentials(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "langfuse_public_key", "")
    monkeypatch.setattr(settings, "langfuse_secret_key", "")

    def operation(value: int) -> int:
        return value + 1

    decorated = traced("test.operation")(operation)
    assert decorated is operation
    assert decorated(1) == 2


def test_complaint_create_schema() -> None:
    c = ComplaintCreate(
        text="road meeda neellu aagipoyayi",
        latitude=17.704,
        longitude=83.200,
        language_hint=LanguageCode.MIXED,
        is_synthetic=True,
    )
    assert c.source == "web"
    assert c.language_hint == LanguageCode.MIXED


def test_sensor_reading_schema() -> None:
    r = SensorReading(
        sensor_id="WAT-W01-1",
        sensor_type="water",
        ward_id="W01",
        latitude=17.372,
        longitude=78.463,
        metric_name="pressure_psi",
        value=9.5,
        unit="psi",
        is_anomaly=True,
        anomaly_reason="Sudden drop",
    )
    assert r.is_anomaly is True


def test_docker_compose_valid_yaml() -> None:
    compose = yaml.safe_load(Path("infra/docker-compose.yml").read_text(encoding="utf-8"))
    services = compose["services"]
    for required in ("redpanda", "postgres", "qdrant", "redis", "langfuse"):
        assert required in services


def test_generators_output(tmp_path: Path) -> None:
    wards = generate_wards(tmp_path / "geo")
    assert len(wards["features"]) == 12

    places = generate_sensitive_places(tmp_path / "geo")
    assert len(places) == 15

    pols = generate_policies(tmp_path / "policies")
    langs = {p["language"] for p in pols["policies"]}
    assert {"en", "te", "hi"}.issubset(langs)

    complaints = generate_complaints(count=60, output_path=tmp_path / "complaints.json")
    assert len(complaints) == 60
    assert {"en", "te", "hi", "mixed"} == {c["language"] for c in complaints}
    assert any(c["is_injection"] for c in complaints)
    assert all(c["is_synthetic"] for c in complaints)

    sensors = generate_sensor_readings(count=30, output_path=tmp_path / "sensors.json")
    assert len(sensors) == 30
    assert {"traffic", "water"} == {s["sensor_type"] for s in sensors}


def test_seed_database_idempotent(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'test.db'}"
    engine = get_engine(db_url)
    Base.metadata.create_all(engine)
    session_factory = get_session_factory(db_url)
    test_translator = Translator(
        cache=InMemoryTranslationCache(),
        llm_translate_fn=fixture_translate,
    )

    with session_factory() as session:
        counts1 = seed_database(
            session,
            data_dir=tmp_path / "data",
            translator=test_translator,
            retriever=build_test_retriever(),
        )
        session.commit()
        assert counts1["wards"] == 12
        assert counts1["sensitive_places"] == 15
        assert counts1["policies"] == 7
        assert counts1["tickets"] == 120
        assert counts1["sensors"] == 60

    with session_factory() as session:
        incident = session.query(Incident).first()
        assert incident is not None
        incident.created_at = datetime(2000, 1, 1)
        session.commit()

    with session_factory() as session:
        counts2 = seed_database(
            session,
            data_dir=tmp_path / "data",
            translator=test_translator,
            retriever=build_test_retriever(),
        )
        session.commit()
        assert counts2["wards"] == 0
        assert counts2["tickets"] == 0
        assert session.query(Ward).count() == 12
        assert session.query(SensitivePlace).count() == 15
        assert session.query(PolicyDocument).count() == 7
        assert session.query(Ticket).count() == 120
        assert session.query(SensorEvent).count() == 60
        assert (
            session.query(Incident).filter(Incident.created_at > datetime(2000, 1, 1)).count() == 52
        )
