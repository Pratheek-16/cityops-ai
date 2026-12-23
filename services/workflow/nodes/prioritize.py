"""Workflow node 6: transparent rule-based priority scoring with reasons."""

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

CATEGORY_BASE_SEVERITY: dict[str, int] = {
    "fire_emergency": 45,
    "electrical_power": 38,
    "water_sanitation": 30,
    "roads_transport": 22,
    "solid_waste": 15,
}

PRIORITY_RANK: dict[str, int] = {"P1": 4, "P2": 3, "P3": 2, "P4": 1}

_HAZARD_CONFIG_PATH = Path(__file__).resolve().parents[3] / "config" / "hazards.yaml"


@lru_cache(maxsize=1)
def load_hazard_lexicon(path: str | None = None) -> tuple[float, list[dict[str, Any]]]:
    """Load configurable multilingual hazard terms and weights from YAML."""
    target = Path(path) if path else _HAZARD_CONFIG_PATH
    if not target.exists():
        return 35.0, []
    data = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    max_boost = float(data.get("max_total_boost", 35.0))
    groups = list(data.get("terms", []))
    return max_boost, groups


def _term_matches(term: str, text_lower: str) -> bool:
    """Match Latin terms on word boundaries and Indic phrases directly."""
    t = term.strip().lower()
    if not t:
        return False
    if all(ord(ch) < 128 for ch in t):
        return re.search(rf"(?<!\w){re.escape(t)}(?!\w)", text_lower) is not None
    return t in text_lower


def compute_hazard_boost(original_text: str, english_translation: str = "") -> tuple[float, list[str]]:
    """Compute capped multilingual hazard boost checking both original and translated text."""
    max_boost, groups = load_hazard_lexicon()
    orig_lower = (original_text or "").lower()
    en_lower = (english_translation or "").lower()
    combined = f"{orig_lower} {en_lower}"

    total = 0.0
    matched_groups: list[str] = []
    for entry in groups:
        weight = float(entry.get("weight", 0.0))
        all_terms: list[str] = []
        for lang_key in ("en", "te", "hi", "mixed"):
            all_terms.extend(entry.get(lang_key, []))
        if any(_term_matches(t, combined) for t in all_terms):
            matched_groups.append(str(entry.get("group", "hazard")))
            total += weight

    capped = min(max_boost, total)
    return capped, matched_groups


def score_to_priority(score: float) -> str:
    if score >= 70:
        return "P1"
    if score >= 50:
        return "P2"
    if score >= 30:
        return "P3"
    return "P4"


def prioritize_node(
    state: dict[str, Any],
    report_count: int | None = None,
    weather_alert: bool = False,
    sla_age_hours: float = 0.0,
) -> dict[str, Any]:
    """Compute transparent priority (P1-P4) and human-readable priority_reasons."""
    cat = state.get("category", "roads_transport")
    base = CATEGORY_BASE_SEVERITY.get(cat, 20)
    reasons = [f"Category base severity ({cat}): +{base}"]
    score = float(base)

    # Multilingual hazard boost checked against BOTH original_text and english_translation
    hazard_boost, matched_groups = compute_hazard_boost(
        state.get("original_text", ""),
        state.get("english_translation", ""),
    )
    if hazard_boost > 0:
        score += hazard_boost
        labels = ", ".join(matched_groups)
        reasons.append(f"Hazard lexicon match ({labels}): +{hazard_boost:.0f}")

    reps = report_count if report_count is not None else int(state.get("report_count", 1))
    if reps > 1:
        dup_boost = min(20, (reps - 1) * 5)
        score += dup_boost
        reasons.append(f"Corroborated by {reps} duplicate reports: +{dup_boost}")

    sensitive = state.get("nearby_sensitive_places", [])
    if sensitive:
        score += 15
        names = ", ".join(p["name"] for p in sensitive[:2])
        reasons.append(f"Near sensitive place(s) ({names}): +15")

    anomalies = [s for s in state.get("nearby_sensors", []) if s.get("is_anomaly")]
    if anomalies:
        score += 15
        reasons.append(f"Corroborated by {len(anomalies)} sensor anomaly(s): +15")

    if weather_alert or state.get("weather_alert"):
        score += 10
        reasons.append("Active storm/weather alert: +10")

    effective_sla_age = sla_age_hours or float(state.get("sla_age_hours", 0.0))
    if effective_sla_age >= 4.0:
        score += 10
        reasons.append(f"SLA age ({effective_sla_age:.1f}h >= 4h): +10")

    priority = score_to_priority(score)

    # B10: never silently decrease an existing incident priority
    existing_priority = state.get("existing_priority")
    if existing_priority and PRIORITY_RANK.get(existing_priority, 0) > PRIORITY_RANK.get(priority, 0):
        priority = existing_priority
        reasons.append(f"Retained higher existing priority ({existing_priority})")

    # Append reasons rather than overwriting previous ones if present
    prev_reasons = list(state.get("priority_reasons", []))
    merged_reasons = list(dict.fromkeys([*prev_reasons, *reasons]))

    # R1 (B8): Do NOT set needs_human=True unconditionally for P1 here.
    # human_review.should_interrupt() decides whether to interrupt so plain
    # duplicates of an existing P1 incident do not flood the review queue.
    needs_human = bool(state.get("needs_human", False))

    audit = list(state.get("audit_log", []))
    audit.append(
        {
            "node": "prioritize",
            "priority": priority,
            "score": round(score, 2),
            "reasons_count": len(merged_reasons),
        }
    )

    return {
        **state,
        "priority": priority,
        "priority_score": round(score, 2),
        "priority_reasons": merged_reasons,
        "needs_human": needs_human,
        "audit_log": audit,
    }
