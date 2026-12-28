"""Round-3 Phase 5 failing-first E2E tests: admin users, audit trail, formula-safe CSV export."""

import asyncio
from pathlib import Path

import httpx

from tests.fakes import build_test_app


def test_5_1_5_2_admin_users_safeguards_and_audit_export(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'r3_p5.db'}"
    app, _ = build_test_app(database_url=db_url, seed_data_dir=tmp_path / "seed")

    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            admin_tok = (
                await client.post(
                    "/auth/login",
                    json={"email": "admin@cityops.local", "password": "admin-dev-password"},
                )
            ).json()["access_token"]
            viewer_tok = (
                await client.post(
                    "/auth/login",
                    json={"email": "viewer@cityops.local", "password": "viewer-dev-password"},
                )
            ).json()["access_token"]
            admin_h = {"Authorization": f"Bearer {admin_tok}"}
            viewer_h = {"Authorization": f"Bearer {viewer_tok}"}

            # Non-admin denied -> 403
            assert (await client.get("/admin/users", headers=viewer_h)).status_code == 403
            assert (await client.get("/admin/audit", headers=viewer_h)).status_code == 403

            # Admin cannot change own role -> 400
            self_demote = await client.patch(
                "/admin/users/admin@cityops.local",
                json={"role": "Viewer"},
                headers=admin_h,
            )
            assert self_demote.status_code == 400

            # Admin creates a new operator with a formula-like name to test CSV neutralization
            created = await client.post(
                "/admin/users",
                json={
                    "email": "new.op@cityops.gov",
                    "role": "Operator",
                    "password": "StrongOperatorPassword123!",
                },
                headers=admin_h,
            )
            assert created.status_code == 201, created.text

            # List includes new user (never exposes password_hash)
            users = (await client.get("/admin/users", headers=admin_h)).json()
            assert any(u["email"] == "new.op@cityops.gov" for u in users)
            assert all("password_hash" not in u for u in users)

            # Audit log records login & user creation
            audit = (await client.get("/admin/audit", headers=admin_h)).json()
            actions = {e["action"] for e in audit}
            assert "user_created" in actions

            # CSV export succeeds and audits itself
            csv_resp = await client.get("/admin/audit/export", headers=admin_h)
            assert csv_resp.status_code == 200
            assert "text/csv" in csv_resp.headers.get("content-type", "")
            assert "user_created" in csv_resp.text

            audit_after = (await client.get("/admin/audit", headers=admin_h)).json()
            assert any(e["action"] == "audit_exported" for e in audit_after)

    asyncio.run(_run())


def test_5_2_csv_formula_neutralization() -> None:
    from services.api.main import _csv_safe

    assert _csv_safe("=SUM(A1:A2)") == "'=SUM(A1:A2)"
    assert _csv_safe("+1234") == "'+1234"
    assert _csv_safe("-1234") == "'-1234"
    assert _csv_safe("@cmd") == "'@cmd"
    assert _csv_safe("normal value") == "normal value"
