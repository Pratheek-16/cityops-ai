"""Workflow node 4: hybrid BM25 + multilingual vector policy retriever with reranker."""

import json
import math
from pathlib import Path
import re
from typing import Any
from datetime import date

from services.common.embeddings import MultilingualEmbedder
from services.common.vector_store import QdrantVectorStore, VectorStore

COLLECTION_POLICIES = "policy_chunks"


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[\w\u0900-\u097F\u0C00-\u0C7F]+", text.lower())


class HybridPolicyRetriever:
    """Indexes municipal policies and retrieves cited sections via BM25 + Vector + Rerank."""

    def __init__(
        self,
        vector_store: VectorStore | None = None,
        embedder: MultilingualEmbedder | None = None,
    ) -> None:
        self.embedder = embedder or MultilingualEmbedder()
        self.vector_store = vector_store or QdrantVectorStore(vector_size=self.embedder.dim)
        self.docs: list[dict[str, Any]] = []
        self._doc_tokens: list[list[str]] = []
        self._df: dict[str, int] = {}
        self._avgdl: float = 1.0

    def index_policies(self, policies: list[dict[str, Any]]) -> int:
        """Index policy documents into both BM25 index and vector store."""
        self.docs = list(policies)
        self._doc_tokens = []
        self._df = {}

        for pol in self.docs:
            full_text = f"{pol['title']} {pol['section']} {pol['content']}"
            toks = _tokenize(full_text)
            self._doc_tokens.append(toks)
            for tok in set(toks):
                self._df[tok] = self._df.get(tok, 0) + 1

            vec = self.embedder.embed(full_text)
            payload = {
                **pol,
                "effective_date_order": date.fromisoformat(pol["effective_date"]).toordinal(),
            }
            self.vector_store.upsert(
                COLLECTION_POLICIES,
                point_id=pol["policy_id"],
                vector=vec,
                payload=payload,
            )

        self.vector_store.delete_except(
            COLLECTION_POLICIES, {pol["policy_id"] for pol in self.docs}
        )
        total_len = sum(len(t) for t in self._doc_tokens)
        self._avgdl = total_len / max(1, len(self._doc_tokens))
        return len(self.docs)

    @classmethod
    def from_json(
        cls,
        path: Path = Path("data/policies/policies.json"),
        *,
        vector_store: VectorStore | None = None,
        embedder: MultilingualEmbedder | None = None,
    ) -> "HybridPolicyRetriever":
        retriever = cls(vector_store=vector_store, embedder=embedder)
        if path.exists():
            policies = json.loads(path.read_text(encoding="utf-8"))
            retriever.index_policies(policies)
        return retriever

    def _bm25_scores(self, query: str) -> dict[str, float]:
        q_toks = _tokenize(query)
        n_docs = max(1, len(self.docs))
        k1, b = 1.5, 0.75
        scores: dict[str, float] = {}

        for doc, toks in zip(self.docs, self._doc_tokens):
            dl = len(toks)
            tf_map: dict[str, int] = {}
            for t in toks:
                tf_map[t] = tf_map.get(t, 0) + 1
            score = 0.0
            for qt in q_toks:
                if qt not in tf_map:
                    continue
                df = self._df.get(qt, 0)
                idf = math.log((n_docs - df + 0.5) / (df + 0.5) + 1.0)
                tf = tf_map[qt]
                denom = tf + k1 * (1 - b + b * (dl / self._avgdl))
                score += idf * (tf * (k1 + 1)) / max(denom, 1e-9)
            scores[doc["policy_id"]] = score

        max_s = max(scores.values(), default=0.0)
        if max_s > 0:
            scores = {k: v / max_s for k, v in scores.items()}
        return scores

    def retrieve(
        self,
        query_original: str,
        query_english: str = "",
        department_filter: str | None = None,
        language_filter: str | None = None,
        min_effective_date: str | None = None,
        top_k: int = 3,
        mode: str = "hybrid_reranked",
    ) -> list[dict[str, Any]]:
        """Retrieve policy chunks using 'bm25_only', 'vector_only', or 'hybrid_reranked'."""
        def _passes_filter(pol: dict[str, Any]) -> bool:
            if department_filter and pol.get("department") != department_filter:
                return False
            if language_filter and pol.get("language") != language_filter:
                return False
            eff = pol.get("effective_date", "")
            # B13: Never retrieve policies not yet in force or superseded
            if eff and eff > date.today().isoformat():
                return False
            if pol.get("is_current") is False:
                return False
            if min_effective_date and eff < min_effective_date:
                return False
            return True

        bm25_query = f"{query_original} {query_english}".strip()
        bm25 = self._bm25_scores(bm25_query) if mode != "vector_only" else {}

        vec_hits: dict[str, float] = {}
        if mode != "bm25_only":
            q_vec = self.embedder.embed(query_original, secondary_en=query_english)
            filters: dict[str, Any] = {}
            if department_filter:
                filters["department"] = department_filter
            if language_filter:
                filters["language"] = language_filter
            if min_effective_date:
                filters["effective_date_order"] = {
                    "gte": date.fromisoformat(min_effective_date).toordinal()
                }
            raw_hits = self.vector_store.search(
                COLLECTION_POLICIES,
                q_vec,
                limit=len(self.docs) or 10,
                filters=filters,
            )
            vec_hits = {h["id"]: max(0.0, float(h["score"])) for h in raw_hits}

        results: list[dict[str, Any]] = []
        for pol in self.docs:
            if not _passes_filter(pol):
                continue
            pid = pol["policy_id"]
            b_score = bm25.get(pid, 0.0)
            v_score = vec_hits.get(pid, 0.0)

            if mode == "bm25_only":
                combined = b_score
            elif mode == "vector_only":
                combined = v_score
            else:
                # Hybrid + rerank bonus if department keyword appears in query
                rerank_bonus = 0.1 if pol["department"].split("_")[0] in bm25_query.lower() else 0.0
                combined = 0.35 * b_score + 0.65 * v_score + rerank_bonus

            results.append(
                {
                    "policy_id": pid,
                    "title": pol["title"],
                    "department": pol["department"],
                    "section": pol["section"],
                    "effective_date": pol["effective_date"],
                    "version": pol["version"],
                    "language": pol["language"],
                    "snippet": pol["content"][:280],
                    "score": round(min(1.0, combined), 4),
                }
            )

        results.sort(key=lambda x: x["score"], reverse=True)
        return results[:top_k]


