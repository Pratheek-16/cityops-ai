"""Unit tests for Phase 3: embeddings, geo_enrich, and cross-language deduplication."""

from services.common.embeddings import MultilingualEmbedder, cosine_similarity
from services.common.vector_store import VectorStore
from services.workflow.nodes.dedupe import dedupe_node
from services.workflow.nodes.geo_enrich import geo_enrich_node


def test_cross_lingual_embedding_similarity() -> None:
    emb = MultilingualEmbedder()
    v_en = emb.embed("Major water main burst near City General Hospital, road flooded.")
    v_te = emb.embed("సిటీ జనరల్ ఆసుపత్రి దగ్గర పెద్ద నీటి పైపు పగిలింది, రోడ్డంతా నీళ్లు నిలిచాయి.")
    v_other = emb.embed("Garbage bin overflowing outside Maddilapalem Municipal School.")

    assert cosine_similarity(v_en, v_te) > cosine_similarity(v_en, v_other)
    assert cosine_similarity(v_en, v_te) > 0.70


def test_geo_enrich_node() -> None:
    state = {"ticket_id": "T-1", "latitude": 17.3720, "longitude": 78.4630, "audit_log": []}
    places = [
        {"place_id": "SP01", "name": "City General Hospital", "place_type": "hospital", "latitude": 17.3725, "longitude": 78.4625},
        {"place_id": "SP99", "name": "Far School", "place_type": "school", "latitude": 17.5000, "longitude": 78.6000},
    ]
    sensors = [
        {"sensor_id": "WAT-1", "sensor_type": "water", "latitude": 17.3722, "longitude": 78.4628, "value": 8.0, "unit": "psi", "is_anomaly": True, "anomaly_reason": "Drop"}
    ]
    out = geo_enrich_node(state, sensitive_places=places, sensor_events=sensors)
    assert len(out["nearby_sensitive_places"]) == 1
    assert out["nearby_sensitive_places"][0]["place_id"] == "SP01"
    assert len(out["nearby_sensors"]) == 1
    assert out["nearby_sensors"][0]["is_anomaly"] is True


def test_cross_language_dedupe_merge_and_history() -> None:
    vs = VectorStore()
    emb = MultilingualEmbedder()
    registry = {}

    s1 = {
        "ticket_id": "T-EN",
        "original_text": "Major water main burst near City General Hospital, road flooded.",
        "masked_text": "Major water main burst near City General Hospital, road flooded.",
        "english_translation": "Major water main burst near City General Hospital, road flooded.",
        "detected_language": "en",
        "category": "water_sanitation",
        "latitude": 17.3720,
        "longitude": 78.4630,
        "reported_at": "2026-12-14T10:00:00",
        "audit_log": [],
    }
    out1 = dedupe_node(s1, vector_store=vs, embedder=emb, incidents_registry=registry)
    assert out1["duplicate_of"] is None

    s2 = {
        "ticket_id": "T-TE",
        "original_text": "సిటీ జనరల్ ఆసుపత్రి దగ్గర పెద్ద నీటి పైపు పగిలింది, రోడ్డంతా నీళ్లు నిలిచాయి.",
        "masked_text": "సిటీ జనరల్ ఆసుపత్రి దగ్గర పెద్ద నీటి పైపు పగిలింది, రోడ్డంతా నీళ్లు నిలిచాయి.",
        "english_translation": "Big water pipe burst near City General Hospital.",
        "detected_language": "te",
        "category": "water_sanitation",
        "latitude": 17.3722,
        "longitude": 78.4631,
        "reported_at": "2026-12-14T10:30:00",
        "audit_log": [],
    }
    out2 = dedupe_node(s2, vector_store=vs, embedder=emb, incidents_registry=registry)
    assert out2["duplicate_of"] == out1["incident_id"]
    assert registry[out1["incident_id"]]["report_count"] == 2

    # 10 days later -> should NOT merge, should link to related_history
    s3 = {
        **s1,
        "ticket_id": "T-OLD",
        "reported_at": "2026-12-25T10:00:00",
    }
    out3 = dedupe_node(s3, vector_store=vs, embedder=emb, incidents_registry=registry)
    assert out3["duplicate_of"] is None
    assert out1["incident_id"] in out3["related_history"]
