"""Unit tests for Phase 6: sensor anomaly detection, SQL fact-checking, HTML/PDF briefing."""

from pathlib import Path

from data.generators.seed_all import seed_database
from services.briefing.aggregator import detect_sensor_anomaly, gather_24h_sql_metrics
from services.briefing.graph import fact_check_briefing, run_briefing_graph
from services.common.database import get_engine, get_session_factory
from services.common.models import Base
from services.normalizer.translator import Translator
from tests.fakes import InMemoryTranslationCache, build_test_retriever, fixture_translate


def test_sensor_anomaly_detector() -> None:
    is_anom, reason = detect_sensor_anomaly("traffic", 5.2)
    assert is_anom is True and "congestion" in (reason or "").lower()

    is_anom_w, _ = detect_sensor_anomaly("water", 11.0)
    assert is_anom_w is True

    is_ok, _ = detect_sensor_anomaly("water", 42.0)
    assert is_ok is False


def test_briefing_fact_check_and_regeneration(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'briefing.db'}"
    engine = get_engine(db_url)
    Base.metadata.create_all(engine)
    session_factory = get_session_factory(db_url)
    retriever = build_test_retriever()

    with session_factory() as session:
        seed_database(
            session,
            data_dir=tmp_path / "data",
            translator=Translator(
                cache=InMemoryTranslationCache(),
                llm_translate_fn=fixture_translate,
            ),
            retriever=build_test_retriever(),
        )
        session.commit()

        metrics = gather_24h_sql_metrics(session)
        assert metrics["total_tickets"] == 120

        # Inject a hallucinated number -> fact-checker must catch and regenerate
        res = run_briefing_graph(
            session,
            retriever=retriever,
            output_dir=tmp_path / "briefings",
            briefing_date="2026-12-14",
            draft_override="# Briefing\nTotal tickets: 88888",
        )
        assert res["regenerated"] is True
        assert res["fact_check_passed"] is True
        assert "88888" not in res["summary_markdown"]
        assert Path(res["html_path"]).exists()
        assert Path(res["pdf_path"]).exists()

        assert res["unverified_numbers"] == []
        passed_bad, unverified = fact_check_briefing(
            res["summary_markdown"] + " 99999", res["metrics_snapshot"]
        )
        assert passed_bad is False and "99999" in unverified
