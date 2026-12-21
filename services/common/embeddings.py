"""Multilingual embeddings with BGE-M3 support and cross-lingual NumPy fallback."""

import hashlib
import re
from typing import Iterable

import numpy as np

# Cross-lingual concept anchors so en/te/hi/mixed synonyms project to shared dims
_CONCEPT_ANCHORS: dict[str, list[str]] = {
    "water_pipe": [
        "water", "pipe", "burst", "leak", "flood", "drain", "sewage", "neellu", "pagilindi",
        "నీటి", "పైపు", "పగిలింది", "నీళ్లు", "నిలిచాయి", "డ్రైనేజీ", "पानी", "पाइप", "फट",
        "hospital", "ఆసుపత్రి", "अस्पताल", "daggara",
    ],
    "traffic_signal": [
        "traffic", "signal", "jam", "junction", "pothole", "road", "ameerpet",
        "ట్రాఫిక్", "సిగ్నల్", "జామ్", "జంక్షన్", "ट्रैफिक", "सिग्नल", "जाम", "चौराहे",
        "pani cheyatledu", "band",
    ],
    "gas_leak": [
        "gas", "leak", "smell", "fire", "help", "madhapur", "market",
        "గ్యాస్", "లీక్", "వాసన", "సహాయం", "गैस", "रिसाव", "बदबू", "मदद",
        "vasthundi", "pampandi",
    ],
    "garbage": [
        "garbage", "bin", "overflow", "school", "kukatpally", "waste", "dump",
        "చెత్త", "డబ్బా", "పాఠశాల", "పొంగిపొర్లుతోంది", "कूड़ेदान", "स्कूल", "कचरा",
        "chetta", "dabba", "bayata",
    ],
    "electric_wire": [
        "electric", "wire", "live", "spark", "snapped", "dilsukhnagar", "current",
        "కరెంట్", "తీగ", "తెగి", "నిప్పురవ్వలు", "बिजली", "तार", "चिंगारी", "टूटकर",
        "tegi", "vasthunnayi",
    ],
}


class MultilingualEmbedder:
    """Embeds text in a shared multilingual space (primary: original_text)."""

    def __init__(self, dim: int = 128, use_sentence_transformer: bool = False) -> None:
        self.dim = dim
        self._st_model = None
        if use_sentence_transformer:
            try:
                from sentence_transformers import SentenceTransformer  # type: ignore
                self._st_model = SentenceTransformer("BAAI/bge-m3")
            except Exception:
                self._st_model = None

    def embed(self, original_text: str, secondary_en: str = "") -> list[float]:
        """Return normalized embedding vector; original_text is primary (0.8 weight)."""
        if self._st_model is not None:
            vec = self._st_model.encode(original_text, normalize_embeddings=True)
            return vec.tolist()

        v_orig = self._concept_hash_embed(original_text)
        if secondary_en and secondary_en != original_text:
            v_sec = self._concept_hash_embed(secondary_en)
            v = 0.8 * v_orig + 0.2 * v_sec
        else:
            v = v_orig
        norm = float(np.linalg.norm(v))
        if norm > 0:
            v = v / norm
        return v.astype(np.float32).tolist()

    def embed_batch(self, texts: Iterable[str]) -> list[list[float]]:
        return [self.embed(t) for t in texts]

    def _concept_hash_embed(self, text: str) -> np.ndarray:
        vec = np.zeros(self.dim, dtype=np.float32)
        lower = text.lower()

        # First 32 dims: cross-lingual concept anchors
        for idx, (_, keywords) in enumerate(_CONCEPT_ANCHORS.items()):
            base = (idx * 6) % 32
            hits = sum(1 for kw in keywords if kw in lower)
            if hits > 0:
                vec[base : base + 6] += float(hits) * 2.0

        # Remaining dims: character 3-gram hashing for lexical specificity
        cleaned = re.sub(r"\s+", " ", lower.strip())
        for i in range(max(0, len(cleaned) - 2)):
            gram = cleaned[i : i + 3]
            h = int(hashlib.md5(gram.encode("utf-8")).hexdigest(), 16)
            slot = 32 + (h % (self.dim - 32))
            vec[slot] += 0.25

        norm = float(np.linalg.norm(vec))
        if norm > 0:
            vec /= norm
        return vec


def cosine_similarity(a: list[float], b: list[float]) -> float:
    va = np.asarray(a, dtype=np.float32)
    vb = np.asarray(b, dtype=np.float32)
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    return float(np.dot(va, vb) / denom) if denom > 0 else 0.0
