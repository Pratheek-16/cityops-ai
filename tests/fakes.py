"""Explicit test-only adapters for external infrastructure and model services."""

import hashlib
import re
from collections import defaultdict, deque
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import numpy as np

from services.common.embeddings import cosine_similarity


class InMemoryBroker:
    def __init__(self) -> None:
        self.topics: dict[str, deque[dict[str, Any]]] = defaultdict(deque)

    def publish(self, topic: str, payload: dict[str, Any]) -> None:
        self.topics[topic].append(payload)

    def consume(self, topic: str, max_messages: int = 100) -> list[dict[str, Any]]:
        messages = self.topics[topic]
        result = []
        while messages and len(result) < max_messages:
            result.append(messages.popleft())
        return result


class HashTestEmbedder:
    """Deterministic lexical embeddings for tests; not suitable for production retrieval."""

    dim = 128

    def embed(self, original_text: str, secondary_en: str = "") -> list[float]:
        text = secondary_en if secondary_en and secondary_en != original_text else original_text
        vector = np.zeros(self.dim, dtype=np.float32)
        cleaned = re.sub(r"\s+", " ", text.lower().strip())
        for index in range(max(0, len(cleaned) - 2)):
            gram = cleaned[index : index + 3]
            slot = int(hashlib.sha256(gram.encode("utf-8")).hexdigest(), 16) % self.dim
            vector[slot] += 1.0
        norm = float(np.linalg.norm(vector))
        return (vector / norm if norm else vector).tolist()


class InMemoryVectorStore:
    def __init__(self) -> None:
        self.collections: dict[str, dict[str, tuple[list[float], dict[str, Any]]]] = {}

    def upsert(
        self, collection: str, point_id: str, vector: list[float], payload: dict[str, Any]
    ) -> None:
        self.collections.setdefault(collection, {})[point_id] = (vector, payload)

    def search(
        self,
        collection: str,
        query_vector: list[float],
        limit: int = 10,
        filters: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        scored = []
        for point_id, (vector, payload) in self.collections.get(collection, {}).items():
            if not self._matches(payload, filters or {}):
                continue
            scored.append(
                {
                    "id": point_id,
                    "score": cosine_similarity(query_vector, vector),
                    "payload": payload,
                }
            )
        return sorted(scored, key=lambda item: item["score"], reverse=True)[:limit]

    def delete_except(self, collection: str, point_ids: set[str]) -> None:
        points = self.collections.get(collection, {})
        self.collections[collection] = {
            point_id: value for point_id, value in points.items() if point_id in point_ids
        }

    def clear(self, collection: str) -> None:
        self.collections.pop(collection, None)

    @staticmethod
    def _matches(payload: dict[str, Any], filters: dict[str, Any]) -> bool:
        for key, expected in filters.items():
            actual = payload.get(key)
            if isinstance(expected, dict):
                if "gte" in expected and (actual is None or actual < expected["gte"]):
                    return False
                if "lte" in expected and (actual is None or actual > expected["lte"]):
                    return False
            elif actual != expected:
                return False
        return True


class InMemoryTranslationCache:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def get(self, key: str) -> str | None:
        return self.values.get(key)

    def set(self, key: str, value: str) -> None:
        self.values[key] = value


class AllowAllRateLimiter:
    def allow(self, identity: str, limit: int, window_seconds: int = 60) -> bool:
        return True


class NoopDistributedLock:
    @contextmanager
    def hold(
        self, key: str, *, timeout_seconds: int = 60, blocking_timeout_seconds: int = 10
    ):
        yield


class InMemoryAsyncRedis:
    def __init__(self) -> None:
        self._kv: dict[str, str] = {}

    class PubSub:
        async def subscribe(self, channel: str) -> None:
            return None

        async def listen(self):
            if False:
                yield {}

        async def aclose(self) -> None:
            return None

    async def ping(self) -> bool:
        return True

    async def publish(self, channel: str, message: str) -> int:
        return 1

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        self._kv[key] = value
        return True

    async def getdel(self, key: str) -> str | None:
        return self._kv.pop(key, None)

    async def aclose(self) -> None:
        return None

    def pubsub(self):
        return self.PubSub()


def fixture_translate(text: str, language: str) -> str:
    return f"Fixture translation ({language}): {text}"


def build_test_retriever(path: Path = Path("data/policies/policies.json")):
    from services.workflow.nodes.retrieve_policy import HybridPolicyRetriever

    return HybridPolicyRetriever.from_json(
        path,
        vector_store=InMemoryVectorStore(),
        embedder=HashTestEmbedder(),
    )


def build_test_app(database_url: str, *, seed_data_dir: Path, seed_users: bool = True):
    from langgraph.checkpoint.memory import InMemorySaver

    from data.generators.seed_all import seed_database
    from services.api.main import create_app
    from services.common.config import get_settings
    from services.common.database import get_engine, get_session_factory
    from services.common.models import Base
    from services.normalizer.pipeline import NormalizerPipeline
    from services.normalizer.translator import Translator
    from services.workflow.nodes.retrieve_policy import HybridPolicyRetriever

    embedder = HashTestEmbedder()
    seed_store = InMemoryVectorStore()
    seed_retriever = HybridPolicyRetriever(vector_store=seed_store, embedder=embedder)
    seed_translator = Translator(
        cache=InMemoryTranslationCache(),
        llm_translate_fn=fixture_translate,
    )
    Base.metadata.create_all(get_engine(database_url))
    with get_session_factory(database_url)() as session:
        seed_database(
            session,
            data_dir=seed_data_dir,
            translator=seed_translator,
            retriever=seed_retriever,
        )
        session.commit()

    def seed_test_users(db_url: str) -> None:
        from services.api.auth import hash_password
        from services.common.models import User

        test_users = [
            ("admin@cityops.local", "Admin", None, "admin-dev-password"),
            ("operator@cityops.local", "Operator", None, "operator-dev-password"),
            ("officer@cityops.local", "Department Officer", "water_sanitation", "officer-dev-password"),
            ("viewer@cityops.local", "Viewer", None, "viewer-dev-password"),
        ]
        with get_session_factory(db_url)() as db:
            for email, role, dept, pw in test_users:
                if db.get(User, email) is None:
                    db.add(
                        User(
                            email=email,
                            role=role,
                            department=dept,
                            password_hash=hash_password(pw),
                            is_active=True,
                        )
                    )
            db.commit()

    _ = seed_test_users
    if seed_users:
        seed_test_users(database_url)

    settings = get_settings()
    settings.internal_worker_token = "test-worker-token"
    publisher = InMemoryBroker()
    app = create_app(
        database_url,
        vector_store=InMemoryVectorStore(),
        embedder=embedder,
        broker=publisher,
        checkpointer=InMemorySaver(),
        normalizer=NormalizerPipeline(
            translator=Translator(
                cache=InMemoryTranslationCache(),
                llm_translate_fn=fixture_translate,
            )
        ),
        redis_async_client=InMemoryAsyncRedis(),
        rate_limiter=AllowAllRateLimiter(),
        distributed_lock=NoopDistributedLock(),
        test_mode=True,
        briefing_output_dir=seed_data_dir.parent / "briefings",
    )
    return app, publisher
