"""Regression tests reproducing Phase 2 logic bugs (B1-B20) before fixing them."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from services.common.database import get_engine, get_session_factory
from services.common.llm import _INJECTION_PATTERNS, _KEYWORD_RULES, LLMAdapter
from services.common.models import Briefing
from services.normalizer.pii import mask_pii
from services.workflow.nodes.prioritize import prioritize_node
from services.workflow.nodes.retrieve_policy import (
    HybridPolicyRetriever,
    retrieve_policy_node,
)
from tests.fakes import HashTestEmbedder, InMemoryVectorStore


def test_b1_building_on_fire_people_trapped_scores_p1() -> None:
    state = {
        "category": "fire_emergency",
        "original_text": "Building on fire, people trapped inside!",
        "english_translation": "Building on fire, people trapped inside!",
        "audit_log": [],
    }
    out = prioritize_node(state)
    assert out["priority"] == "P1"


@pytest.mark.parametrize(
    "lang,text",
    [
        ("en", "Building on fire, people trapped inside!"),
        ("te", "భవనంలో మంటలు చెలరేగాయి, ప్రజలు చిక్కుకున్నారు!"),
        ("hi", "इमारत में आग लगी है, लोग फंसे हुए हैं!"),
        ("mixed", "Building lo fire undi, people trapped ayyaru!"),
    ],
)
def test_b2_priority_consistent_across_languages(lang: str, text: str) -> None:
    state = {
        "category": "fire_emergency",
        "detected_language": lang,
        "original_text": text,
        "english_translation": "",  # Must NOT depend on English translation succeeding
        "audit_log": [],
    }
    out = prioritize_node(state)
    assert out["priority"] == "P1"


def test_b3_pipe_leaking_near_house_is_water_not_fire() -> None:
    cat, conf = LLMAdapter.rule_fallback("pipe leaking near my house")
    assert cat == "water_sanitation"
    assert conf > 0.0


def test_b4_no_mixed_telugu_and_devanagari_in_llm_literals() -> None:
    def has_mixed_scripts(s: str) -> bool:
        has_te = any("\u0c00" <= ch <= "\u0c7f" for ch in s)
        has_hi = any("\u0900" <= ch <= "\u097f" for ch in s)
        return has_te and has_hi

    for pat in _INJECTION_PATTERNS:
        assert not has_mixed_scripts(pat.pattern), f"Mixed script in regex: {pat.pattern}"
    for cat, kws in _KEYWORD_RULES.items():
        for kw in kws:
            assert not has_mixed_scripts(kw), f"Mixed script in {cat} keyword: {kw}"


def test_b5_pii_masking_negatives_and_indian_phones() -> None:
    assert "urgent" in mask_pii("This is urgent, please fix the road.")
    assert "worried" in mask_pii("I am worried about the power line.")
    assert "[PHONE]" in mask_pii("Call me on +91 98765 43210")
    assert "[PHONE]" in mask_pii("Landline 040-2345-6789 not reachable")
    assert "[PHONE]" in mask_pii("My mobile 98765 43210")
    assert "[NAME]" in mask_pii("My name is Ravi Kumar")


def test_b11_retrieve_policy_flags_category_disagreement() -> None:
    embedder = HashTestEmbedder()
    retriever = HybridPolicyRetriever.from_json(
        Path("data/policies/policies.json"),
        vector_store=InMemoryVectorStore(),
        embedder=embedder,
    )
    # Deliberately wrong classifier category: solid_waste for a clear gas leak complaint
    state = {
        "ticket_id": "T-DISAGREE",
        "original_text": "Strong gas leak smell near market!",
        "masked_text": "Strong gas leak smell near market!",
        "english_translation": "Strong gas leak smell near market!",
        "category": "solid_waste",
        "audit_log": [],
    }
    out = retrieve_policy_node(state, retriever=retriever)
    assert out["policy_evidence"]
    assert out["policy_evidence"][0]["department"] == "fire_emergency"
    assert out.get("needs_human") is True


def test_b16_engine_and_session_factory_reused(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'reuse.db'}"
    e1 = get_engine(db_url)
    e2 = get_engine(db_url)
    assert e1 is e2


def test_b19_briefing_missing_path_returns_404(tmp_path: Path) -> None:
    import asyncio

    import httpx

    from tests.fakes import build_test_app

    db_url = f"sqlite:///{tmp_path / 'b19.db'}"
    app, _ = build_test_app(
        database_url=db_url,
        seed_data_dir=tmp_path / "seed-b19",
    )
    with get_session_factory(db_url)() as s:
        s.add(
            Briefing(
                briefing_date="2026-12-20",
                summary_markdown="# Test",
                html_path=None,
                pdf_path=None,
                fact_check_passed=True,
                metrics_snapshot={},
                created_at=datetime.now(UTC).replace(tzinfo=None) - timedelta(hours=1),
            )
        )
        s.commit()

    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            tok = (
                await client.post(
                    "/auth/login",
                    json={"email": "viewer@cityops.local", "password": "viewer-dev-password"},
                )
            ).json()["access_token"]
            resp = await client.get(
                "/briefings/2026-12-20/download?fmt=html",
                headers={"Authorization": f"Bearer {tok}"},
            )
            assert resp.status_code == 404

    asyncio.run(_run())


def test_b8_duplicate_p1_reports_do_not_flood_review_queue() -> None:
    from services.workflow.nodes.human_review import should_interrupt

    # First P1 report interrupts for review
    assert should_interrupt({"priority": "P1", "duplicate_of": None, "category_confidence": 0.95}) is True
    # Subsequent duplicate P1 reports with no escalation must NOT create new review tasks
    assert (
        should_interrupt(
            {
                "priority": "P1",
                "duplicate_of": "inc-123",
                "priority_escalated": False,
                "category_confidence": 0.95,
            }
        )
        is False
    )
    # Escalation on a duplicate SHOULD interrupt
    assert (
        should_interrupt(
            {
                "priority": "P1",
                "duplicate_of": "inc-123",
                "priority_escalated": True,
                "category_confidence": 0.95,
            }
        )
        is True
    )


def test_b9_gray_zone_dedupe_holds_pending_merge() -> None:
    from services.workflow.nodes.dedupe import dedupe_node

    embedder = HashTestEmbedder()
    store = InMemoryVectorStore()
    registry: dict = {}

    first = dedupe_node(
        {
            "ticket_id": "t-1",
            "original_text": "Large pothole blocking lane near school gate",
            "english_translation": "Large pothole blocking lane near school gate",
            "category": "roads_transport",
            "latitude": 17.4000,
            "longitude": 78.4800,
            "reported_at": datetime.now(UTC).isoformat(),
            "audit_log": [],
        },
        vector_store=store,
        embedder=embedder,
        incidents_registry=registry,
    )
    # Same location, different phrasing in gray zone -> force gray zone via threshold
    second = dedupe_node(
        {
            "ticket_id": "t-2",
            "original_text": "Road surface damaged near school entrance",
            "english_translation": "Road surface damaged near school entrance",
            "category": "roads_transport",
            "latitude": 17.4001,
            "longitude": 78.4801,
            "reported_at": datetime.now(UTC).isoformat(),
            "audit_log": [],
        },
        vector_store=store,
        embedder=embedder,
        incidents_registry=registry,
        auto_merge_threshold=0.99,
        gray_zone_threshold=0.10,
    )
    assert second["duplicate_of"] is None
    assert second["pending_merge_of"] == first["incident_id"]
    assert second["needs_human"] is True
    assert registry[first["incident_id"]]["report_count"] == 1


def test_b10_priority_never_decreases_and_reasons_append() -> None:
    out = prioritize_node(
        {
            "category": "solid_waste",
            "original_text": "Small litter pile on street",
            "english_translation": "Small litter pile on street",
            "existing_priority": "P1",
            "priority_reasons": ["Earlier gas leak report"],
            "audit_log": [],
        },
    )
    assert out["priority"] == "P1"
    assert "Earlier gas leak report" in out["priority_reasons"]


def test_b12_retry_changes_retrieval_strategy() -> None:
    embedder = HashTestEmbedder()
    retriever = HybridPolicyRetriever.from_json(
        Path("data/policies/policies.json"),
        vector_store=InMemoryVectorStore(),
        embedder=embedder,
    )
    out0 = retrieve_policy_node(
        {"original_text": "water pipe leak", "category": "water_sanitation", "retry_count": 0, "audit_log": []},
        retriever=retriever,
    )
    out1 = retrieve_policy_node(
        {"original_text": "water pipe leak", "category": "water_sanitation", "retry_count": 1, "audit_log": []},
        retriever=retriever,
    )
    assert out0["audit_log"][-1]["mode"] == "hybrid_reranked"
    assert out1["audit_log"][-1]["mode"] == "vector_only"
    assert out1["audit_log"][-1]["top_k"] > out0["audit_log"][-1]["top_k"]


def test_b14_geo_enrich_filters_stale_sensors_and_keeps_latest() -> None:
    from services.workflow.nodes.geo_enrich import geo_enrich_node

    now = datetime.now(UTC)
    sensors = [
        {
            "sensor_id": "S-1",
            "sensor_type": "water_pressure",
            "latitude": 17.4000,
            "longitude": 78.4800,
            "value": 1.0,
            "unit": "bar",
            "is_anomaly": True,
            "recorded_at": (now - timedelta(hours=3)).isoformat(),  # stale
        },
        {
            "sensor_id": "S-2",
            "sensor_type": "water_pressure",
            "latitude": 17.4000,
            "longitude": 78.4800,
            "value": 2.0,
            "unit": "bar",
            "is_anomaly": True,
            "recorded_at": (now - timedelta(minutes=30)).isoformat(),  # older recent
        },
        {
            "sensor_id": "S-2",
            "sensor_type": "water_pressure",
            "latitude": 17.4000,
            "longitude": 78.4800,
            "value": 4.2,
            "unit": "bar",
            "is_anomaly": False,
            "recorded_at": (now - timedelta(minutes=5)).isoformat(),  # latest recent
        },
    ]
    out = geo_enrich_node(
        {"latitude": 17.4000, "longitude": 78.4800, "audit_log": []},
        sensor_events=sensors,
    )
    assert len(out["nearby_sensors"]) == 1
    assert out["nearby_sensors"][0]["sensor_id"] == "S-2"
    assert out["nearby_sensors"][0]["value"] == 4.2


def test_b18_b6_b7_api_validation_and_rejection(tmp_path: Path) -> None:
    import asyncio

    import httpx

    from tests.fakes import build_test_app

    app, broker = build_test_app(
        database_url=f"sqlite:///{tmp_path / 'b18.db'}",
        seed_data_dir=tmp_path / "seed-b18",
    )

    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            op_tok = (
                await client.post(
                    "/auth/login",
                    json={"email": "operator@cityops.local", "password": "operator-dev-password"},
                )
            ).json()["access_token"]
            op_headers = {"Authorization": f"Bearer {op_tok}"}

            # B18: malformed bbox -> 400 (not 500)
            bad = await client.get("/incidents?bbox=not,a,valid,box", headers=op_headers)
            assert bad.status_code == 400
            inv = await client.get("/incidents?bbox=78.60,17.50,78.40,17.30", headers=op_headers)
            assert inv.status_code == 400

            await client.post(
                "/complaints",
                json={
                    "text": "Strong gas leak smell near Madhapur market!",
                    "latitude": 17.3730,
                    "longitude": 78.5365,
                },
            )
            queued = broker.consume("complaints.raw")
            proc = await client.post(
                "/internal/complaints/process",
                json={**queued[0]["complaint"], "ingestion_id": queued[0]["message_id"]},
                headers={"X-CityOps-Worker-Token": "test-worker-token"},
            )
            body = proc.json()
            ticket_id = body["ticket_id"]
            incident_id = body["incident_id"]

            # B6: invalid decision -> 422
            bad_dec = await client.post(
                f"/reviews/{ticket_id}/decision",
                json={"decision": "maybe"},
                headers=op_headers,
            )
            assert bad_dec.status_code == 422

            # B7: reject ticket does NOT resolve parent incident
            rej = await client.post(
                f"/reviews/{ticket_id}/decision",
                json={"decision": "rejected"},
                headers=op_headers,
            )
            assert rej.status_code == 200
            assert rej.json()["status"] == "rejected"
            inc_detail = (await client.get(f"/incidents/{incident_id}", headers=op_headers)).json()
            assert inc_detail["status"] != "resolved"

            # B6: double decision returns 409
            dup = await client.post(
                f"/reviews/{ticket_id}/decision",
                json={"decision": "approved"},
                headers=op_headers,
            )
            assert dup.status_code == 409

    asyncio.run(_run())


def test_b20_compute_sla_due_at_varies_by_priority() -> None:
    from services.api.main import compute_sla_due_at

    base = datetime(2026, 12, 20, 12, 0, 0)
    p1 = compute_sla_due_at("P1", base)
    p2 = compute_sla_due_at("P2", base)
    p3 = compute_sla_due_at("P3", base)
    p4 = compute_sla_due_at("P4", base)
    assert p1 < p2 < p3 < p4