def retrieve_policy_node(
    state: dict[str, Any],
    retriever: HybridPolicyRetriever,
    top_k: int = 3,
    mode: str = "hybrid_reranked",
) -> dict[str, Any]:
    """Retrieve relevant policy evidence independently of predicted category (B11).

    Flags for human review when the top retrieved department disagrees with the
    classifier's predicted category.
    """
    text = state.get("masked_text") or state["original_text"]
    en_text = state.get("english_translation", "")
    predicted_cat = state.get("category")
    retry_count = int(state.get("retry_count", 0))

    # B12: Make each retry change retrieval inputs instead of repeating identically
    effective_top_k = top_k + (retry_count * 2)
    effective_mode = mode
    retry_change: str | None = None
    if retry_count == 1:
        effective_mode = "vector_only"
        retry_change = f"widened_top_k={effective_top_k},mode=vector_only"
    elif retry_count >= 2:
        effective_mode = "bm25_only"
        en_text = f"{en_text} {predicted_cat.replace('_', ' ') if predicted_cat else ''}".strip()
        retry_change = f"widened_top_k={effective_top_k},mode=bm25_only,expanded_query=category"

    # B11: retrieve without filtering by predicted category so RAG can catch classifier mistakes
    evidence = retriever.retrieve(
        query_original=text,
        query_english=en_text,
        top_k=effective_top_k,
        mode=effective_mode,
    )

    needs_human = bool(state.get("needs_human", False))
    top_dept = evidence[0]["department"] if evidence else None
    disagreement = bool(
        predicted_cat and top_dept and top_dept != predicted_cat
    )
    if disagreement:
        needs_human = True

    audit = list(state.get("audit_log", []))
    audit.append(
        {
            "node": "retrieve_policy",
            "mode": effective_mode,
            "top_k": effective_top_k,
            "retry_count": retry_count,
            "retry_change": retry_change,
            "evidence_count": len(evidence),
            "top_policy_id": evidence[0]["policy_id"] if evidence else None,
            "predicted_category": predicted_cat,
            "retrieved_department": top_dept,
            "category_disagreement": disagreement,
        }
    )
    return {
        **state,
        "policy_evidence": evidence,
        "needs_human": needs_human,
        "audit_log": audit,
    }
