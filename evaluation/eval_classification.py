"""Evaluate classification (LLM baseline vs. multilingual classifier) on 500+ tickets."""

import json
from pathlib import Path
from typing import Any

from data.generators.generate_complaints import generate_complaints
from models.classifier import MultilingualClassifier
from services.common.llm import CATEGORIES, LLMAdapter


def compute_metrics(y_true: list[str], y_pred: list[str]) -> dict[str, float]:
    """Compute accuracy and macro-F1."""
    if not y_true:
        return {"accuracy": 0.0, "macro_f1": 0.0}
    correct = sum(1 for t, p in zip(y_true, y_pred) if t == p)
    accuracy = correct / len(y_true)

    f1s: list[float] = []
    for cls in CATEGORIES:
        tp = sum(1 for t, p in zip(y_true, y_pred) if t == cls and p == cls)
        fp = sum(1 for t, p in zip(y_true, y_pred) if t != cls and p == cls)
        fn = sum(1 for t, p in zip(y_true, y_pred) if t == cls and p != cls)
        if tp + fp + fn == 0:
            continue
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
        f1s.append(f1)

    macro_f1 = sum(f1s) / len(f1s) if f1s else 0.0
    return {"accuracy": round(accuracy, 4), "macro_f1": round(macro_f1, 4)}


def evaluate_classification(
    total_samples: int = 640,
    output_dir: Path = Path("evaluation/results"),
) -> dict[str, Any]:
    """Train multilingual classifier on train split and evaluate on 520+ held-out tickets."""
    dataset = generate_complaints(count=total_samples, seed=101)
    # Use 120 samples for training, 520 samples for evaluation (500+ requirement)
    train_set = dataset[:120]
    eval_set = dataset[120:]

    clf = MultilingualClassifier()
    clf.fit(
        [r["text"] for r in train_set],
        [r["expected_category"] for r in train_set],
    )
    clf.save(Path("models/artifacts/multilingual_classifier.json"))

    llm = LLMAdapter()
    langs = ["en", "te", "hi", "mixed"]

    def _eval_model(predict_fn) -> dict[str, Any]:
        y_true = [r["expected_category"] for r in eval_set]
        y_pred = [predict_fn(r) for r in eval_set]
        overall = compute_metrics(y_true, y_pred)

        per_lang: dict[str, dict[str, float]] = {}
        for lang in langs:
            sub_t = [r["expected_category"] for r in eval_set if r["language"] == lang]
            sub_p = [p for r, p in zip(eval_set, y_pred) if r["language"] == lang]
            per_lang[lang] = compute_metrics(sub_t, sub_p)

        accs = [m["accuracy"] for m in per_lang.values()]
        f1s = [m["macro_f1"] for m in per_lang.values()]
        acc_gap = round((max(accs) - min(accs)) * 100, 2)
        f1_gap = round((max(f1s) - min(f1s)) * 100, 2)

        return {
            "overall": overall,
            "per_language": per_lang,
            "max_accuracy_gap_pp": acc_gap,
            "max_f1_gap_pp": f1_gap,
            "gap_over_5pp_flagged": acc_gap > 5.0 or f1_gap > 5.0,
        }

    llm_res = _eval_model(lambda r: llm.classify_complaint(r["text"])[0])
    clf_res = _eval_model(lambda r: clf.predict(r["text"])[0])

    report = {
        "eval_count": len(eval_set),
        "train_count": len(train_set),
        "llm_baseline": llm_res,
        "multilingual_classifier": clf_res,
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "phase2_classification.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )

    md_lines = [
        "# Phase 2 Classification Evaluation",
        f"- **Evaluated tickets**: {len(eval_set)} (Train: {len(train_set)})",
        "",
        "| Model | Overall Acc | Overall Macro-F1 | en Acc | te Acc | hi Acc | mixed Acc | Max Gap (pp) | Gap > 5pp? |",
        "|---|---:|---:|---:|---:|---:|---:|---:|:---:|",
    ]
    for name, res in [
        ("LLM Baseline", llm_res),
        ("Multilingual Classifier", clf_res),
    ]:
        pl = res["per_language"]
        md_lines.append(
            f"| {name} | {res['overall']['accuracy']:.2%} | {res['overall']['macro_f1']:.2%} "
            f"| {pl['en']['accuracy']:.2%} | {pl['te']['accuracy']:.2%} "
            f"| {pl['hi']['accuracy']:.2%} | {pl['mixed']['accuracy']:.2%} "
            f"| {res['max_accuracy_gap_pp']:.2f} | {'YES' if res['gap_over_5pp_flagged'] else 'NO'} |"
        )

    (output_dir / "phase2_classification.md").write_text(
        "\n".join(md_lines) + "\n", encoding="utf-8"
    )
    return report


if __name__ == "__main__":
    res = evaluate_classification()
    print(json.dumps(res, indent=2))
