"""Pure-NumPy Gradient Boosted Trees for priority scoring (rules vs. ML comparison)."""

from dataclasses import dataclass
from typing import Any

import numpy as np


@dataclass
class _Stump:
    feature_idx: int
    threshold: float
    left_val: float
    right_val: float

    def predict_one(self, x: np.ndarray) -> float:
        return self.left_val if x[self.feature_idx] <= self.threshold else self.right_val


class PriorityGBM:
    """Lightweight Gradient Boosted Regressor mapping ticket features to priority score (0-100)."""

    def __init__(self, n_estimators: int = 25, learning_rate: float = 0.15) -> None:
        self.n_estimators = n_estimators
        self.learning_rate = learning_rate
        self.base_score: float = 40.0
        self.trees: list[_Stump] = []

    @staticmethod
    def extract_features(item: dict[str, Any]) -> np.ndarray:
        cat_map = {
            "fire_emergency": 4.0,
            "electrical_power": 3.5,
            "water_sanitation": 3.0,
            "roads_transport": 2.0,
            "solid_waste": 1.0,
        }
        return np.array(
            [
                cat_map.get(item.get("category", "roads_transport"), 2.0),
                float(item.get("report_count", 1)),
                float(item.get("sensitive_count", 0)),
                float(item.get("sensor_anomalies", 0)),
                1.0 if item.get("weather_alert") else 0.0,
                float(item.get("sla_age_hours", 0.0)),
            ],
            dtype=np.float32,
        )

    def fit(self, X: np.ndarray, y: np.ndarray) -> None:
        self.base_score = float(np.mean(y))
        preds = np.full(len(y), self.base_score, dtype=np.float32)
        self.trees = []

        for _ in range(self.n_estimators):
            residuals = y - preds
            best_stump: _Stump | None = None
            best_loss = float("inf")

            for f_idx in range(X.shape[1]):
                vals = np.unique(X[:, f_idx])
                for thresh in vals:
                    left_mask = X[:, f_idx] <= thresh
                    right_mask = ~left_mask
                    if not np.any(left_mask) or not np.any(right_mask):
                        continue
                    l_val = float(np.mean(residuals[left_mask]))
                    r_val = float(np.mean(residuals[right_mask]))
                    err = float(
                        np.sum((residuals[left_mask] - l_val) ** 2)
                        + np.sum((residuals[right_mask] - r_val) ** 2)
                    )
                    if err < best_loss:
                        best_loss = err
                        best_stump = _Stump(f_idx, float(thresh), l_val, r_val)

            if best_stump is None:
                break
            self.trees.append(best_stump)
            step = np.array([best_stump.predict_one(row) for row in X], dtype=np.float32)
            preds += self.learning_rate * step

    def predict_score(self, features: np.ndarray) -> float:
        score = self.base_score
        for tree in self.trees:
            score += self.learning_rate * tree.predict_one(features)
        return float(max(0.0, min(100.0, score)))

    def predict_priority(self, item: dict[str, Any]) -> tuple[str, float]:
        score = self.predict_score(self.extract_features(item))
        if score >= 70:
            return "P1", round(score, 2)
        if score >= 50:
            return "P2", round(score, 2)
        if score >= 30:
            return "P3", round(score, 2)
        return "P4", round(score, 2)
