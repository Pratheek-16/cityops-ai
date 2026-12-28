"""Production multilingual embeddings backed by the configured BGE-M3 model."""

import hashlib
import logging
import re
from collections.abc import Iterable

import numpy as np

from services.common.config import get_settings

logger = logging.getLogger(__name__)


def validate_stub_models_for_env() -> None:
    """Refuse stub models in production or when ALLOW_STUB_MODELS is not enabled."""
    settings = get_settings()
    uses_stub = (
        settings.embedding_backend.lower() == "hash"
        or settings.llm_provider.lower() == "stub"
    )
    if not uses_stub:
        return
    if settings.app_env.lower() == "production":
        raise RuntimeError(
            "Stub model backends (EMBEDDING_BACKEND=hash / LLM_PROVIDER=stub) "
            "are forbidden when APP_ENV=production."
        )
    if not settings.allow_stub_models:
        raise RuntimeError(
            "Stub model backends require ALLOW_STUB_MODELS=true."
        )
    logger.warning(
        "STUB MODELS ACTIVE (embedding_backend=%s, llm_provider=%s). "
        "Do NOT use in production.",
        settings.embedding_backend,
        settings.llm_provider,
    )


class StubHashEmbedder:
    """Deterministic lexical stub embedder for CI/tests only (never production)."""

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

    def embed_batch(self, texts: Iterable[str]) -> list[list[float]]:
        return [self.embed(t) for t in texts]


def build_embedder() -> "MultilingualEmbedder | StubHashEmbedder":
    """Return configured embedder (defaults to BGE-M3; hash stub only when explicitly allowed)."""
    validate_stub_models_for_env()
    if get_settings().embedding_backend.lower() == "hash":
        return StubHashEmbedder()
    return MultilingualEmbedder()


class MultilingualEmbedder:
    """Create normalized BGE-M3 vectors for multilingual complaint and policy text."""

    def __init__(self, model_name: str | None = None) -> None:
        from sentence_transformers import SentenceTransformer

        self.model_name = model_name or get_settings().embedding_model
        self._model = SentenceTransformer(self.model_name)
        dimension = self._model.get_sentence_embedding_dimension()
        if dimension is None:
            raise RuntimeError(f"Embedding model {self.model_name!r} has no vector dimension.")
        self.dim = dimension

    def embed(self, original_text: str, secondary_en: str = "") -> list[float]:
        """Embed original text, optionally including its English translation as context."""
        text = original_text
        if secondary_en and secondary_en != original_text:
            text = f"{original_text}\nEnglish translation: {secondary_en}"
        vector = self._model.encode(text, normalize_embeddings=True)
        return np.asarray(vector, dtype=np.float32).tolist()

    def embed_batch(self, texts: Iterable[str]) -> list[list[float]]:
        vectors = self._model.encode(list(texts), normalize_embeddings=True)
        return np.asarray(vectors, dtype=np.float32).tolist()


def cosine_similarity(a: list[float], b: list[float]) -> float:
    va = np.asarray(a, dtype=np.float32)
    vb = np.asarray(b, dtype=np.float32)
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    return float(np.dot(va, vb) / denom) if denom > 0 else 0.0
