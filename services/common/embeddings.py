"""Production multilingual embeddings backed by the configured BGE-M3 model."""

from collections.abc import Iterable

import numpy as np

from services.common.config import get_settings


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
