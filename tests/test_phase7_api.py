"""Unit & integration tests for Phase 7: FastAPI endpoints, JWT RBAC, bbox, HITL resume."""

import asyncio
from pathlib import Path

import httpx

from tests.fakes import build_test_app


def test_api_rbac_and_end_to_end_flow(tmp_path: Path) -> None:
    app, broker = build_test_app(
        database_url=f"sqlite:///{tmp_path / 'api_test.db'}",
        seed_data_dir=tmp_path / "seed-data",
    )

    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            assert (await client.get("/health")).status_code == 200
            assert (await client.get("/metrics")).status_code == 200

            viewer_tok = (
                await client.post(
                    "/auth/login",
                    json={"email": "viewer@cityops.local", "password": "viewer-dev-password"},
                )
            ).json()["access_token"]
            op_tok = (
                await client.post(
                    "/auth/login",
                    json={"email": "operator@cityops.local", "password": "operator-dev-password"},
                )
            ).json()["access_token"]
            admin_tok = (
                await client.post(
                    "/auth/login",
                    json={"email": "admin@cityops.local", "password": "admin-dev-password"},
                )
            ).json()["access_token"]
            viewer_headers = {"Authorization": f"Bearer {viewer_tok}"}
            initial_analytics = (
                await client.get("/analytics/summary", headers=viewer_headers)
            ).json()
            assert len((await client.get("/geo/wards", headers=viewer_headers)).json()["features"]) == 12
            assert len((await client.get("/geo/sensitive-places", headers=viewer_headers)).json()) == 15
            assert len((await client.get("/sensors", headers=viewer_headers)).json()) == 60

            queued_resp = await client.post(
                "/complaints",
                json={
                    "text": "Strong gas leak smell near Madhapur market!",
                    "latitude": 17.3730,
                    "longitude": 78.5365,
                },
            )
            assert queued_resp.status_code == 202
            queued = broker.consume("complaints.raw")
            assert len(queued) == 1
            worker_payload = {
                **queued[0]["complaint"],
                "ingestion_id": queued[0]["message_id"],
            }
            resp = await client.post(
                "/internal/complaints/process",
                json=worker_payload,
                headers={"X-CityOps-Worker-Token": "test-worker-token"},
            )
            assert resp.status_code == 200
            body = resp.json()
            assert body["priority"] == "P1"
            assert body["interrupted"] is True
            ticket_id = body["ticket_id"]
            incident_id = body["incident_id"]

            analytics = (
                await client.get("/analytics/summary", headers=viewer_headers)
            ).json()
            assert analytics["ticket_count"] == initial_analytics["ticket_count"] + 1
            assert analytics["incident_count"] == initial_analytics["incident_count"] + 1
            assert analytics["pending_reviews"] == initial_analytics["pending_reviews"] + 1
            assert (
                analytics["unresolved_incidents"]
                == initial_analytics["unresolved_incidents"] + 1
            )
            assert analytics["p1_incidents"] == initial_analytics["p1_incidents"] + 1
            assert sum(item["tickets"] for item in analytics["daily_activity"]) == (
                sum(item["tickets"] for item in initial_analytics["daily_activity"]) + 1
            )
            assert sum(item["incidents"] for item in analytics["daily_activity"]) == (
                sum(item["incidents"] for item in initial_analytics["daily_activity"]) + 1
            )

            retried = await client.post(
                "/internal/complaints/process",
                json=worker_payload,
                headers={"X-CityOps-Worker-Token": "test-worker-token"},
            )
            assert retried.status_code == 200
            assert retried.json()["status"] == "duplicate_ignored"

            bbox_res = await client.get("/incidents?bbox=78.40,17.30,78.60,17.50", headers=viewer_headers)
            assert bbox_res.status_code == 200
            assert any(i["incident_id"] == incident_id for i in bbox_res.json())

            detail = await client.get(f"/incidents/{incident_id}", headers=viewer_headers)
            assert detail.status_code == 200
            assert len(detail.json()["reports"]) == 1

            r_forbidden = await client.post(
                f"/reviews/{ticket_id}/decision",
                json={"decision": "approved"},
                headers={"Authorization": f"Bearer {viewer_tok}"},
            )
            assert r_forbidden.status_code == 403

            r_ok = await client.post(
                f"/reviews/{ticket_id}/decision",
                json={"decision": "approved"},
                headers={"Authorization": f"Bearer {op_tok}"},
            )
            assert r_ok.status_code == 200
            assert r_ok.json()["status"] == "dispatched"

            pol_res = await client.post(
                "/policies",
                json={
                    "policy_id": "POL-TEST-01",
                    "title": "Test Policy",
                    "department": "roads_transport",
                    "section": "Sec 9.9",
                    "effective_date": "2026-01-01",
                    "content": "Test road policy.",
                },
                headers={"Authorization": f"Bearer {admin_tok}"},
            )
            assert pol_res.status_code == 200
            assert pol_res.json()["status"] == "reindexed"

            b_res = await client.post(
                "/briefings/generate",
                headers={"Authorization": f"Bearer {op_tok}"},
            )
            assert b_res.status_code == 200
            b_date = b_res.json()["briefing_date"]
            assert (
                await client.get(f"/briefings/{b_date}/download?fmt=html", headers=viewer_headers)
            ).status_code == 200
            assert (
                await client.get(f"/briefings/{b_date}/download?fmt=pdf", headers=viewer_headers)
            ).status_code == 200

    asyncio.run(_run())
