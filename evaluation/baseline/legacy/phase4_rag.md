# Phase 4 RAG & Routing Evaluation
- **Cross-lingual (te/hi/mixed -> English policy) Top-1 Accuracy**: 100.00%

| Retrieval Setting | Context Precision | Faithfulness | Routing Accuracy | Valid Citation | Max Gap (pp) | Gap > 5pp? |
|---|---:|---:|---:|---:|---:|:---:|
| bm25_only | 38.33% | 100.00% | 90.00% | 100.00% | 20.00 | YES |
| vector_only | 46.67% | 100.00% | 100.00% | 100.00% | 0.00 | NO |
| hybrid_reranked | 46.67% | 100.00% | 100.00% | 100.00% | 0.00 | NO |
