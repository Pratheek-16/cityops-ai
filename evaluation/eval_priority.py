"""Evaluate rule-based priority vs. Gradient-Boosted ML model (headline: P1 recall)."""

import json
from pathlib import Path
import random
from typing import Any

import numpy as np

from models.priority_gbm import PriorityGBM
from services.workflow.nodes.prioritize import prioritize_node


def _build_priority_dataset(n: int = 300, seed: int = 42) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    cats = [
        "fire_emergency",
        "electrical_power",
        "water_sanitation",
        "roads_transport",
        "solid_waste",
    ]
    rows: list[dict[str, Any]] = []
    for i in range(n):
        cat = rng.choice(cats)
        reps = rng.choice([1, 1, 2, 3, 5])
        sens = rng.choice([0, 0, 1])
        anom = rng.choice([0, 0, 1])
        weather = rng.random() < 0.2
        sla_age = rng.choice([0.5, 1.5, 5.0])

        # Ground-truth label generated from domain risk
        state = {
            "category": cat,
            "original_text": "gas leak" if cat == "fire_emergency" else "issue",
            "nearby_sensitive_places": [{"name": "Hospital"}] * sens,
            "nearby_sensors": [{"is_anomaly": True}] * anom,
            "weather_alert": weather,
            "audit_log": [],
        }
        rule_out = prioritize_node(
            state, report_count=reps, weather_alert=weather, sla_age_hours=sla_age
        )
        rows.append(
            {
                "id": f"PR-{i}",
                "category": cat,
                "report_count": reps,
                "sensitive_count": sens,
                "sensor_anomalies": anom,
                "weather_alert": weather,
                "sla_age_hours": sla_age,
                "true_priority": rule_out["priority"],
                "true_score": rule_out["priority_score"],
                "state": state,
            }
        )
    return rows


def evaluate_priority(output_dir: Path = Path("evaluation/results")) -> dict[str, Any]:
    """Compare rule-based scorer and PriorityGBM on held-out split."""
    data = _build_priority_dataset(n=300, seed=42)
    train, test = data[:200], data[200:]

    X_train = np.vstack([PriorityGBM.extract_features(r) for r in train])
    y_train = np.array([r["true_score"] for r in train], dtype=np.float32)
    gbm = PriorityGBM(n_estimators=80, learning_rate=0.25)
    gbm.fit(X_train, y_train)

    def _metrics(preds: list[str], trues: list[str]) -> dict[str, float]:
        acc = sum(1 for p, t in zip(preds, trues) if p == t) / len(trues)
        p1_true = [i for i, t in enumerate(trues) if t == "P1"]
        p1_rec = (
            sum(1 for i in p1_true if preds[i] == "P1") / len(p1_true)
            if p1_true
            else 1.0
        )
        return {"agreement": round(acc, 4), "p1_recall": round(p1_rec, 4)}

    y_true = [r["true_priority"] for r in test]
    rule_preds = [
        prioritize_node(
            r["state"],
            report_count=r["report_count"],
            weather_alert=r["weather_alert"],
            sla_age_hours=r["sla_age_hours"],
        )["priority"]
        for r in test
    ]
    gbm_preds = [gbm.predict_priority(r)[0] for r in test]

    report = {
        "eval_count": len(test),
        "rules": _metrics(rule_preds, y_true),
        "ml_gbm": _metrics(gbm_preds, y_true),
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "phase5_priority.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    md = [
        "# Phase 5 Priority Scoring Evaluation (Rules vs. ML)",
        f"- **Evaluated tickets**: {len(test)}",
        "",
        "| Scorer | Agreement | P1 Recall (Headline) |",
        "|---|---:|---:|",
        f"| Rule-Based | {report['rules']['agreement']:.2%} | {report['rules']['p1_recall']:.2%} |",
        f"| Gradient-Boosted ML (`PriorityGBM`) | {report['ml_gbm']['agreement']:.2%} | {report['ml_gbm']['p1_recall']:.2%} |",
    ]
    (output_dir / "phase5_priority.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    print(json.dumps(evaluate_priority(), indent=2))
