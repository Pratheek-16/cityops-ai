"""Round-3 Phase 1 (1.2-1.6) failing-first end-to-end tests."""

import asyncio
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from services.common.database import get_session_factory
from services.common.models import Ticket
from tests.fakes import build_test_app


class _FakeKafkaMessage:
    def __init__(self, topic: str) -> None:
        self._topic = topic

    def topic(self) -> str:
        return self._topic


class _FakeProducer:
    """Fake confluent_kafka Producer that simulates per-message delivery outcomes."""

    def __init__(self, outcomes: list[str] | None = None) -> None:
        self.outcomes = list(outcomes or [])
        self.pending: list[tuple[str, bytes, Any]] = []
        self.delivered: list[tuple[str, bytes]] = []
        self.remaining_on_flush = 0

    def produce(self, topic: str, value: bytes, callback: Any = None) -> None:
        self.pending.append((topic, value, callback))

    def poll(self, timeout: float = 0.0) -> int:
        if not self.pending:
            return 0
        topic, value, cb = self.pending.pop(0)
        outcome = self.outcomes.pop(0) if self.outcomes else "ok"
        if outcome == "timeout":
            # Never invoke callback -> caller must time out
            self.outcomes.insert(0, "timeout")
            self.pending.insert(0, (topic, value, cb))
            if timeout > 0:
                time.sleep(min(timeout, 0.05))
            return 0
        if outcome == "error":
            if cb:
                cb("BrokerNotAvailableError", _FakeKafkaMessage(topic))
            return 1
        self.delivered.append((topic, value))
        if cb:
            cb(None, _FakeKafkaMessage(topic))
        return 1

    def flush(self, timeout: float = 10.0) -> int:
        while self.pending and self.remaining_on_flush == 0:
            topic, value, cb = self.pending.pop(0)
            self.delivered.append((topic, value))
            if cb:
                cb(None, _FakeKafkaMessage(topic))
        return self.remaining_on_flush


def test_1_2_publish_confirmed_error_timeout_and_isolation() -> None:
    from services.ingestion.kafka_client import DeliveryError, KafkaEventPublisher

    fake = _FakeProducer(outcomes=["error", "ok", "timeout"])
    pub = KafkaEventPublisher(producer=fake)

    # First publish fails -> raises DeliveryError immediately on THIS call
    with pytest.raises(DeliveryError):
        pub.publish_confirmed("complaints.raw", {"a": 1}, timeout_seconds=0.3)

    # Second publish succeeds cleanly (previous error does NOT leak!)
    pub.publish_confirmed("complaints.raw", {"a": 2}, timeout_seconds=0.3)
    assert len(fake.delivered) == 1

    # Third publish times out -> raises DeliveryError
    with pytest.raises(DeliveryError):
        pub.publish_confirmed("complaints.raw", {"a": 3}, timeout_seconds=0.2)

    # close() raises if messages remain unflushed
    fake.remaining_on_flush = 1
    with pytest.raises(TimeoutError):
        pub.close()


def test_1_2_post_complaints_returns_503_on_delivery_failure_and_next_succeeds(
    tmp_path: Path,
) -> None:
    from services.ingestion.kafka_client import KafkaEventPublisher

    fake = _FakeProducer(outcomes=["error", "ok"])
    pub = KafkaEventPublisher(producer=fake)
    db_url = f"sqlite:///{tmp_path / 'r3_1_2.db'}"
    app, _ = build_test_app(database_url=db_url, seed_data_dir=tmp_path / "seed")
    # Wire our fake KafkaEventPublisher into the app's ingestor
    from langgraph.checkpoint.memory import InMemorySaver

    from services.api.main import create_app
    from tests.fakes import (
        AllowAllRateLimiter,
        HashTestEmbedder,
        InMemoryAsyncRedis,
        InMemoryVectorStore,
        NoopDistributedLock,
    )

    app = create_app(
        database_url=db_url,
        vector_store=InMemoryVectorStore(),
        embedder=HashTestEmbedder(),
        broker=pub,
        checkpointer=InMemorySaver(),
        redis_async_client=InMemoryAsyncRedis(),
        rate_limiter=AllowAllRateLimiter(),
        distributed_lock=NoopDistributedLock(),
        test_mode=True,
        briefing_output_dir=tmp_path / "briefings",
    )

    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r1 = await client.post(
                "/complaints",
                json={"text": "First complaint should fail delivery", "latitude": 17.7, "longitude": 83.3},
            )
            assert r1.status_code == 503
            assert "retry-after" in {k.lower() for k in r1.headers}

            r2 = await client.post(
                "/complaints",
                json={"text": "Second complaint should succeed", "latitude": 17.7, "longitude": 83.3},
            )
            assert r2.status_code == 202

    asyncio.run(_run())


