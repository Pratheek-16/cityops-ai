"""Evaluate cross-lingual RAG (3 settings) and policy-grounded routing."""

import json
from pathlib import Path
from typing import Any

from data.generators.generate_complaints import TEMPLATES
from services.workflow.nodes.retrieve_policy import HybridPolicyRetriever
from services.workflow.nodes.route import route_node


def evaluate_rag_and_routing(
    output_dir: Path = Path("evaluation/results"),
) -> dict[str, Any]:
    """Compare bm25_only, vector_only, and hybrid_reranked + cross-lingual EN-policy retrieval."""
    retriever = HybridPolicyRetriever.from_json(Path("data/policies/policies.json"))
    modes = ["bm25_only", "vector_only", "hybrid_reranked"]

    samples: list[dict[str, Any]] = []
    for idx, t in enumerate(TEMPLATES):
        for lang, text in t["variants"].items():
            samples.append(
                {
                    "id": f"RAG-{idx}-{lang}",
                    "original_text": text,
                    "english_translation": t["variants"]["en"] if lang != "en" else text,
                    "language": lang,
                    "expected_department": t["category"],
                }
            )

    settings_results: dict[str, Any] = {}
    for mode in modes:
        per_lang: dict[str, dict[str, float]] = {}
        all_ctx_prec: list[float] = []
        all_faith: list[float] = []
        all_route_acc: list[float] = []
        all_valid_cite: list[float] = []

        for lang in ("en", "te", "hi", "mixed"):
            lang_samples = [s for s in samples if s["language"] == lang]
            ctx_prec_hits = 0
            faith_hits = 0
            route_hits = 0
            cite_hits = 0

            for s in lang_samples:
                ev = retriever.retrieve(
                    query_original=s["original_text"],
                    query_english=s["english_translation"],
                    top_k=3,
                    mode=mode,
                )
                relevant = [e for e in ev if e["department"] == s["expected_department"]]
                ctx_prec = len(relevant) / max(1, len(ev))
                ctx_prec_hits += ctx_prec

                routed = route_node(
                    {
                        "ticket_id": s["id"],
                        "policy_evidence": ev,
                        "audit_log": [],
                    }
                )
                dept = routed["department"]
                cited = routed.get("cited_policy")
                if cited and cited.get("department") == dept:
                    faith_hits += 1
                    cite_hits += 1
                if dept == s["expected_department"]:
                    route_hits += 1

            n = max(1, len(lang_samples))
            per_lang[lang] = {
                "context_precision": round(ctx_prec_hits / n, 4),
                "faithfulness": round(faith_hits / n, 4),
                "routing_accuracy": round(route_hits / n, 4),
                "valid_citation_rate": round(cite_hits / n, 4),
            }
            all_ctx_prec.append(ctx_prec_hits / n)
            all_faith.append(faith_hits / n)
            all_route_acc.append(route_hits / n)
            all_valid_cite.append(cite_hits / n)

        accs = [m["routing_accuracy"] for m in per_lang.values()]
        gap_pp = round((max(accs) - min(accs)) * 100, 2)
        settings_results[mode] = {
            "overall": {
                "context_precision": round(sum(all_ctx_prec) / 4, 4),
                "faithfulness": round(sum(all_faith) / 4, 4),
                "routing_accuracy": round(sum(all_route_acc) / 4, 4),
                "valid_citation_rate": round(sum(all_valid_cite) / 4, 4),
            },
            "per_language": per_lang,
            "max_routing_gap_pp": gap_pp,
            "gap_over_5pp_flagged": gap_pp > 5.0,
        }

    # Dedicated cross-lingual evaluation: non-English queries -> English-only policies
    cross_lingual_hits = 0
    non_en = [s for s in samples if s["language"] in ("te", "hi", "mixed")]
    for s in non_en:
        ev = retriever.retrieve(
            query_original=s["original_text"],
            query_english="",  # test pure original_text cross-lingual retrieval
            language_filter="en",
            top_k=3,
            mode="hybrid_reranked",
        )
        if ev and ev[0]["department"] == s["expected_department"]:
            cross_lingual_hits += 1

    report = {
        "eval_samples": len(samples),
        "settings_comparison": settings_results,
        "cross_lingual_to_english_top1_acc": round(
            cross_lingual_hits / max(1, len(non_en)), 4
        ),
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "phase4_rag.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )

    md = [
        "# Phase 4 RAG & Routing Evaluation",
        f"- **Cross-lingual (te/hi/mixed -> English policy) Top-1 Accuracy**: {report['cross_lingual_to_english_top1_acc']:.2%}",
        "",
        "| Retrieval Setting | Context Precision | Faithfulness | Routing Accuracy | Valid Citation | Max Gap (pp) | Gap > 5pp? |",
        "|---|---:|---:|---:|---:|---:|:---:|",
    ]
    for mode, res in settings_results.items():
        ov = res["overall"]
        md.append(
            f"| {mode} | {ov['context_precision']:.2%} | {ov['faithfulness']:.2%} "
            f"| {ov['routing_accuracy']:.2%} | {ov['valid_citation_rate']:.2%} "
            f"| {res['max_routing_gap_pp']:.2f} | {'YES' if res['gap_over_5pp_flagged'] else 'NO'} |"
        )
    (output_dir / "phase4_rag.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    print(json.dumps(evaluate_rag_and_routing(), indent=2))
