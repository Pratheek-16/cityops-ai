"""E2E tests for landing-page self-service signup and Admin approval."""

import asyncio
from pathlib import Path

import httpx

from tests.fakes import build_test_app


def test_viewer_instant_signup_and_staff_admin_approval(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'signup.db'}"
    app, _ = build_test_app(database_url=db_url, seed_data_dir=tmp_path / "seed")

    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Viewer signs up -> immediately active + returns JWT
            v_res = await client.post(
                "/auth/signup",
                json={
                    "full_name": "Kiran Viewer",
                    "email": "kiran.viewer@example.test",
                    "password": "StrongViewerPassword123!",
                    "role": "Viewer",
                },
            )
            assert v_res.status_code == 201, v_res.text
            assert v_res.json()["status"] == "active"
            assert v_res.json()["access_token"]

            # 2. Operator signs up -> pending_approval, CANNOT log in yet (403)
            op_res = await client.post(
                "/auth/signup",
                json={
                    "full_name": "Sita Operator",
                    "email": "sita.op@example.test",
                    "password": "StrongOperatorPassword123!",
                    "role": "Operator",
                },
            )
            assert op_res.status_code == 201, op_res.text
            assert op_res.json()["status"] == "pending_approval"
            blocked = await client.post(
                "/auth/login",
                json={"email": "sita.op@example.test", "password": "StrongOperatorPassword123!"},
            )
            assert blocked.status_code == 403

            # 3. Admin sees full name in pending queue and approves
            admin_tok = (
                await client.post(
                    "/auth/login",
                    json={"email": "admin@cityops.local", "password": "admin-dev-password"},
                )
            ).json()["access_token"]
            admin_h = {"Authorization": f"Bearer {admin_tok}"}

            pending = (await client.get("/admin/users/pending", headers=admin_h)).json()
            assert any(
                p["email"] == "sita.op@example.test" and p["full_name"] == "Sita Operator"
                for p in pending
            )

            approved = await client.post(
                "/admin/users/sita.op@example.test/approve",
                headers=admin_h,
            )
            assert approved.status_code == 200, approved.text

            # 4. Now Sita can log in!
            login_ok = await client.post(
                "/auth/login",
                json={"email": "sita.op@example.test", "password": "StrongOperatorPassword123!"},
            )
            assert login_ok.status_code == 200
            assert login_ok.json()["role"] == "Operator"

            # 5. Rejecting a pending request deletes it
            off_res = await client.post(
                "/auth/signup",
                json={
                    "full_name": "Ravi Officer",
                    "email": "ravi.off@example.test",
                    "password": "StrongOfficerPassword123!",
                    "role": "Department Officer",
                    "department": "water_sanitation",
                },
            )
            assert off_res.status_code == 201
            rej = await client.post(
                "/admin/users/ravi.off@example.test/reject",
                headers=admin_h,
            )
            assert rej.status_code == 200
            after_rej = await client.post(
                "/auth/login",
                json={"email": "ravi.off@example.test", "password": "StrongOfficerPassword123!"},
            )
            assert after_rej.status_code == 401

    asyncio.run(_run())
