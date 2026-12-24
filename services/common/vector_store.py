"""Qdrant-backed vector storage for policy and complaint embeddings."""

from typing import Any, ClassVar, Protocol
from uuid import NAMESPACE_URL, UUID, uuid5

from services.common.config import get_settings


class VectorStore(Protocol):
    """Vector-store operations required by workflow and retrieval components."""

    def upsert(
        self, collection: str, point_id: str, vector: list[float], payload: dict[str, Any]
    ) -> None: ...

    def search(
        self,
        collection: str,
        query_vector: list[float],
        limit: int = 10,
        filters: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]: ...

    def delete_except(self, collection: str, point_ids: set[str]) -> None: ...

    def clear(self, collection: str) -> None: ...


class QdrantVectorStore:
    """Create indexed collections and execute filtered vector operations in Qdrant."""

    _PAYLOAD_INDEXES: ClassVar[dict[str, str]] = {
        "category": "keyword",
        "department": "keyword",
        "language": "keyword",
        "ticket_id": "keyword",
        "incident_id": "keyword",
        "reported_at": "keyword",
        "reported_at_epoch": "float",
        "effective_date": "keyword",
        "effective_date_order": "integer",
        "latitude": "float",
        "longitude": "float",
    }

    def __init__(
        self,
        vector_size: int,
        *,
        url: str | None = None,
        api_key: str | None = None,
        client: Any | None = None,
    ) -> None:
        if vector_size <= 0:
            raise ValueError("Qdrant vector size must be positive.")
        self.vector_size = vector_size
        if client is None:
            from qdrant_client import QdrantClient

            settings = get_settings()
            client = QdrantClient(
                url=url or settings.qdrant_url,
                api_key=api_key or settings.qdrant_api_key or None,
                prefer_grpc=False,
            )
        self.client = client
        self._initialized: set[str] = set()

    def upsert(
        self, collection: str, point_id: str, vector: list[float], payload: dict[str, Any]
    ) -> None:
        from qdrant_client.models import PointStruct

        self._ensure_collection(collection, len(vector))
        self.client.upsert(
            collection_name=collection,
            points=[
                PointStruct(
                    id=self._qdrant_id(point_id),
                    vector=vector,
                    payload={**payload, "_point_id": point_id},
                )
            ],
            wait=True,
        )

    def search(
        self,
        collection: str,
        query_vector: list[float],
        limit: int = 10,
        filters: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        from qdrant_client.models import FieldCondition, Filter, MatchValue, Range

        self._ensure_collection(collection, len(query_vector))
        query_filter = None
        if filters:
            must = []
            for key, value in filters.items():
                if isinstance(value, dict):
                    must.append(
                        FieldCondition(
                            key=key,
                            range=Range(gte=value.get("gte"), lte=value.get("lte")),
                        )
                    )
                else:
                    must.append(FieldCondition(key=key, match=MatchValue(value=value)))
            query_filter = Filter(must=must)
        response = self.client.query_points(
            collection_name=collection,
            query=query_vector,
            query_filter=query_filter,
            limit=limit,
            with_payload=True,
        )
        hits = response.points if hasattr(response, "points") else response
        return [
            {
                "id": (hit.payload or {}).get("_point_id", str(hit.id)),
                "score": float(hit.score),
                "payload": {
                    key: value
                    for key, value in (hit.payload or {}).items()
                    if key != "_point_id"
                },
            }
            for hit in hits
        ]

    def delete_except(self, collection: str, point_ids: set[str]) -> None:
        from qdrant_client.models import PointIdsList

        if not self.client.collection_exists(collection):
            return
        stale_ids: list[int | UUID] = []
        offset: Any | None = None
        while True:
            points, offset = self.client.scroll(
                collection_name=collection,
                limit=256,
                offset=offset,
                with_payload=["_point_id"],
                with_vectors=False,
            )
            stale_ids.extend(
                point.id
                for point in points
                if (point.payload or {}).get("_point_id", str(point.id)) not in point_ids
            )
            if offset is None:
                break
        if stale_ids:
            self.client.delete(
                collection_name=collection,
                points_selector=PointIdsList(points=stale_ids),
                wait=True,
            )

    def clear(self, collection: str) -> None:
        if self.client.collection_exists(collection):
            self.client.delete_collection(collection_name=collection)
        self._initialized.discard(collection)

    def _ensure_collection(self, collection: str, vector_size: int) -> None:
        from qdrant_client.models import Distance, VectorParams

        if vector_size != self.vector_size:
            raise ValueError(
                f"Embedding dimension {vector_size} does not match configured "
                f"Qdrant dimension {self.vector_size}."
            )
        if collection in self._initialized:
            return
        if not self.client.collection_exists(collection):
            self.client.create_collection(
                collection_name=collection,
                vectors_config=VectorParams(size=vector_size, distance=Distance.COSINE),
            )
        from qdrant_client.models import PayloadSchemaType

        for field, schema_name in self._PAYLOAD_INDEXES.items():
            self.client.create_payload_index(
                collection_name=collection,
                field_name=field,
                field_schema=getattr(PayloadSchemaType, schema_name.upper()),
                wait=True,
            )
        self._initialized.add(collection)

    @staticmethod
    def _qdrant_id(point_id: str) -> int | UUID:
        try:
            return UUID(point_id)
        except ValueError:
            return uuid5(NAMESPACE_URL, f"cityops:{point_id}")
