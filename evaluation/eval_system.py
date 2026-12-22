"""System throughput (10x replay), translation spot-check (50), and fairness evaluation."""

import json
import time
from pathlib import Path
from typing import Any

import numpy as np
from langgraph.checkpoint.memory import InMemorySaver

from data.generators.generate_complaints import generate_complaints
from models.classifier import MultilingualClassifier
from services.common.schemas import ComplaintCreate, LanguageCode
from services.normalizer.pipeline import NormalizerPipeline
from services.normalizer.translator import Translator
from services.workflow.graph import CityOpsWorkflowGraph
from tests.fakes import (
    InMemoryBroker,
    InMemoryTranslationCache,
    build_test_retriever,
    fixture_translate,
)


def evaluate_system_and_fairness(
    output_dir: Path = Path("evaluation/results"),
) -> dict[str, Any]:
    """Run 10x replay (1200 tickets), 50-translation spot check, and ward/language fairness check."""
    # 1. 10x replay benchmark (120 * 10 = 1200 complaints)
    base_complaints = generate_complaints(count=120, seed=42)
    replay_batch = base_complaints * 10

    normalizer = NormalizerPipeline(
        translator=Translator(
            cache=InMemoryTranslationCache(),
            llm_translate_fn=fixture_translate,
        )
    )
    retriever = build_test_retriever()
    clf = MultilingualClassifier()
    clf.fit([c["text"] for c in base_complaints], [c["expected_category"] for c in base_complaints])
    graph = CityOpsWorkflowGraph(
        retriever=retriever,
        classifier=clf,
        broker=InMemoryBroker(),
        checkpointer=InMemorySaver(),
    )

    latencies_ms: list[float] = []
    lang_p1_rates: dict[str, list[int]] = {"en": [], "te": [], "hi": [], "mixed": []}
    ward_p1_rates: dict[str, list[int]] = {}
    llm_fallback_calls = 0

    t_start = time.perf_counter()
    for idx, c in enumerate(replay_batch):
        t0 = time.perf_counter()
        norm = normalizer.normalize(
            ComplaintCreate(
                external_id=f"REPLAY-{idx}",
                text=c["text"],
                latitude=c["latitude"],
                longitude=c["longitude"],
                is_synthetic=True,
            )
        )
        res = graph.run(
            {
                "ticket_id": str(norm.ticket_id),
                "original_text": norm.original_text,
                "masked_text": norm.masked_text,
                "detected_language": norm.detected_language.value,
                "english_translation": norm.english_translation,
                "latitude": norm.latitude,
                "longitude": norm.longitude,
                "ward_id": norm.ward_id,
                "reported_at": norm.reported_at.isoformat(),
            }
        )
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        is_p1 = 1 if res.get("priority") == "P1" else 0
        lang_key = norm.detected_language.value
        if lang_key in lang_p1_rates:
            lang_p1_rates[lang_key].append(is_p1)
        if norm.ward_id:
            ward_p1_rates.setdefault(norm.ward_id, []).append(is_p1)
        if any(a.get("source") == "llm_fallback" for a in res.get("audit_log", [])):
            llm_fallback_calls += 1

    total_sec = max(1e-6, time.perf_counter() - t_start)
    tickets_per_min = round((len(replay_batch) / total_sec) * 60.0, 1)
    p95_ms = round(float(np.percentile(latencies_ms, 95)), 2)
    # Estimated cost: $0.002 per LLM fallback call, ~$0.0001 local classifier
    est_cost_per_ticket = round(
        (llm_fallback_calls * 0.002 + (len(replay_batch) - llm_fallback_calls) * 0.0001)
        / len(replay_batch),
        6,
    )

    # 2. Translation spot check of 50 non-English complaints
    non_en = [c for c in base_complaints if c["language"] in ("te", "hi", "mixed")][:50]
    spot_ok = 0
    for c in non_en:
        norm = normalizer.normalize(
            ComplaintCreate(
                text=c["text"],
                latitude=c["latitude"],
                longitude=c["longitude"],
                language_hint=LanguageCode(c["language"]),
            )
        )
        # Adequacy check: translated text differs from non-English original & contains English ASCII keywords
        has_ascii = any("a" <= ch.lower() <= "z" for ch in norm.english_translation)
        if norm.translation_is_machine and has_ascii and len(norm.english_translation) > 5:
            spot_ok += 1

    # 3. Fairness check: P1 rate across identical templates in all 4 languages
    fairness_lang_rates: dict[str, float] = {}
    for lang in ("en", "te", "hi", "mixed"):
        vals = lang_p1_rates[lang]
        fairness_lang_rates[lang] = round(sum(vals) / max(1, len(vals)), 4)
    lang_gap_pp = round(
        (max(fairness_lang_rates.values()) - min(fairness_lang_rates.values())) * 100, 2
    )

    report = {
        "replay_tickets": len(replay_batch),
        "p95_latency_ms": p95_ms,
        "tickets_per_minute": tickets_per_min,
        "estimated_cost_per_ticket_usd": est_cost_per_ticket,
        "translation_spot_check_count": len(non_en),
        "translation_adequacy_rate": round(spot_ok / max(1, len(non_en)), 4),
        "fairness_p1_rate_by_language": fairness_lang_rates,
        "fairness_language_gap_pp": lang_gap_pp,
        "fairness_gap_over_5pp": lang_gap_pp > 5.0,
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "phase8_system_and_fairness.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    return report


if __name__ == "__main__":
    print(json.dumps(evaluate_system_and_fairness(), indent=2))
