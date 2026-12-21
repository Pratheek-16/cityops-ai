"""Workflow node 6: transparent rule-based priority scoring with reasons."""

from typing import Any

CATEGORY_BASE_SEVERITY: dict[str, int] = {
    "fire_emergency": 45,
    "electrical_power": 38,
    "water_sanitation": 30,
    "roads_transport": 22,
    "solid_waste": 15,
}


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

    # Hazard keyword boost for life-safety emergencies (e.g. gas leak, live wire)
    en_lower = (state.get("english_translation") or state.get("original_text", "")).lower()
    if any(k in en_lower for k in ("gas leak", "live electric wire", "spark", "burst")):
        score += 25
        reasons.append("Immediate life-safety / infrastructure hazard keyword: +25")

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

    if sla_age_hours >= 4.0:
        score += 10
        reasons.append(f"SLA age ({sla_age_hours:.1f}h >= 4h): +10")

    priority = score_to_priority(score)
    needs_human = bool(state.get("needs_human", False)) or (priority == "P1")

    audit = list(state.get("audit_log", []))
    audit.append(
        {
            "node": "prioritize",
            "priority": priority,
            "score": round(score, 2),
            "reasons_count": len(reasons),
        }
    )

    return {
        **state,
        "priority": priority,
        "priority_score": round(score, 2),
        "priority_reasons": reasons,
        "needs_human": needs_human,
        "audit_log": audit,
    }
