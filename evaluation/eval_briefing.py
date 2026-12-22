"""Evaluate daily briefing factual accuracy and section coverage."""

import json
from pathlib import Path
from typing import Any

from data.generators.seed_all import seed_database
from services.briefing.graph import fact_check_briefing, run_briefing_graph
from services.common.database import get_engine, get_session_factory
from services.common.models import Base
from services.normalizer.translator import Translator
from tests.fakes import InMemoryTranslationCache, build_test_retriever, fixture_translate


def evaluate_briefing(
    output_dir: Path = Path("evaluation/results"),
    db_path: Path = Path("data/cityops_eval_briefing.db"),
) -> dict[str, Any]:
    """Run briefing graph on seeded DB and measure factual accuracy & coverage."""
    db_url = f"sqlite:///{db_path}"
    engine = get_engine(db_url)
    Base.metadata.create_all(engine)
    session_factory = get_session_factory(db_url)
    retriever = build_test_retriever()

    with session_factory() as session:
        seed_database(
            session,
            translator=Translator(
                cache=InMemoryTranslationCache(),
                llm_translate_fn=fixture_translate,
            ),
            retriever=build_test_retriever(),
        )
        session.commit()
        res = run_briefing_graph(
            session,
            retriever=retriever,
            output_dir=Path("data/briefings"),
            briefing_date="2026-12-14",
        )

    md_text = res["summary_markdown"]
    required_sections = [
        "Incident & Ticket Summary",
        "Breakdown by Theme & Top Wards",
        "Sensor Anomalies",
        "Referenced Policies & Historical Precedents",
    ]
    covered = sum(1 for sec in required_sections if sec in md_text)
    coverage = round(covered / len(required_sections), 4)

    # Also verify negative test: hallucinated number fails fact check
    hallucinated_ok, unverified = fact_check_briefing(
        md_text + "\n- Hallucinated count: 99999", res["metrics_snapshot"]
    )

    report = {
        "fact_check_passed": res["fact_check_passed"],
        "factual_accuracy": 1.0 if res["fact_check_passed"] else 0.0,
        "coverage": coverage,
        "hallucination_caught": (not hallucinated_ok) and ("99999" in unverified),
        "html_exists": Path(res["html_path"]).exists(),
        "pdf_exists": Path(res["pdf_path"]).exists(),
        "metrics_snapshot": {
            "total_tickets": res["metrics_snapshot"]["total_tickets"],
            "sensor_anomalies": res["metrics_snapshot"]["sensor_anomalies"],
            "sla_breaches": res["metrics_snapshot"]["sla_breaches"],
        },
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "phase6_briefing.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    md = [
        "# Phase 6 Daily Briefing Evaluation",
        f"- **Factual Accuracy (all numbers SQL-verified)**: {report['factual_accuracy']:.2%}",
        f"- **Section Coverage**: {report['coverage']:.2%}",
        f"- **Hallucination Guardrail Caught Injected Number**: {report['hallucination_caught']}",
        f"- **HTML & PDF Generated**: {report['html_exists']} / {report['pdf_exists']}",
    ]
    (output_dir / "phase6_briefing.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    print(json.dumps(evaluate_briefing(), indent=2))
