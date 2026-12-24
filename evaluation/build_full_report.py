"""Aggregate evaluation results into FULL_EVALUATION_REPORT.md.

Legacy synthetic metrics are archived in evaluation/baseline/legacy/ and are
never presented as valid production benchmarks (N4).
"""

import json
from pathlib import Path
from typing import Any


def build_full_report(results_dir: Path = Path("evaluation/results")) -> Path:
    def _load(name: str) -> dict[str, Any]:
        p = results_dir / name
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}

    probe = _load("fairness_probe.json")
    lines = [
        "# CityOps AI — Evaluation Report",
        "",
        "> **Important:** Legacy 100% synthetic/circular metrics have been moved to",
        "> `evaluation/baseline/legacy/` and are **not** valid production claims.",
        "",
        "## 1. What Has Actually Been Measured",
        "",
        "### Cross-Language Priority Consistency Probe (`fairness_probe.py`)",
        "- **Label:** Small synthetic probe, **not** a fairness guarantee.",
        f"- **Scenarios:** {probe.get('n_parallel_cases', 0)} parallel scenarios (`en`, `te`, `hi`, `mixed`).",
        (
            f"- **Exact agreement:** `{probe.get('exact_cross_language_agreement', 'n/a')}` "
            f"(max P1-rate gap: `{probe.get('max_p1_gap_pp', 'n/a')} pp`)"
        ),
        "",
        "## 2. Not Yet Validly Measured",
        "- Held-out classification, dedupe, RAG, and priority metrics (blocked on external labels).",
        "- Live-stack p50/p95/p99 latency and throughput (blocked on full Compose stack).",
    ]
    out_path = results_dir / "FULL_EVALUATION_REPORT.md"
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path


if __name__ == "__main__":
    p = build_full_report()
    print(f"Generated {p}")
