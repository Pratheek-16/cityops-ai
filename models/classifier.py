"""Lightweight multilingual complaint classifier (char + word n-gram TF-IDF + Softmax)."""

import json
import re
from collections.abc import Iterable
from pathlib import Path

import numpy as np


def _extract_ngrams(text: str) -> list[str]:
    cleaned = re.sub(r"\s+", " ", text.lower().strip())
    tokens = cleaned.split(" ")
    feats: list[str] = []
    for tok in tokens:
        if not tok:
            continue
        feats.append(f"w:{tok}")
        padded = f"<{tok}>"
        for n in (3, 4):
            for i in range(max(0, len(padded) - n + 1)):
                feats.append(f"c{n}:{padded[i:i+n]}")
    return feats


class MultilingualClassifier:
    """Fast multilingual classifier operating on original_text with calibrated confidence."""

    def __init__(self, max_features: int = 4000) -> None:
        self.max_features = max_features
        self.vocab: dict[str, int] = {}
        self.idf: np.ndarray | None = None
        self.classes: list[str] = []
        self.weights: np.ndarray | None = None
        self.bias: np.ndarray | None = None

    def _featurize(self, texts: Iterable[str], fit: bool = False) -> np.ndarray:
        docs = [_extract_ngrams(t) for t in texts]
        if fit:
            df: dict[str, int] = {}
            for d in docs:
                for tok in set(d):
                    df[tok] = df.get(tok, 0) + 1
            top = sorted(df.items(), key=lambda x: x[1], reverse=True)[: self.max_features]
            self.vocab = {tok: idx for idx, (tok, _) in enumerate(top)}
            n_docs = max(1, len(docs))
            self.idf = np.array(
                [np.log((1 + n_docs) / (1 + df[tok])) + 1.0 for tok, _ in top],
                dtype=np.float32,
            )

        mat = np.zeros((len(docs), len(self.vocab)), dtype=np.float32)
        for row_idx, d in enumerate(docs):
            for tok in d:
                col_idx = self.vocab.get(tok)
                if col_idx is not None:
                    mat[row_idx, col_idx] += 1.0
        if self.idf is not None:
            mat *= self.idf
        norms = np.linalg.norm(mat, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return mat / norms

    def fit(
        self, texts: list[str], labels: list[str], epochs: int = 250, lr: float = 0.8
    ) -> None:
        """Train multinomial logistic regression with L2 regularization."""
        self.classes = sorted(set(labels))
        class_to_idx = {c: i for i, c in enumerate(self.classes)}
        y_idx = np.array([class_to_idx[y] for y in labels])

        X = self._featurize(texts, fit=True)
        n_samples, n_features = X.shape
        n_classes = len(self.classes)

        W = np.zeros((n_features, n_classes), dtype=np.float32)
        b = np.zeros(n_classes, dtype=np.float32)
        y_onehot = np.eye(n_classes, dtype=np.float32)[y_idx]

        reg = 1e-4
        for _ in range(epochs):
            logits = X @ W + b
            logits -= logits.max(axis=1, keepdims=True)
            probs = np.exp(logits)
            probs /= probs.sum(axis=1, keepdims=True)
            grad = (probs - y_onehot) / n_samples
            W -= lr * (X.T @ grad + reg * W)
            b -= lr * grad.sum(axis=0)

        self.weights = W
        self.bias = b

    def predict(self, text: str) -> tuple[str, float]:
        """Return (predicted_category, confidence) for a single text."""
        if self.weights is None or self.bias is None or not self.classes:
            raise RuntimeError("Classifier is not trained.")
        X = self._featurize([text], fit=False)
        logits = (X @ self.weights + self.bias)[0]
        logits -= logits.max()
        probs = np.exp(logits)
        probs /= probs.sum()
        idx = int(np.argmax(probs))
        return self.classes[idx], float(probs[idx])

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "max_features": self.max_features,
            "vocab": self.vocab,
            "idf": self.idf.tolist() if self.idf is not None else [],
            "classes": self.classes,
            "weights": self.weights.tolist() if self.weights is not None else [],
            "bias": self.bias.tolist() if self.bias is not None else [],
        }
        path.write_text(json.dumps(payload), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "MultilingualClassifier":
        data = json.loads(path.read_text(encoding="utf-8"))
        obj = cls(max_features=data["max_features"])
        obj.vocab = data["vocab"]
        obj.idf = np.array(data["idf"], dtype=np.float32)
        obj.classes = data["classes"]
        obj.weights = np.array(data["weights"], dtype=np.float32)
        obj.bias = np.array(data["bias"], dtype=np.float32)
        return obj
