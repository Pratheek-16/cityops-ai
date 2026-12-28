"""Round-3 Phase 1.1 failing-first E2E tests: login provisioning and demo accounts."""

import asyncio
import os
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from services.common.database import get_session_factory
from services.common.models import User
from tests.fakes import build_test_app


def _run_cli(args: list[str], db_url: str, stdin_text: str = "") -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "DATABASE_URL": db_url}
    return subprocess.run(
        [sys.executable, "-m", "services.cli", *args],
        input=stdin_text,
        text=True,
        capture_output=True,
        env=env,
        check=False,
    )


def test_1_1_cli_create_user_login_wrong_password_inactive_and_duplicate(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'r3_1_1.db'}"
    app, _ = build_test_app(database_url=db_url, seed_data_dir=tmp_path / "seed")

    # Short password must be rejected
    short = _run_cli(
        ["create-user", "--email", "short@cityops.gov", "--role", "Admin", "--password-stdin"],
        db_url=db_url,
        stdin_text="too-short\n",
    )
    assert short.returncode != 0

    # Valid password creates user
    ok = _run_cli(
        [
            "create-user",
            "--email",
            "boss@cityops.gov",
            "--role",
            "Admin",
            "--password-stdin",
        ],
        db_url=db_url,
        stdin_text="very-strong-admin-password-123\n",
    )
    assert ok.returncode == 0, ok.stderr

    # Duplicate email must be refused
    dup = _run_cli(
        ["create-user", "--email", "boss@cityops.gov", "--role", "Admin", "--password-stdin"],
        db_url=db_url,
        stdin_text="another-strong-password-456\n",
    )
    assert dup.returncode != 0

    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # CLI-created user can log in
            r_ok = await client.post(
                "/auth/login",
                json={"email": "boss@cityops.gov", "password": "very-strong-admin-password-123"},
            )
            assert r_ok.status_code == 200, r_ok.text
            assert r_ok.json()["role"] == "Admin"

            # Wrong password -> 401
            r_bad = await client.post(
                "/auth/login",
                json={"email": "boss@cityops.gov", "password": "wrong-password-12345"},
            )
            assert r_bad.status_code == 401

            # Inactive user -> 401
            with get_session_factory(db_url)() as db:
                u = db.get(User, "boss@cityops.gov")
                assert u is not None
                u.is_active = False
                db.commit()

            r_inactive = await client.post(
                "/auth/login",
                json={"email": "boss@cityops.gov", "password": "very-strong-admin-password-123"},
            )
            assert r_inactive.status_code == 401

    asyncio.run(_run())


def test_1_1_demo_login_disabled_by_default(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'r3_1_1_demo.db'}"
    app, _ = build_test_app(
        database_url=db_url,
        seed_data_dir=tmp_path / "seed",
        seed_users=False,
    )

    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.post(
                "/auth/login",
                json={"email": "admin@cityops.local", "password": "admin-dev-password"},
            )
            assert r.status_code == 401, f"Demo login should be disabled by default, got {r.status_code}"

    asyncio.run(_run())


def test_1_1_enable_demo_users_in_production_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    from services.api.auth import validate_demo_users_for_env
    from services.common.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "enable_demo_users", True)
    with pytest.raises(RuntimeError, match="ENABLE_DEMO_USERS"):
        validate_demo_users_for_env()


def test_1_1_ready_reports_admin_user_status(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'r3_1_1_ready.db'}"
    app, _ = build_test_app(
        database_url=db_url,
        seed_data_dir=tmp_path / "seed",
        seed_users=False,
    )

    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r1 = await client.get("/ready")
            assert r1.status_code == 200
            assert r1.json().get("admin_user") == "missing"

            res = _run_cli(
                ["create-user", "--email", "adm@cityops.gov", "--role", "Admin", "--password-stdin"],
                db_url=db_url,
                stdin_text="very-strong-admin-password-123\n",
            )
            assert res.returncode == 0, res.stderr

            r2 = await client.get("/ready")
            assert r2.status_code == 200
            assert r2.json().get("admin_user") == "present"

    asyncio.run(_run())


def test_1_1_no_demo_users_dict_or_frontend_passwords() -> None:
    import services.api.auth as auth_mod

    assert not hasattr(auth_mod, "DEMO_USERS"), "Plaintext DEMO_USERS dict must be removed"

    repo_root = Path(__file__).resolve().parents[1]
    scan_dirs = [repo_root / "frontend" / "src"]
    dist_dir = repo_root / "frontend" / "dist"
    if dist_dir.exists():
        scan_dirs.append(dist_dir)

    hits: list[str] = []
    for base in scan_dirs:
        for path in base.rglob("*"):
            if not path.is_file():
                continue
            if path.suffix.lower() not in {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".html"}:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            if "dev-password" in text:
                hits.append(str(path.relative_to(repo_root)))

    assert not hits, f"Hardcoded 'dev-password' found in: {hits}"
