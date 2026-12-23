"""Workflow node 3: cross-language geospatial deduplication and incident clustering."""

import math
import uuid
from datetime import UTC, datetime
from typing import Any

from services.common.embeddings import MultilingualEmbedder
from services.common.vector_store import VectorStore
from services.workflow.nodes.geo_enrich import haversine_meters

COLLECTION_COMPLAINTS = "complaints_embeddings"


def compute_dedupe_score(
    text_sim: float,
    distance_m: float,
    time_gap_hours: float,
    same_category: bool,
    radius_m: float = 500.0,
    window_hours: float = 48.0,
) -> float:
    """Weighted deduplication score combining text, space, time, and category."""
    spatial_sim = max(0.0, 1.0 - (distance_m / radius_m))
    time_sim = max(0.0, 1.0 - (time_gap_hours / window_hours))
    cat_sim = 1.0 if same_category else 0.0
    score = 0.45 * text_sim + 0.25 * spatial_sim + 0.15 * time_sim + 0.15 * cat_sim
    return round(min(1.0, max(0.0, score)), 4)


def dedupe_node(
    state: dict[str, Any],
    vector_store: VectorStore,
    embedder: MultilingualEmbedder | None = None,
    incidents_registry: dict[str, dict[str, Any]] | None = None,
    radius_m: float = 500.0,
    window_hours: float = 48.0,
    auto_merge_threshold: float = 0.78,
    gray_zone_threshold: float = 0.55,
) -> dict[str, Any]:
    """Search for cross-lingual duplicates; merge, flag gray zone, or create incident."""
    embedder = embedder or MultilingualEmbedder()
    registry = incidents_registry if incidents_registry is not None else {}
    audit = list(state.get("audit_log", []))

    text = state.get("masked_text") or state["original_text"]
    en_text = state.get("english_translation", "")
    vec = embedder.embed(text, secondary_en=en_text)

    lat = state["latitude"]
    lon = state["longitude"]
    cat = state.get("category", "unknown")
    reported_at_raw = state.get("reported_at")
    reported_at = (
        datetime.fromisoformat(reported_at_raw)
        if isinstance(reported_at_raw, str)
        else (reported_at_raw or datetime.now(UTC).replace(tzinfo=None))
    )
    reported_at_utc = (
        reported_at.astimezone(UTC)
        if reported_at.tzinfo is not None
        else reported_at.replace(tzinfo=UTC)
    )
    reported_at_epoch = float(reported_at_utc.timestamp())

    # R2 (C3): Filter candidates by geographic bbox + numeric epoch window in the vector store
    # BEFORE ranking by similarity, so far-away similar items never crowd out nearby duplicates.
    lat_delta = radius_m / 111_320.0
    cos_lat = max(0.1, abs(math.cos(math.radians(lat))))
    lon_delta = radius_m / (111_320.0 * cos_lat)
    window_seconds = window_hours * 3600.0
    search_filters: dict[str, Any] = {
        "latitude": {"gte": lat - lat_delta, "lte": lat + lat_delta},
        "longitude": {"gte": lon - lon_delta, "lte": lon + lon_delta},
        "reported_at_epoch": {
            "gte": reported_at_epoch - window_seconds,
            "lte": reported_at_epoch + window_seconds,
        },
    }

    candidates = vector_store.search(
        COLLECTION_COMPLAINTS,
        vec,
        limit=15,
        filters=search_filters,
    )
    # Query bbox-only (no time cap) for recurring historical incidents
    bbox_only_filters = {
        "latitude": search_filters["latitude"],
        "longitude": search_filters["longitude"],
    }
    history_candidates = vector_store.search(
        COLLECTION_COMPLAINTS,
        vec,
        limit=10,
        filters=bbox_only_filters,
    )
    best_match: dict[str, Any] | None = None
    best_score = 0.0
    related_history: list[str] = []

    for cand in history_candidates:
        p = cand["payload"]
        dist = haversine_meters(lat, lon, p["latitude"], p["longitude"])
        if dist > radius_m:
            continue
        cand_time = datetime.fromisoformat(p["reported_at"])
        gap_hours = abs((reported_at - cand_time).total_seconds()) / 3600.0
        if gap_hours > window_hours and cand["score"] >= 0.65:
            inc_id_hist = p["incident_id"]
            if inc_id_hist not in related_history:
                related_history.append(inc_id_hist)

    for cand in candidates:
        p = cand["payload"]
        dist = haversine_meters(lat, lon, p["latitude"], p["longitude"])
        if dist > radius_m:
            continue
        cand_time = datetime.fromisoformat(p["reported_at"])
        gap_hours = abs((reported_at - cand_time).total_seconds()) / 3600.0
        if gap_hours > window_hours:
            continue

        score = compute_dedupe_score(
            text_sim=cand["score"],
            distance_m=dist,
            time_gap_hours=gap_hours,
            same_category=(p.get("category") == cat),
            radius_m=radius_m,
            window_hours=window_hours,
        )
        if score > best_score:
            best_score = score
            best_match = {**p, "score": score, "distance_m": round(dist, 1)}

    duplicate_of: str | None = None
    pending_merge_of: str | None = None
    needs_human = bool(state.get("needs_human", False))
    decision = "new_incident"

    if best_match and best_score >= auto_merge_threshold:
        incident_id = best_match["incident_id"]
        duplicate_of = incident_id
        decision = "auto_merged"
        if incident_id in registry:
            registry[incident_id]["report_count"] += 1
            registry[incident_id]["ticket_ids"].append(state["ticket_id"])
    elif best_match and best_score >= gray_zone_threshold:
        # B9: Do NOT auto-merge gray-zone matches before a decision.
        # Hold the ticket in pending_merge state with its own incident_id candidate.
        pending_merge_of = best_match["incident_id"]
        incident_id = str(uuid.uuid4())
        needs_human = True
        decision = "gray_zone_pending_merge"
        registry[incident_id] = {
            "incident_id": incident_id,
            "title": en_text or text[:120],
            "category": cat,
            "ward_id": state.get("ward_id"),
            "latitude": lat,
            "longitude": lon,
            "report_count": 1,
            "ticket_ids": [state["ticket_id"]],
            "related_history": related_history,
            "pending_merge_of": pending_merge_of,
        }
    else:
        incident_id = str(uuid.uuid4())
        registry[incident_id] = {
            "incident_id": incident_id,
            "title": en_text or text[:120],
            "category": cat,
            "ward_id": state.get("ward_id"),
            "latitude": lat,
            "longitude": lon,
            "report_count": 1,
            "ticket_ids": [state["ticket_id"]],
            "related_history": related_history,
        }

    vector_store.upsert(
        COLLECTION_COMPLAINTS,
        point_id=state["ticket_id"],
        vector=vec,
        payload={
            "ticket_id": state["ticket_id"],
            "incident_id": incident_id,
            "category": cat,
            "language": state.get("detected_language", "unknown"),
            "latitude": lat,
            "longitude": lon,
            "reported_at": reported_at.isoformat(),
            "reported_at_epoch": reported_at_epoch,
        },
    )

    audit.append(
        {
            "node": "dedupe",
            "decision": decision,
            "incident_id": incident_id,
            "pending_merge_of": pending_merge_of,
            "best_score": best_score,
            "related_history_count": len(related_history),
        }
    )

    return {
        **state,
        "incident_id": incident_id,
        "duplicate_of": duplicate_of,
        "pending_merge_of": pending_merge_of,
        "related_history": related_history,
        "needs_human": needs_human,
        "audit_log": audit,
    }
