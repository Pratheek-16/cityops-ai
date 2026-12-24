"""End-to-end regression tests for Round-2 Phase 1 (R1-R7).

Every test drives the real FastAPI app and LangGraph workflow graph via
``/complaints`` and ``/internal/complaints/process`` using the injected
test fakes from ``tests/fakes.py``, and asserts persisted DB state.
"""

import asyncio
from pathlib import Path
from typing import Any

import httpx

from services.common.database import get_session_factory
from services.common.models import Incident, Ticket
from tests.fakes import build_test_app

WORKER_HEADERS = {"X-CityOps-Worker-Token": "test-worker-token"}


async def _login(client: httpx.AsyncClient, email: str, password: str) -> dict[str, str]:
    resp = await client.post("/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


async def _submit_and_process(
    client: httpx.AsyncClient,
    broker: Any,
    payload: dict[str, Any],
) -> dict[str, Any]:
    queued_resp = await client.post("/complaints", json=payload)
    assert queued_resp.status_code == 202, queued_resp.text
    messages = broker.consume("complaints.raw")
    assert messages, "Expected message on complaints.raw"
    msg = messages[-1]
    worker_payload = {**msg["complaint"], "ingestion_id": msg["message_id"]}
    proc = await client.post(
        "/internal/complaints/process",
        json=worker_payload,
        headers=WORKER_HEADERS,
    )
    assert proc.status_code == 200, proc.text
    return proc.json()


def test_r1_p1_with_50_duplicates_creates_only_one_review(tmp_path: Path) -> None:
    """R1 (B8): 1 P1 + 50 near-identical duplicates -> 1 review, report_count == 51."""
    db_url = f"sqlite:///{tmp_path / 'r1.db'}"
    app, broker = build_test_app(database_url=db_url, seed_data_dir=tmp_path / "seed-r1")

    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            op_headers = await _login(client, "operator@cityops.local", "operator-dev-password")

            before_reviews = await client.get("/reviews", headers=op_headers)
            assert before_reviews.status_code == 200
            before_ids = {item["ticket_id"] for item in before_reviews.json()}

            base_text = "Building on fire near Gajuwaka bus stand, people trapped"
            first = await _submit_and_process(
                client,
                broker,
                {
                    "text": base_text,
                    "latitude": 17.6920,
                    "longitude": 83.2200,
                    "external_id": "R1-0",
                },
            )
            assert first["priority"] == "P1"
            assert first["interrupted"] is True
            incident_id = first["incident_id"]

            for i in range(1, 51):
                dup = await _submit_and_process(
                    client,
                    broker,
                    {
                        "text": f"{base_text}! report {i}",
                        "latitude": 17.6920 + (i % 3) * 0.0001,
                        "longitude": 83.2200 + (i % 3) * 0.0001,
                        "external_id": f"R1-{i}",
                    },
                )
                assert dup["incident_id"] == incident_id

            reviews = await client.get("/reviews", headers=op_headers)
            assert reviews.status_code == 200
            new_reviews = [
                item for item in reviews.json() if item["ticket_id"] not in before_ids
            ]
            assert len(new_reviews) == 1, f"Expected 1 new review, got {len(new_reviews)}"

            with get_session_factory(db_url)() as db:
                inc = db.get(Incident, incident_id)
                assert inc is not None
                assert inc.report_count == 51
                review_tickets = (
                    db.query(Ticket)
                    .filter(Ticket.incident_id == incident_id, Ticket.needs_human.is_(True))
                    .all()
                )
                assert len(review_tickets) == 1, (
                    f"Expected 1 needs_human ticket in DB, got {len(review_tickets)}"
                )

    asyncio.run(_run())


def test_r1_duplicate_that_escalates_priority_creates_review(tmp_path: Path) -> None:
    """R1 (B8): a duplicate that escalates an incident P3 -> P1 must create a review."""
    db_url = f"sqlite:///{tmp_path / 'r1_esc.db'}"
    app, broker = build_test_app(database_url=db_url, seed_data_dir=tmp_path / "seed-r1-esc")

    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            op_headers = await _login(client, "operator@cityops.local", "operator-dev-password")

            # Initial low-severity report (no hazard keywords -> P3/P4)
            first = await _submit_and_process(
                client,
                broker,
                {
                    "text": "Small water pipe leak near park lane",
                    "latitude": 17.7100,
                    "longitude": 83.2500,
                    "external_id": "R1-ESC-0",
                },
            )
            assert first["priority"] != "P1"
            incident_id = first["incident_id"]

            # Follow-up duplicate at same spot reporting escalated hazard -> P1
            escalated = await _submit_and_process(
                client,
                broker,
                {
                    "text": "Small water pipe leak near park lane now flooded and building on fire, people trapped",
                    "latitude": 17.7100,
                    "longitude": 83.2500,
                    "external_id": "R1-ESC-1",
                },
            )
            assert escalated["priority"] == "P1"
            assert escalated["interrupted"] is True

            with get_session_factory(db_url)() as db:
                inc = db.get(Incident, incident_id)
                assert inc is not None
                assert inc.priority == "P1"
                review_tickets = (
                    db.query(Ticket)
                    .filter(Ticket.incident_id == incident_id, Ticket.needs_human.is_(True))
                    .all()
                )
                assert len(review_tickets) >= 1

            reviews = await client.get("/reviews", headers=op_headers)
            assert reviews.status_code == 200
            assert len(reviews.json()) >= 1

    asyncio.run(_run())


def test_r2_dedupe_finds_nearby_duplicate_past_30_far_complaints() -> None:
    """R2 (C3): 30 similar complaints >2km away must NOT hide a real duplicate 100m away."""
    from datetime import UTC, datetime

    from services.workflow.nodes.dedupe import dedupe_node
    from tests.fakes import HashTestEmbedder, InMemoryVectorStore

    embedder = HashTestEmbedder()
    store = InMemoryVectorStore()
    now_iso = datetime.now(UTC).isoformat()

    # Insert the real duplicate 100m away first
    target = dedupe_node(
        {
            "ticket_id": "R2-NEAR",
            "original_text": "Major water main burst flooding the road near central market",
            "english_translation": "Major water main burst flooding the road near central market",
            "category": "water_sanitation",
            "latitude": 17.7000,
            "longitude": 83.3000,
            "reported_at": now_iso,
            "audit_log": [],
        },
        vector_store=store,
        embedder=embedder,
    )
    # Insert 30 even more similar complaints >2.5km away
    for i in range(30):
        dedupe_node(
            {
                "ticket_id": f"R2-FAR-{i}",
                "original_text": "Major water main burst flooding the road near central market gate",
                "english_translation": "Major water main burst flooding the road near central market gate",
                "category": "water_sanitation",
                "latitude": 17.7300 + i * 0.002,
                "longitude": 83.3300 + i * 0.002,
                "reported_at": now_iso,
                "audit_log": [],
            },
            vector_store=store,
            embedder=embedder,
        )
    # Query at 100m from R2-NEAR -> must find target despite 30 closer-text far items
    match = dedupe_node(
        {
            "ticket_id": "R2-QUERY",
            "original_text": "Major water main burst flooding the road near central market gate",
            "english_translation": "Major water main burst flooding the road near central market gate",
            "category": "water_sanitation",
            "latitude": 17.7008,
            "longitude": 83.3002,
            "reported_at": now_iso,
            "audit_log": [],
        },
        vector_store=store,
        embedder=embedder,
    )
    assert match["duplicate_of"] == target["incident_id"]


def test_r2_qdrant_filter_uses_numeric_epoch_and_bbox() -> None:
    """R2 (C3): Qdrant filter must use numeric reported_at_epoch and lat/lon ranges."""
    from unittest.mock import MagicMock

    from services.common.vector_store import QdrantVectorStore

    assert QdrantVectorStore._PAYLOAD_INDEXES.get("reported_at_epoch") in ("float", "integer")
    mock_client = MagicMock()
    mock_client.collection_exists.return_value = True
    mock_client.query_points.return_value = MagicMock(points=[])
    vs = QdrantVectorStore(vector_size=4, client=mock_client)
    vs.search(
        "complaints_embeddings",
        [0.1, 0.2, 0.3, 0.4],
        limit=15,
        filters={
            "latitude": {"gte": 17.69, "lte": 17.71},
            "longitude": {"gte": 83.29, "lte": 83.31},
            "reported_at_epoch": {"gte": 1000.0, "lte": 2000.0},
        },
    )
    mock_client.query_points.assert_called_once()
    qfilter = mock_client.query_points.call_args.kwargs["query_filter"]
    keys = {cond.key for cond in qfilter.must}
    assert {"latitude", "longitude", "reported_at_epoch"} <= keys


def test_r3_live_sensor_window_not_frozen_at_startup(tmp_path: Path) -> None:
    """R3 (B14): 3h-old anomaly must NOT boost priority; post-startup 10m anomaly MUST."""
    from datetime import UTC, datetime, timedelta

    from services.common.models import SensorEvent

    db_url = f"sqlite:///{tmp_path / 'r3.db'}"
    app, broker = build_test_app(database_url=db_url, seed_data_dir=tmp_path / "seed-r3")
    now = datetime.now(UTC).replace(tzinfo=None)

    # Insert a 3-hour-old water anomaly BEFORE processing ticket 1
    with get_session_factory(db_url)() as db:
        db.add(
            SensorEvent(
                sensor_id="R3-OLD",
                sensor_type="water",
                ward_id="W01",
                latitude=17.7500,
                longitude=83.2800,
                metric_name="pressure_bar",
                value=0.5,
                unit="bar",
                is_anomaly=True,
                anomaly_reason="old pressure drop",
                recorded_at=now - timedelta(hours=3),
            )
        )
        db.commit()

    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            t1 = await _submit_and_process(
                client,
                broker,
                {
                    "text": "Small water pipe drip on side lane",
                    "latitude": 17.7500,
                    "longitude": 83.2800,
                    "external_id": "R3-T1",
                },
            )
            with get_session_factory(db_url)() as db:
                inc1 = db.get(Incident, t1["incident_id"])
                assert inc1 is not None
                assert not any("sensor anomaly" in r.lower() for r in (inc1.priority_reasons or []))

            # Insert a 10-minute-old anomaly AFTER app startup
            with get_session_factory(db_url)() as db:
                db.add(
                    SensorEvent(
                        sensor_id="R3-NEW",
                        sensor_type="water",
                        ward_id="W01",
                        latitude=17.7600,
                        longitude=83.2900,
                        metric_name="pressure_bar",
                        value=0.4,
                        unit="bar",
                        is_anomaly=True,
                        anomaly_reason="active pressure drop",
                        recorded_at=now - timedelta(minutes=10),
                    )
                )
                db.commit()

            t2 = await _submit_and_process(
                client,
                broker,
                {
                    "text": "Minor drainage block near corner shop",
                    "latitude": 17.7600,
                    "longitude": 83.2900,
                    "external_id": "R3-T2",
                },
            )
            with get_session_factory(db_url)() as db:
                inc2 = db.get(Incident, t2["incident_id"])
                assert inc2 is not None
                assert any("sensor anomaly" in r.lower() for r in (inc2.priority_reasons or []))

    asyncio.run(_run())


def test_r4_reviews_no_raw_state_pii_leak_and_dept_scoped(tmp_path: Path) -> None:
    """R4 (S5/S6): /reviews must never leak raw state, PII to non-admin/op, or other depts."""
    db_url = f"sqlite:///{tmp_path / 'r4.db'}"
    app, broker = build_test_app(database_url=db_url, seed_data_dir=tmp_path / "seed-r4")

    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            admin_h = await _login(client, "admin@cityops.local", "admin-dev-password")
            officer_h = await _login(client, "officer@cityops.local", "officer-dev-password")
            viewer_h = await _login(client, "viewer@cityops.local", "viewer-dev-password")

            # Create a fire_emergency P1 review containing a phone number
            proc = await _submit_and_process(
                client,
                broker,
                {
                    "text": "Strong gas leak near market! Call me at +91 98765 43210",
                    "latitude": 17.7340,
                    "longitude": 83.3070,
                    "external_id": "R4-GAS",
                },
            )
            assert proc["department"] == "fire_emergency"
            tid = proc["ticket_id"]

            # Viewer cannot list reviews
            assert (await client.get("/reviews", headers=viewer_h)).status_code == 403

            # Admin sees explicit model without raw checkpoint keys
            admin_reviews = (await client.get("/reviews", headers=admin_h)).json()
            item = next(r for r in admin_reviews if r["ticket_id"] == tid)
            for forbidden_key in ("audit_log", "policy_evidence", "nearby_sensors", "nearby_sensitive_places"):
                assert forbidden_key not in item, f"Leaked raw state key: {forbidden_key}"
            assert "98765 43210" in item.get("original_text", "")

            # water_sanitation officer MUST NOT see fire_emergency review
            officer_reviews = (await client.get("/reviews", headers=officer_h)).json()
            assert all(r["ticket_id"] != tid for r in officer_reviews)
            # And officer never sees raw phone number in any returned review
            for r in officer_reviews:
                assert "original_text" not in r

    asyncio.run(_run())


def test_r6_r7_restart_preserves_incident_and_double_decision_returns_409(tmp_path: Path) -> None:
    """R6/R7: rebuilt app reuses DB for duplicates; concurrent decisions yield one 200 and one 409."""
    from langgraph.checkpoint.memory import InMemorySaver

    from services.api.main import create_app
    from tests.fakes import (
        AllowAllRateLimiter,
        HashTestEmbedder,
        InMemoryAsyncRedis,
        InMemoryBroker,
        InMemoryVectorStore,
        NoopDistributedLock,
    )

    db_url = f"sqlite:///{tmp_path / 'r6.db'}"
    shared_vs = InMemoryVectorStore()
    shared_embedder = HashTestEmbedder()
    shared_cp = InMemorySaver()
    shared_broker = InMemoryBroker()

    # Bootstrap schema/seed via build_test_app first
    build_test_app(database_url=db_url, seed_data_dir=tmp_path / "seed-r6")
    # Rebuild a brand-new app against the same DB + fresh workflow object (simulated restart)
    app_a = create_app(
        database_url=db_url,
        vector_store=shared_vs,
        embedder=shared_embedder,
        broker=shared_broker,
        checkpointer=shared_cp,
        redis_async_client=InMemoryAsyncRedis(),
        rate_limiter=AllowAllRateLimiter(),
        distributed_lock=NoopDistributedLock(),
        test_mode=True,
        briefing_output_dir=tmp_path / "briefings",
    )

    async def _run() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app_a), base_url="http://test"
        ) as c1:
            op_h = await _login(c1, "operator@cityops.local", "operator-dev-password")
            first = await _submit_and_process(
                c1,
                shared_broker,
                {
                    "text": "Gas leak near MVP market urgent help needed",
                    "latitude": 17.7340,
                    "longitude": 83.3070,
                    "external_id": "R6-0",
                },
            )
            inc_id = first["incident_id"]
            tid = first["ticket_id"]

            # R7: two concurrent decisions on the same ticket -> exactly one 200 and one 409
            r_a, r_b = await asyncio.gather(
                c1.post(f"/reviews/{tid}/decision", json={"decision": "approved"}, headers=op_h),
                c1.post(f"/reviews/{tid}/decision", json={"decision": "approved"}, headers=op_h),
            )
            assert sorted([r_a.status_code, r_b.status_code]) == [200, 409]

        # Simulated restart: brand new app_b sharing DB, vector store, checkpointer
        app_b = create_app(
            database_url=db_url,
            vector_store=shared_vs,
            embedder=shared_embedder,
            broker=shared_broker,
            checkpointer=shared_cp,
            redis_async_client=InMemoryAsyncRedis(),
            rate_limiter=AllowAllRateLimiter(),
            distributed_lock=NoopDistributedLock(),
            test_mode=True,
            briefing_output_dir=tmp_path / "briefings",
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app_b), base_url="http://test"
        ) as c2:
            dup = await _submit_and_process(
                c2,
                shared_broker,
                {
                    "text": "Gas leak near MVP market urgent help needed again",
                    "latitude": 17.7341,
                    "longitude": 83.3071,
                    "external_id": "R6-1",
                },
            )
            assert dup["incident_id"] == inc_id
            assert dup["department"] == first["department"]
            with get_session_factory(db_url)() as db:
                inc = db.get(Incident, inc_id)
                assert inc is not None
                assert inc.report_count == 2

    asyncio.run(_run())


