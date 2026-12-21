"""Vector store wrapper for Qdrant with in-memory cosine search fallback."""

from dataclasses import dataclass
from typing import Any

from services.common.embeddings import cosine_similarity


@dataclass
class VectorPoint:
    point_id: str
    vector: list[float]
    payload: dict[str, Any]


class VectorStore:
    """Manages complaint and policy embeddings in Qdrant or local memory."""

    def __init__(self, qdrant_client: Any | None = None) -> None:
        self.qdrant_client = qdrant_client
        self._collections: dict[str, dict[str, VectorPoint]] = {}

    def upsert(
        self, collection: str, point_id: str, vector: list[float], payload: dict[str, Any]
    ) -> None:
        if self.qdrant_client is not None:
            from qdrant_client.models import PointStruct  # type: ignore

            self.qdrant_client.upsert(
                collection_name=collection,
                points=[PointStruct(id=point_id, vector=vector, payload=payload)],
            )
            return

        self._collections.setdefault(collection, {})[point_id] = VectorPoint(
            point_id=point_id, vector=vector, payload=payload
        )

    def search(
        self,
        collection: str,
        query_vector: list[float],
        limit: int = 10,
        filter_fn=None,
    ) -> list[dict[str, Any]]:
        if self.qdrant_client is not None:
            hits = self.qdrant_client.search(
                collection_name=collection, query_vector=query_vector, limit=limit
            )
            return [
                {"id": str(h.id), "score": float(h.score), "payload": h.payload or {}}
                for h in hits
            ]

        points = self._collections.get(collection, {}).values()
        scored: list[dict[str, Any]] = []
        for pt in points:
            if filter_fn and not filter_fn(pt.payload):
                continue
            sim = cosine_similarity(query_vector, pt.vector)
            scored.append({"id": pt.point_id, "score": sim, "payload": pt.payload})

        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:limit]
