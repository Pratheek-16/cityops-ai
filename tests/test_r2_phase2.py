"""Regression tests for Round-2 Phase 2 (N1-N8)."""

import asyncio
import json
from pathlib import Path
from unittest.mock import MagicMock

import httpx

from services.common.database import get_session_factory
from services.common.models import PolicyDocument, Ticket
from services.common.vector_store import QdrantVectorStore
from services.ingestion.worker import ComplaintWorker
from tests.fakes import InMemoryBroker, build_test_app


def test_n1_qdrant_client_supports_query_points_and_store_uses_it() -> None:
    """N1: QdrantVectorStore must use query_points (present on installed QdrantClient)."""
    from qdrant_client import QdrantClient

    assert hasattr(QdrantClient, "query_points"), "QdrantClient lacks query_points"
    assert hasattr(QdrantClient, "collection_exists")
    assert hasattr(QdrantClient, "create_collection")
    assert hasattr(QdrantClient, "create_payload_index")
    assert hasattr(QdrantClient, "upsert")
    assert hasattr(QdrantClient, "scroll")
    assert hasattr(QdrantClient, "delete")
    assert hasattr(QdrantClient, "delete_collection")

    mock_client = MagicMock()
    mock_client.collection_exists.return_value = True
    mock_response = MagicMock()
    mock_point = MagicMock()
    mock_point.id = "p1"
    mock_point.score = 0.91
    mock_point.payload = {"_point_id": "T-1", "incident_id": "I-1"}
    mock_response.points = [mock_point]
    mock_client.query_points.return_value = mock_response

    store = QdrantVectorStore(vector_size=4, client=mock_client)
    hits = store.search(
        "complaints_embeddings",
        [0.1, 0.2, 0.3, 0.4],
        limit=5,
        filters={"reported_at_epoch": {"gte": 100.0, "lte": 200.0}},
    )
    mock_client.query_points.assert_called_once()
    assert hits == [{"id": "T-1", "score": 0.91, "payload": {"incident_id": "I-1"}}]


def test_n3_ready_returns_503_when_policies_or_wards_missing(tmp_path: Path) -> None:
    """N3: /ready must fail 503 if there are zero policies or zero wards."""
    db_url = f"sqlite:///{tmp_path / 'n3.db'}"
    app, _ = build_test_app(database_url=db_url, seed_data_dir=tmp_path / "seed-n3")

    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            ok = await client.get("/ready")
            assert ok.status_code == 200

            with get_session_factory(db_url)() as db:
                db.query(PolicyDocument).delete()
                db.commit()
            no_pol = await client.get("/ready")
            assert no_pol.status_code == 503

    asyncio.run(_run())


def test_n4_evaluation_endpoint_only_returns_held_out_files(tmp_path: Path) -> None:
    """N4: /evaluation must never serve legacy/synthetic 100% metrics."""
    db_url = f"sqlite:///{tmp_path / 'n4.db'}"
    app, _ = build_test_app(database_url=db_url, seed_data_dir=tmp_path / "seed-n4")

    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            tok = (
                await client.post(
                    "/auth/login",
                    json={"email": "viewer@cityops.local", "password": "viewer-dev-password"},
                )
            ).json()["access_token"]
            resp = await client.get("/evaluation", headers={"Authorization": f"Bearer {tok}"})
            assert resp.status_code == 200
            data = resp.json()
            assert "phase2_classification" not in data
            assert "phase3_dedupe" not in data
            assert "phase4_rag" not in data
            for name, payload in data.items():
                assert payload.get("validity") == "held_out", f"{name} is not marked held_out"

    asyncio.run(_run())


def test_n6_dlq_payload_masks_pii_and_omits_raw_complaint() -> None:
    """N6: DLQ records must NOT contain unmasked original text or phone numbers."""
    raw_phone = "+91 98765 43210"
    raw_email = "citizen@example.com"
    msg = MagicMock()
    msg.error.return_value = None
    msg.value.return_value = json.dumps(
        {
            "message_id": "msg-pii-1",
            "complaint": {
                "text": f"Gas leak near market! Call me at {raw_phone} or {raw_email}",
                "latitude": 17.7,
                "longitude": 83.3,
                "source": "web",
            },
        }
    ).encode("utf-8")

    consumer = MagicMock()
    consumer.poll.return_value = msg
    broker = InMemoryBroker()

    def failing_handler(_payload: dict) -> None:
        raise RuntimeError("API timeout")

    worker = ComplaintWorker(
        consumer,
        broker,
        failing_handler,
        dlq_topic="complaints.dlq",
        max_attempts=2,
        retry_delay_seconds=0.0,
    )
    assert worker.run_once() is True
    dlq_msgs = broker.consume("complaints.dlq")
    assert len(dlq_msgs) == 1
    dlq = dlq_msgs[0]
    serialized = json.dumps(dlq)
    assert raw_phone not in serialized
    assert raw_email not in serialized
    assert "raw_payload" not in dlq
    assert dlq["ingestion_id"] == "msg-pii-1"
    assert dlq["error_type"] == "RuntimeError"
    assert dlq["attempts"] == 2
    assert "[PHONE]" in dlq["masked_text"]


def test_n7_reviews_endpoint_handles_5000_completed_tickets(tmp_path: Path) -> None:
    """N7: /reviews must query indexed pending tickets only and stay fast with 5,000 rows."""
    import time
    import uuid
    from datetime import UTC, datetime

    db_url = f"sqlite:///{tmp_path / 'n7.db'}"
    app, _ = build_test_app(database_url=db_url, seed_data_dir=tmp_path / "seed-n7")
    now = datetime.now(UTC).replace(tzinfo=None)

    with get_session_factory(db_url)() as db:
        # Clear seeded reviews so count is exact
        db.query(Ticket).update({Ticket.needs_human: False})
        rows = [
            Ticket(
                ticket_id=str(uuid.uuid4()),
                source="web",
                original_text=f"Completed ticket {i}",
                masked_text=f"Completed ticket {i}",
                detected_language="en",
                english_translation=f"Completed ticket {i}",
                department="roads_transport",
                priority="P3",
                status="dispatched",
                latitude=17.7,
                longitude=83.3,
                geom="POINT(83.3 17.7)",
                needs_human=False,
                human_decision="approved",
                reported_at=now,
                created_at=now,
            )
            for i in range(5000)
        ]
        pending = [
            Ticket(
                ticket_id=str(uuid.uuid4()),
                source="web",
                original_text=f"Pending ticket {i}",
                masked_text=f"Pending ticket {i}",
                detected_language="en",
                english_translation=f"Pending ticket {i}",
                department="fire_emergency",
                priority="P1",
                status="in_review",
                latitude=17.7,
                longitude=83.3,
                geom="POINT(83.3 17.7)",
                needs_human=True,
                human_decision=None,
                reported_at=now,
                created_at=now,
            )
            for i in range(20)
        ]
        db.bulk_save_objects(rows + pending)
        db.commit()

    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            tok = (
                await client.post(
                    "/auth/login",
                    json={"email": "operator@cityops.local", "password": "operator-dev-password"},
                )
            ).json()["access_token"]
            t0 = time.perf_counter()
            resp = await client.get("/reviews", headers={"Authorization": f"Bearer {tok}"})
            elapsed = time.perf_counter() - t0
            assert resp.status_code == 200
            assert len(resp.json()) == 20
            assert elapsed < 2.0, f"/reviews took too long: {elapsed:.2f}s"

    asyncio.run(_run())
