"""Tests for Round-2 Phase 3 items (G2, G8, S4)."""

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from services.api.auth import hash_password, verify_password
from services.common.config import get_settings
from services.common.database import get_session_factory
from services.common.models import User
from services.common.schemas import ComplaintCreate
from tests.fakes import build_test_app


def test_g2_resolved_base_dir_points_to_repo_root() -> None:
    base = get_settings().resolved_base_dir
    assert (base / "pyproject.toml").exists()


def test_g8_complaint_rejects_far_future_and_ancient_timestamps() -> None:
    now = datetime.now(UTC)
    with pytest.raises(ValidationError):
        ComplaintCreate(
            text="Future complaint",
            latitude=17.7,
            longitude=83.3,
            reported_at=now + timedelta(days=5),
        )
    with pytest.raises(ValidationError):
        ComplaintCreate(
            text="Ancient complaint",
            latitude=17.7,
            longitude=83.3,
            reported_at=now - timedelta(days=4000),
        )
    ok = ComplaintCreate(
        text="Valid recent complaint",
        latitude=17.7,
        longitude=83.3,
        reported_at=now - timedelta(minutes=15),
    )
    assert ok.text == "Valid recent complaint"


def test_s4_argon2_db_user_login_flow(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 's4_users.db'}"
    app, _ = build_test_app(database_url=db_url, seed_data_dir=tmp_path / "seed-s4")
    pw_hash = hash_password("strong-unique-pass-123")
    assert verify_password("strong-unique-pass-123", pw_hash) is True
    assert verify_password("wrong-pass", pw_hash) is False

    with get_session_factory(db_url)() as db:
        db.add(
            User(
                email="real@cityops.gov",
                role="Department Officer",
                department="roads_transport",
                password_hash=pw_hash,
                is_active=True,
            )
        )
        db.commit()

    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            bad = await client.post(
                "/auth/login",
                json={"email": "real@cityops.gov", "password": "wrong"},
            )
            assert bad.status_code == 401
            ok = await client.post(
                "/auth/login",
                json={"email": "real@cityops.gov", "password": "strong-unique-pass-123"},
            )
            assert ok.status_code == 200
            body = ok.json()
            assert body["role"] == "Department Officer"
            assert body["department"] == "roads_transport"

    asyncio.run(_run())
