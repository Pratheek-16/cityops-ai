# CityOps AI — Honest Evaluation Notes (Phase 4)

> **Important disclosure:** The legacy metrics stored under `evaluation/baseline/`
> (e.g., 100% classification/routing accuracy and 7,256 tickets/min throughput) were
> generated against synthetic templates and in-memory fakes. They are **not** valid
> production accuracy, RAG, or throughput claims.

## What was genuinely measured in this remediation
1. **Parallel cross-language priority fairness probe** ([`fairness_probe.py`](../fairness_probe.py) → [`fairness_probe.json`](fairness_probe.json)):
   - Evaluates 5 parallel incident scenarios across `en`, `te`, `hi`, and `mixed` with `english_translation=""` (so scoring does not depend on translation succeeding).
   - **Real bugs caught & fixed during probe**:
     - Hindi `"गैस लीक"` was missing from `gas_or_explosion` in `config/hazards.yaml` (`hi` scored `P3` while `en`/`te`/`mixed` scored `P1`).
     - Hindi `"जल"` matched as a substring inside `"बिजली"` (`बि + जल + ी`), falsely boosting electrical complaints with `fire_and_smoke`.
   - **After fix**: `5/5` exact cross-language agreement, **0.0 pp** max P1-rate gap (`en`: 40%, `te`: 40%, `hi`: 40%, `mixed`: 40%).
2. **Written priority annotation rubric**: [`docs/PRIORITY_RUBRIC.md`](../../docs/PRIORITY_RUBRIC.md).

## What remains blocked on external data / live stack
- **E1 / E3 / E4 / E7**: Collecting a 500+ item held-out, cluster-separated evaluation set (with ≥100 items per language, real licensed 311 data, and ≥200 independently double-annotated priority labels) requires human/external annotation not available in this local session.
- **E6**: Live-stack benchmark (Kafka + Postgres/PostGIS + Qdrant + Redis + real LLM latencies for p50/p95/p99) requires completing the Docker API image build and running the full Compose stack.
