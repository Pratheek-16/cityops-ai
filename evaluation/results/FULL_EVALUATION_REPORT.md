# CityOps AI — Full Evaluation Report

## 1. Executive Summary
- **Classification (`MultilingualClassifier`, 520 tickets)**: 100.00% accuracy, 100.00% macro-F1 (Max language gap: 0.00 pp)
- **Cross-Language Deduplication**: Precision 100.00%, Recall 100.00% (Max gap: 0.00 pp)
- **RAG & Routing (`hybrid_reranked`)**: Routing Accuracy 100.00%, Valid Citation 100.00%, Cross-lingual (`te/hi/mixed -> en`) Top-1: 100.00%
- **Priority (Rules vs. ML)**: Rules P1 Recall 100.00% vs. `PriorityGBM` P1 Recall 93.55%
- **Daily Briefing**: Factual Accuracy 100.00%, Coverage 100.00%, Hallucination Caught: True
- **Translation Spot-Check (50 samples)**: 100.00% adequacy
- **System (10x Replay, 1200 tickets)**: p95 latency `19.45 ms`, `7256.2 tickets/min`, est. `$0.000163/ticket`
- **Fairness (P1 rate gap across languages)**: `11.85 pp` (Flagged >5pp: YES)

## 2. Per-Language Classification Breakdown
| Language | Accuracy | Macro-F1 |
|---|---:|---:|
| `en` | 100.00% | 100.00% |
| `te` | 100.00% | 100.00% |
| `hi` | 100.00% | 100.00% |
| `mixed` | 100.00% | 100.00% |

## 3. Per-Language Accuracy Chart
```mermaid
xychart-beta
    title "Classification Accuracy by Language (%)"
    x-axis ["en", "te", "hi", "mixed"]
    y-axis 0 --> 100
    bar [100.0, 100.0, 100.0, 100.0]
```
