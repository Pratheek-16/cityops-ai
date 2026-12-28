"""Round-3 Phase 3 failing-first E2E tests: incident lifecycle and work orders."""

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

from services.common.database import get_session_factory
from services.common.models import Incident
from tests.fakes import build_test_app


def test_3_1_3_2_full_incident_lifecycle_rbac_and_analytics(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'r3_p3.db'}"
    app, _ = build_test_app(database_url=db_url, seed_data_dir=tmp_path / "seed")

    with get_session_factory(db_url)() as db:
        inc = Incident(
            incident_id="INC-LC-1",
            title="Water main burst near school",
            category="water_sanitation",
            department="water_sanitation",
            priority="P1",
            status="dispatched",
            report_count=1,
            ward_id="W01",
            latitude=17.7,
            longitude=83.3,
            geom="POINT(83.3 17.7)",
            priority_reasons=["test"],
            sla_due_at=datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=2),
        )
        other_inc = Incident(
            incident_id="INC-LC-OTHER",
            title="Road pothole",
            category="roads_transport",
            department="roads_transport",
            priority="P3",
            status="dispatched",
            report_count=1,
            ward_id="W02",
            latitude=17.71,
            longitude=83.31,
            geom="POINT(83.31 17.71)",
            priority_reasons=["test"],
            sla_due_at=datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=24),
        )
        db.add_all([inc, other_inc])
        db.commit()

    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            officer_tok = (
                await client.post(
                    "/auth/login",
                    json={"email": "officer@cityops.local", "password": "officer-dev-password"},
                )
            ).json()["access_token"]
            officer_h = {"Authorization": f"Bearer {officer_tok}"}

            # Department Officer (water_sanitation) CANNOT act on roads_transport incident -> 403
            r_forb = await client.post(
                "/incidents/INC-LC-OTHER/assign",
                json={"assignee": "Crew A"},
                headers=officer_h,
            )
            assert r_forb.status_code == 403

            # Illegal transition: dispatched -> closed must return 409
            r_illegal = await client.post("/incidents/INC-LC-1/close", headers=officer_h)
            assert r_illegal.status_code == 409

            # Legal full path: dispatched -> assigned -> in_progress -> resolved -> closed -> reopened
            eta = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
            r1 = await client.post(
                "/incidents/INC-LC-1/assign",
                json={"assignee": "Water Squad 2", "eta_at": eta},
                headers=officer_h,
            )
            assert r1.status_code == 200, r1.text
            assert r1.json()["status"] == "assigned"

            r2 = await client.post("/incidents/INC-LC-1/start", headers=officer_h)
            assert r2.status_code == 200, r2.text
            assert r2.json()["status"] == "in_progress"

            r3 = await client.post(
                "/incidents/INC-LC-1/resolve",
                json={"note": "Valve replaced and pressure restored"},
                headers=officer_h,
            )
            assert r3.status_code == 200, r3.text
            assert r3.json()["status"] == "resolved"

            r4 = await client.post("/incidents/INC-LC-1/close", headers=officer_h)
            assert r4.status_code == 200, r4.text
            assert r4.json()["status"] == "closed"

            # Reopen allowed from closed/resolved
            r5 = await client.post(
                "/incidents/INC-LC-1/reopen",
                json={"note": "Leak returned overnight"},
                headers=officer_h,
            )
            assert r5.status_code == 200, r5.text
            assert r5.json()["status"] == "reopened"

            # Timeline records all 5 transitions
            tl = await client.get("/incidents/INC-LC-1/timeline", headers=officer_h)
            assert tl.status_code == 200, tl.text
            events = tl.json()
            assert len(events) == 5
            assert [e["to_status"] for e in events] == [
                "assigned",
                "in_progress",
                "resolved",
                "closed",
                "reopened",
            ]

            # Work orders endpoint lists created work order
            wo = await client.get("/work-orders?department=water_sanitation", headers=officer_h)
            assert wo.status_code == 200, wo.text
            assert any(w["incident_id"] == "INC-LC-1" for w in wo.json())

            # Lifecycle analytics endpoint returns computed stats
            an = await client.get("/analytics/lifecycle", headers=officer_h)
            assert an.status_code == 200, an.text
            body = an.json()
            assert body["resolved_or_reopened_count"] >= 1
            assert "sla_compliance_pct" in body
            assert "reopen_rate_pct" in body

    asyncio.run(_run())
