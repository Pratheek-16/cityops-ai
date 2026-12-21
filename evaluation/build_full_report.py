"""Aggregate all phase evaluations into FULL_EVALUATION_REPORT.md."""

import json
from pathlib import Path
from typing import Any

from evaluation.eval_system import evaluate_system_and_fairness


def build_full_report(results_dir: Path = Path("evaluation/results")) -> Path:
    sys_res = evaluate_system_and_fairness(results_dir)

    def _load(name: str) -> dict[str, Any]:
        p = results_dir / name
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}

    p2 = _load("phase2_classification.json")
    p3 = _load("phase3_dedupe.json")
    p4 = _load("phase4_rag.json")
    p5 = _load("phase5_priority.json")
    p6 = _load("phase6_briefing.json")

    clf = p2.get("multilingual_classifier", {})
    clf_pl = clf.get("per_language", {})
    rag_hyb = p4.get("settings_comparison", {}).get("hybrid_reranked", {})

    lines = [
        "# CityOps AI — Full Evaluation Report",
        "",
        "## 1. Executive Summary",
        f"- **Classification (`MultilingualClassifier`, {p2.get('eval_count', 0)} tickets)**: "
        f"{clf.get('overall', {}).get('accuracy', 0):.2%} accuracy, "
        f"{clf.get('overall', {}).get('macro_f1', 0):.2%} macro-F1 "
        f"(Max language gap: {clf.get('max_accuracy_gap_pp', 0):.2f} pp)",
        f"- **Cross-Language Deduplication**: Precision {p3.get('overall', {}).get('precision', 0):.2%}, "
        f"Recall {p3.get('overall', {}).get('recall', 0):.2%} (Max gap: {p3.get('max_f1_gap_pp', 0):.2f} pp)",
        f"- **RAG & Routing (`hybrid_reranked`)**: Routing Accuracy {rag_hyb.get('overall', {}).get('routing_accuracy', 0):.2%}, "
        f"Valid Citation {rag_hyb.get('overall', {}).get('valid_citation_rate', 0):.2%}, "
        f"Cross-lingual (`te/hi/mixed -> en`) Top-1: {p4.get('cross_lingual_to_english_top1_acc', 0):.2%}",
        f"- **Priority (Rules vs. ML)**: Rules P1 Recall {p5.get('rules', {}).get('p1_recall', 0):.2%} vs. "
        f"`PriorityGBM` P1 Recall {p5.get('ml_gbm', {}).get('p1_recall', 0):.2%}",
        f"- **Daily Briefing**: Factual Accuracy {p6.get('factual_accuracy', 0):.2%}, "
        f"Coverage {p6.get('coverage', 0):.2%}, Hallucination Caught: {p6.get('hallucination_caught')}",
        f"- **Translation Spot-Check ({sys_res['translation_spot_check_count']} samples)**: "
        f"{sys_res['translation_adequacy_rate']:.2%} adequacy",
        f"- **System (10x Replay, {sys_res['replay_tickets']} tickets)**: "
        f"p95 latency `{sys_res['p95_latency_ms']} ms`, "
        f"`{sys_res['tickets_per_minute']} tickets/min`, "
        f"est. `${sys_res['estimated_cost_per_ticket_usd']}/ticket`",
        f"- **Fairness (P1 rate gap across languages)**: `{sys_res['fairness_language_gap_pp']} pp` "
        f"(Flagged >5pp: {'YES' if sys_res['fairness_gap_over_5pp'] else 'NO'})",
        "",
        "## 2. Per-Language Classification Breakdown",
        "| Language | Accuracy | Macro-F1 |",
        "|---|---:|---:|",
    ]
    for lang in ("en", "te", "hi", "mixed"):
        m = clf_pl.get(lang, {})
        lines.append(f"| `{lang}` | {m.get('accuracy', 0):.2%} | {m.get('macro_f1', 0):.2%} |")

    lines.extend(
        [
            "",
            "## 3. Per-Language Accuracy Chart",
            "```mermaid",
            "xychart-beta",
            '    title "Classification Accuracy by Language (%)"',
            '    x-axis ["en", "te", "hi", "mixed"]',
            "    y-axis 0 --> 100",
            f"    bar [{clf_pl.get('en', {}).get('accuracy', 0)*100:.1f}, "
            f"{clf_pl.get('te', {}).get('accuracy', 0)*100:.1f}, "
            f"{clf_pl.get('hi', {}).get('accuracy', 0)*100:.1f}, "
            f"{clf_pl.get('mixed', {}).get('accuracy', 0)*100:.1f}]",
            "```",
        ]
    )

    out_path = results_dir / "FULL_EVALUATION_REPORT.md"
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path


if __name__ == "__main__":
    p = build_full_report()
    print(f"Generated {p}")
