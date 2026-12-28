"""Round-3 Phase 4 failing-first E2E tests: citizen accounts, isolation, complaints, notifications, privacy."""

import asyncio
from pathlib import Path

import httpx

from tests.fakes import build_test_app


def test_4_1_4_2_4_6_4_7_citizen_account_isolation_and_lifecycle(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'r3_p4.db'}"
    app, broker = build_test_app(database_url=db_url, seed_data_dir=tmp_path / "seed")

    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # Register citizen A
            reg_a = await client.post(
                "/citizen/register",
                json={
                    "login_id": "citizen.a@example.test",
                    "password": "StrongCitizenPassword123!",
                    "display_name": "Citizen A",
                    "preferred_language": "te",
                },
            )
            assert reg_a.status_code == 201, reg_a.text
            body_a = reg_a.json()
            assert len(body_a["recovery_codes"]) == 8
            tok_a = body_a["access_token"]
            cit_a_h = {"Authorization": f"Bearer {tok_a}"}

            # Register citizen B
            reg_b = await client.post(
                "/citizen/register",
                json={
                    "login_id": "citizen.b@example.test",
                    "password": "StrongCitizenPassword456!",
                    "preferred_language": "en",
                },
            )
            assert reg_b.status_code == 201, reg_b.text
            cit_b_h = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}

            # Staff token on /citizen/me -> 401
            staff_tok = (
                await client.post(
                    "/auth/login",
                    json={"email": "viewer@cityops.local", "password": "viewer-dev-password"},
                )
            ).json()["access_token"]
            staff_h = {"Authorization": f"Bearer {staff_tok}"}
            assert (await client.get("/citizen/me", headers=staff_h)).status_code == 401

            # Viewer can bridge into their own complaint-portal session without a second login
            bridge = await client.post("/auth/portal-bridge", headers=staff_h)
            assert bridge.status_code == 200, bridge.text
            bridge_h = {"Authorization": f"Bearer {bridge.json()['access_token']}"}
            assert (await client.get("/citizen/me", headers=bridge_h)).status_code == 200

            # Citizen token on staff route /incidents -> 401
            assert (await client.get("/incidents", headers=cit_a_h)).status_code == 401

            # Identical error for unknown vs wrong password
            bad_unknown = await client.post(
                "/citizen/login",
                json={"login_id": "nobody@example.test", "password": "WrongPassword123!"},
            )
            bad_wrong = await client.post(
                "/citizen/login",
                json={"login_id": "citizen.a@example.test", "password": "WrongPassword123!"},
            )
            assert bad_unknown.status_code == 401
            assert bad_wrong.status_code == 401
            assert bad_unknown.json()["detail"] == bad_wrong.json()["detail"]

            # Citizen A raises complaint on website -> queued immediately with 12-char tracking code
            sub = await client.post(
                "/citizen/complaints",
                json={
                    "text": "Broken water pipe flooding the lane outside my apartment",
                    "latitude": 17.71,
                    "longitude": 83.31,
                    "language_hint": "en",
                },
                headers=cit_a_h,
            )
            assert sub.status_code == 202, sub.text
            sub_body = sub.json()
            assert len(sub_body["tracking_code"]) == 12
            cid = sub_body["id"]

            # Citizen A sees queued complaint; Citizen B gets 404 (IDOR protection)
            list_a = await client.get("/citizen/complaints", headers=cit_a_h)
            assert list_a.status_code == 200
            assert any(item["id"] == cid for item in list_a.json())
            assert (await client.get(f"/citizen/complaints/{cid}", headers=cit_b_h)).status_code == 404

            # Verify queued Kafka message has web_portal source and tracking_code
            msgs = broker.consume("complaints.raw")
            assert msgs and msgs[-1]["complaint"]["source"] == "web_portal"
            assert msgs[-1]["tracking_code"] == sub_body["tracking_code"]

            # Simulate worker forwarding the queued citizen complaint to /internal/complaints/process
            worker_msg = msgs[-1]
            proc = await client.post(
                "/internal/complaints/process",
                json={**worker_msg["complaint"], "ingestion_id": worker_msg["message_id"]},
                headers={"X-CityOps-Worker-Token": "test-worker-token"},
            )
            assert proc.status_code == 200, proc.text
            proc_body = proc.json()
            assert proc_body["channel"] == "web"

            # Citizen complaint is now linked to the ticket and shows live stage
            detail_after_proc = await client.get(f"/citizen/complaints/{cid}", headers=cit_a_h)
            assert detail_after_proc.status_code == 200
            d_json = detail_after_proc.json()
            assert d_json["status"] == "processed"
            assert d_json["ticket_id"] == proc_body["ticket_id"]
            assert d_json["stage"] in {"Received", "Under review", "Dispatched"}

            # Received + processed notifications created in-app
            notifs_proc = await client.get("/citizen/notifications", headers=cit_a_h)
            assert any(n["type"] == "processed" for n in notifs_proc.json())

            # Staff transitions the incident -> citizen gets notification and updated timeline
            admin_tok = (
                await client.post(
                    "/auth/login",
                    json={"email": "admin@cityops.local", "password": "admin-dev-password"},
                )
            ).json()["access_token"]
            admin_h = {"Authorization": f"Bearer {admin_tok}"}
            inc_id = proc_body["incident_id"]
            assign_res = await client.post(
                f"/incidents/{inc_id}/assign",
                json={"assignee": "Crew Alpha"},
                headers=admin_h,
            )
            assert assign_res.status_code == 200, assign_res.text

            detail_after_assign = await client.get(f"/citizen/complaints/{cid}", headers=cit_a_h)
            assert detail_after_assign.status_code == 200
            da_json = detail_after_assign.json()
            assert da_json["stage"] == "Assigned"
            assert any(ev["stage"] == "Assigned" for ev in da_json["timeline"])

            notifs_assign = await client.get("/citizen/notifications", headers=cit_a_h)
            assert any(n["type"] == "assigned" for n in notifs_assign.json())

            # Citizen can add a follow-up comment and request a citizen WS ticket
            cmt = await client.post(
                f"/citizen/complaints/{cid}/comments",
                json={"text": "Water is now entering the ground floor shops."},
                headers=cit_a_h,
            )
            assert cmt.status_code == 200, cmt.text

            ws_t = await client.post("/citizen/ws-ticket", headers=cit_a_h)
            assert ws_t.status_code == 200, ws_t.text
            assert ws_t.json()["audience"] == "citizen"

            # Cannot withdraw after dispatch (409)
            w_bad = await client.post(f"/citizen/complaints/{cid}/withdraw", headers=cit_a_h)
            assert w_bad.status_code == 409

            # Staff starts & resolves -> citizen confirms -> incident closes
            await client.post(f"/incidents/{inc_id}/start", headers=admin_h)
            await client.post(
                f"/incidents/{inc_id}/resolve",
                json={"note": "Pipe replaced"},
                headers=admin_h,
            )
            conf = await client.post(
                f"/citizen/complaints/{cid}/confirm",
                json={"resolved": True, "comment": "Fixed, thanks!"},
                headers=cit_a_h,
            )
            assert conf.status_code == 200, conf.text
            assert conf.json()["incident_status"] == "closed"

            # Password reset with a one-time recovery code works and issues fresh codes
            reset_code = body_a["recovery_codes"][0]
            rst = await client.post(
                "/citizen/password-reset",
                json={
                    "login_id": "citizen.a@example.test",
                    "recovery_code": reset_code,
                    "new_password": "NewStrongCitizenPassword789!",
                },
            )
            assert rst.status_code == 200, rst.text
            assert len(rst.json()["recovery_codes"]) == 8
            # Re-login with new password
            login_new = await client.post(
                "/citizen/login",
                json={
                    "login_id": "citizen.a@example.test",
                    "password": "NewStrongCitizenPassword789!",
                },
            )
            assert login_new.status_code == 200, login_new.text
            cit_a_h = {"Authorization": f"Bearer {login_new.json()['access_token']}"}

            # Unread count includes notifications, mark all read clears them
            unread = await client.get("/citizen/notifications/unread-count", headers=cit_a_h)
            assert unread.status_code == 200
            assert unread.json()["unread_count"] >= 3
            read_all = await client.post("/citizen/notifications/read-all", headers=cit_a_h)
            assert read_all.status_code == 200
            unread_after = await client.get("/citizen/notifications/unread-count", headers=cit_a_h)
            assert unread_after.json()["unread_count"] == 0

            # Export returns account data without hashes
            exp = await client.get("/citizen/me/export", headers=cit_a_h)
            assert exp.status_code == 200
            assert "password_hash" not in exp.text

            # Delete account requires password and removes account
            d_bad = await client.request(
                "DELETE", "/citizen/me", json={"password": "wrong"}, headers=cit_a_h
            )
            assert d_bad.status_code == 401
            d_ok = await client.request(
                "DELETE",
                "/citizen/me",
                json={"password": "NewStrongCitizenPassword789!"},
                headers=cit_a_h,
            )
            assert d_ok.status_code == 200
            assert (await client.get("/citizen/me", headers=cit_a_h)).status_code == 401

    asyncio.run(_run())