def test_1_3_trusted_proxy_client_ip_resolution(monkeypatch: pytest.MonkeyPatch) -> None:
    from services.api.security import resolve_client_ip
    from services.common.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "trusted_proxy_ips", "10.20.0.10")

    class _Client:
        def __init__(self, host: str) -> None:
            self.host = host

    class _Req:
        def __init__(self, host: str, xff: str | None) -> None:
            self.client = _Client(host)
            self.headers = {"x-forwarded-for": xff} if xff else {}

    # Untrusted peer spoofing X-Forwarded-For -> ignored!
    assert resolve_client_ip(_Req("203.0.113.5", "198.51.100.99")) == "203.0.113.5"
    # Trusted proxy forwarding real client IP -> honored!
    assert resolve_client_ip(_Req("10.20.0.10", "198.51.100.99, 10.20.0.10")) == "198.51.100.99"


def test_1_4_reindex_complaints_backfills_reported_at_epoch(tmp_path: Path) -> None:
    from datetime import UTC, datetime

    from services.cli import reindex_complaints
    from services.workflow.nodes.dedupe import COLLECTION_COMPLAINTS, dedupe_node
    from tests.fakes import HashTestEmbedder, InMemoryVectorStore

    db_url = f"sqlite:///{tmp_path / 'r3_1_4.db'}"
    build_test_app(database_url=db_url, seed_data_dir=tmp_path / "seed")
    embedder = HashTestEmbedder()
    store = InMemoryVectorStore()

    now = datetime.now(UTC).replace(tzinfo=None)
    with get_session_factory(db_url)() as db:
        t = db.query(Ticket).first()
        assert t is not None
        t.original_text = "Huge sinkhole on beach road near lighthouse"
        t.masked_text = t.original_text
        t.english_translation = t.original_text
        t.category = "roads_transport"
        t.latitude = 17.7100
        t.longitude = 83.3200
        t.reported_at = now
        db.commit()
        tid = t.ticket_id
        inc_id = t.incident_id

    # Seed legacy vector WITHOUT reported_at_epoch
    store.upsert(
        COLLECTION_COMPLAINTS,
        point_id=tid,
        vector=embedder.embed("Huge sinkhole on beach road near lighthouse"),
        payload={
            "ticket_id": tid,
            "incident_id": inc_id,
            "category": "roads_transport",
            "language": "en",
            "latitude": 17.7100,
            "longitude": 83.3200,
            "reported_at": now.isoformat(),
        },
    )

    # Before backfill, dedupe misses it because reported_at_epoch is absent
    miss = dedupe_node(
        {
            "ticket_id": "NEW-1",
            "original_text": "Huge sinkhole on beach road near lighthouse!",
            "english_translation": "Huge sinkhole on beach road near lighthouse!",
            "category": "roads_transport",
            "latitude": 17.7100,
            "longitude": 83.3200,
            "reported_at": now.isoformat(),
            "audit_log": [],
        },
        vector_store=store,
        embedder=embedder,
    )
    assert miss["duplicate_of"] is None

    # After backfill, dedupe finds the old complaint again (remove NEW-1 from vector store first)
    store.delete_except(COLLECTION_COMPLAINTS, {tid})
    count = reindex_complaints(database_url=db_url, vector_store=store, embedder=embedder)
    assert count >= 1

    hit = dedupe_node(
        {
            "ticket_id": "NEW-2",
            "original_text": "Huge sinkhole on beach road near lighthouse!",
            "english_translation": "Huge sinkhole on beach road near lighthouse!",
            "category": "roads_transport",
            "latitude": 17.7100,
            "longitude": 83.3200,
            "reported_at": now.isoformat(),
            "audit_log": [],
        },
        vector_store=store,
        embedder=embedder,
    )
    assert hit["duplicate_of"] == inc_id


def test_1_6_ws_one_time_ticket_and_reject_jwt_in_query(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'r3_1_6.db'}"
    app, _ = build_test_app(database_url=db_url, seed_data_dir=tmp_path / "seed")

    with TestClient(app) as client:
        tok = client.post(
            "/auth/login",
            json={"email": "viewer@cityops.local", "password": "viewer-dev-password"},
        ).json()["access_token"]
        headers = {"Authorization": f"Bearer {tok}"}

        # JWT in query string MUST be rejected (1008)
        with (
            pytest.raises(WebSocketDisconnect),
            client.websocket_connect(f"/ws/live?token={tok}"),
        ):
            pass

        # Mint a one-time staff ticket
        t_resp = client.post("/auth/ws-ticket", json={"audience": "staff"}, headers=headers)
        assert t_resp.status_code == 200, t_resp.text
        ticket = t_resp.json()["ticket"]

        # First use succeeds
        with client.websocket_connect(f"/ws/live?ticket={ticket}"):
            pass

        # Reuse MUST be rejected (1008)
        with (
            pytest.raises(WebSocketDisconnect),
            client.websocket_connect(f"/ws/live?ticket={ticket}"),
        ):
            pass
