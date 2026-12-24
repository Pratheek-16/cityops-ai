# CityOps AI — Evaluation Report

> **Important:** Legacy 100% synthetic/circular metrics have been moved to
> [`evaluation/baseline/legacy/`](../baseline/legacy/) and are **not** valid
> production accuracy, RAG, or throughput claims.

## 1. What Has Actually Been Measured

### Cross-Language Priority Consistency Probe (`fairness_probe.py`)
- **Label:** Small synthetic probe, **not** a fairness guarantee or a substitute for a
  500+ item held-out human-labeled dataset.
- **Scenarios:** 5 parallel incident scenarios across `en`, `te`, `hi`, and `mixed`
  with `english_translation=""` (scoring must not depend on translation succeeding).
- **Result:** `5/5` exact cross-language agreement, `0.0 pp` max P1-rate gap.
- **Raw output:** [`fairness_probe.json`](fairness_probe.json).

## 2. Not Yet Validly Measured
- Classification accuracy / macro-F1 (blocked on independent human-labeled held-out set)
- Deduplication precision / recall (blocked on held-out cluster-separated set)
- Cross-lingual RAG retrieval & routing accuracy (blocked on held-out set)
- Priority P1 recall & precision against independent rubric labels ([`docs/PRIORITY_RUBRIC.md`](../../docs/PRIORITY_RUBRIC.md))
- Live-stack p50/p95/p99 latency, throughput, and cost per ticket (blocked on live Compose stack)

See [`HONEST_EVALUATION_NOTES.md`](HONEST_EVALUATION_NOTES.md) for details.
