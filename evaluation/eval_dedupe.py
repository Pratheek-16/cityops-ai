"""Evaluate cross-language deduplication precision and recall against ground-truth clusters."""

import json
from pathlib import Path
from typing import Any

from data.generators.generate_complaints import TEMPLATES
from services.common.embeddings import MultilingualEmbedder
from services.common.vector_store import VectorStore
from services.workflow.nodes.dedupe import dedupe_node


def _pairwise_prf(
    records: list[dict[str, Any]], pred_clusters: list[str]
) -> dict[str, float]:
    n = len(records)
    tp = fp = fn = 0
    for i in range(n):
        for j in range(i + 1, n):
            same_true = records[i]["cluster_id"] == records[j]["cluster_id"]
            same_pred = pred_clusters[i] == pred_clusters[j]
            if same_true and same_pred:
                tp += 1
            elif not same_true and same_pred:
                fp += 1
            elif same_true and not same_pred:
                fn += 1

    precision = tp / (tp + fp) if (tp + fp) else 1.0
    recall = tp / (tp + fn) if (tp + fn) else 1.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "tp": tp,
        "fp": fp,
        "fn": fn,
    }


def evaluate_dedupe(output_dir: Path = Path("evaluation/results")) -> dict[str, Any]:
    """Run deduplication across planted cross-language duplicate clusters."""
    records: list[dict[str, Any]] = []
    for idx, t in enumerate(TEMPLATES):
        for lang, text in t["variants"].items():
            records.append(
                {
                    "ticket_id": f"EVAL-{idx}-{lang}",
                    "original_text": text,
                    "masked_text": text,
                    "english_translation": t["variants"]["en"],
                    "detected_language": lang,
                    "category": t["category"],
                    "latitude": t["lat"],
                    "longitude": t["lon"],
                    "ward_id": t["ward_id"],
                    "cluster_id": t["cluster_key"],
                    "reported_at": "2026-12-14T10:00:00",
                    "audit_log": [],
                }
            )

    vs = VectorStore()
    embedder = MultilingualEmbedder()
    registry: dict[str, dict[str, Any]] = {}
    pred_clusters: list[str] = []

    for rec in records:
        out = dedupe_node(
            rec,
            vector_store=vs,
            embedder=embedder,
            incidents_registry=registry,
        )
        pred_clusters.append(out["incident_id"])

    overall = _pairwise_prf(records, pred_clusters)
    per_lang: dict[str, dict[str, float]] = {}
    for lang in ("en", "te", "hi", "mixed"):
        # Measure recall of cross-language merges involving this language
        tp = fp = fn = 0
        for i in range(len(records)):
            for j in range(i + 1, len(records)):
                if lang not in (records[i]["detected_language"], records[j]["detected_language"]):
                    continue
                same_true = records[i]["cluster_id"] == records[j]["cluster_id"]
                same_pred = pred_clusters[i] == pred_clusters[j]
                if same_true and same_pred:
                    tp += 1
                elif not same_true and same_pred:
                    fp += 1
                elif same_true and not same_pred:
                    fn += 1
        prec = tp / (tp + fp) if (tp + fp) else 1.0
        rec_s = tp / (tp + fn) if (tp + fn) else 1.0
        f1 = (2 * prec * rec_s / (prec + rec_s)) if (prec + rec_s) else 0.0
        per_lang[lang] = {
            "precision": round(prec, 4),
            "recall": round(rec_s, 4),
            "f1": round(f1, 4),
        }

    f1s = [m["f1"] for m in per_lang.values()]
    max_gap_pp = round((max(f1s) - min(f1s)) * 100, 2)

    report = {
        "total_tickets": len(records),
        "true_clusters": len(TEMPLATES),
        "predicted_incidents": len(set(pred_clusters)),
        "overall": overall,
        "per_language_cross_lingual": per_lang,
        "max_f1_gap_pp": max_gap_pp,
        "gap_over_5pp_flagged": max_gap_pp > 5.0,
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "phase3_dedupe.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )

    md = [
        "# Phase 3 Deduplication Evaluation",
        f"- **Tickets**: {len(records)} across {len(TEMPLATES)} cross-language clusters (`en`, `te`, `hi`, `mixed`)",
        f"- **Predicted Incidents**: {len(set(pred_clusters))}",
        f"- **Overall Precision / Recall / F1**: {overall['precision']:.2%} / {overall['recall']:.2%} / {overall['f1']:.2%}",
        f"- **Max Cross-Language F1 Gap**: {max_gap_pp:.2f} pp (Flagged >5pp: {'YES' if max_gap_pp > 5.0 else 'NO'})",
        "",
        "| Language | Pairwise Precision | Pairwise Recall | F1 |",
        "|---|---:|---:|---:|",
    ]
    for lang, m in per_lang.items():
        md.append(f"| {lang} | {m['precision']:.2%} | {m['recall']:.2%} | {m['f1']:.2%} |")

    (output_dir / "phase3_dedupe.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    print(json.dumps(evaluate_dedupe(), indent=2))