def test_r5_gray_zone_merge_and_keep_separate(tmp_path: Path) -> None:
    """R5 (B9): review decision 'merge' combines into candidate incident; 'keep_separate' clears flag."""
    db_url = f"sqlite:///{tmp_path / 'r5.db'}"
    app, broker = build_test_app(database_url=db_url, seed_data_dir=tmp_path / "seed-r5")

    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            op_h = await _login(client, "operator@cityops.local", "operator-dev-password")

            # Seed an initial incident
            cand = await _submit_and_process(
                client,
                broker,
                {
                    "text": "Pothole causing traffic near Gandhi square",
                    "latitude": 17.7400,
                    "longitude": 83.3100,
                    "external_id": "R5-CAND",
                },
            )
            cand_inc_id = cand["incident_id"]

            # Create two pending tickets pointing at cand_inc_id as pending_merge_of
            t_merge = await _submit_and_process(
                client,
                broker,
                {
                    "text": "Major gas leak near market lane for merge check",
                    "latitude": 17.7402,
                    "longitude": 83.3102,
                    "external_id": "R5-MERGE",
                },
            )
            t_sep = await _submit_and_process(
                client,
                broker,
                {
                    "text": "Electrical transformer spark on east street for sep check",
                    "latitude": 17.7404,
                    "longitude": 83.3104,
                    "external_id": "R5-SEP",
                },
            )
            with get_session_factory(db_url)() as db:
                tm = db.get(Ticket, t_merge["ticket_id"])
                ts = db.get(Ticket, t_sep["ticket_id"])
                assert tm is not None and ts is not None
                tm.pending_merge_of = cand_inc_id
                tm.needs_human = True
                ts.pending_merge_of = cand_inc_id
                ts.needs_human = True
                db.commit()

            r_merge = await client.post(
                f"/reviews/{t_merge['ticket_id']}/decision",
                json={"decision": "merge"},
                headers=op_h,
            )
            assert r_merge.status_code == 200, r_merge.text

            r_sep = await client.post(
                f"/reviews/{t_sep['ticket_id']}/decision",
                json={"decision": "keep_separate"},
                headers=op_h,
            )
            assert r_sep.status_code == 200, r_sep.text

            with get_session_factory(db_url)() as db:
                inc_cand = db.get(Incident, cand_inc_id)
                tm = db.get(Ticket, t_merge["ticket_id"])
                ts = db.get(Ticket, t_sep["ticket_id"])
                assert inc_cand is not None and tm is not None and ts is not None
                assert tm.incident_id == cand_inc_id
                assert tm.pending_merge_of is None
                assert inc_cand.report_count == 2
                assert ts.incident_id != cand_inc_id
                assert ts.pending_merge_of is None

    asyncio.run(_run())

