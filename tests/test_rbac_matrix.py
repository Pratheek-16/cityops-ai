"""Authorization policy guard: every registered route must have an explicit policy (R3 5.3)."""

from pathlib import Path

from tests.fakes import build_test_app

ROUTE_POLICIES: dict[str, str] = {
    "/health": "public",
    "/ready": "public",
    "/metrics": "public",
    "/auth/login": "public",
    "/auth/signup": "public",
    "/auth/me": "staff",
    "/auth/portal-bridge": "staff",
    "/auth/ws-ticket": "staff",
    "/complaints": "channel_or_public",
    "/internal/complaints/process": "internal_token",
    "/imports/complaints/preview": "staff_admin",
    "/imports/complaints/replace": "staff_admin",
    "/incidents": "staff",
    "/incidents/{incident_id}": "staff",
    "/incidents/{incident_id}/assign": "staff",
    "/incidents/{incident_id}/start": "staff",
    "/incidents/{incident_id}/resolve": "staff",
    "/incidents/{incident_id}/close": "staff",
    "/incidents/{incident_id}/reopen": "staff",
    "/incidents/{incident_id}/timeline": "staff",
    "/work-orders": "staff",
    "/tickets": "staff",
    "/analytics/summary": "staff",
    "/analytics/lifecycle": "staff",
    "/reviews": "staff",
    "/reviews/{ticket_id}/decision": "staff",
    "/departments": "staff",
    "/geo/wards": "staff",
    "/geo/sensitive-places": "staff",
    "/sensors": "staff",
    "/briefings": "staff",
    "/briefings/generate": "staff",
    "/briefings/{briefing_date}/download": "staff",
    "/policies": "staff",
    "/evaluation": "staff",
    "/ws/live": "ws_ticket",
    "/ws/citizen": "ws_ticket",
    "/citizen/register": "public",
    "/citizen/login": "public",
    "/citizen/password-reset": "public",
    "/citizen/me": "citizen",
    "/citizen/change-password": "citizen",
    "/citizen/recovery-codes/regenerate": "citizen",
    "/citizen/ws-ticket": "citizen",
    "/citizen/me/export": "citizen",
    "/citizen/complaints": "citizen",
    "/citizen/complaints/{complaint_id}": "citizen",
    "/citizen/complaints/{complaint_id}/confirm": "citizen",
    "/citizen/complaints/{complaint_id}/comments": "citizen",
    "/citizen/complaints/{complaint_id}/withdraw": "citizen",
    "/citizen/notifications": "citizen",
    "/citizen/notifications/unread-count": "citizen",
    "/citizen/notifications/{notif_id}/read": "citizen",
    "/citizen/notifications/read-all": "citizen",
    "/admin/users": "staff_admin",
    "/admin/users/pending": "staff_admin",
    "/admin/users/{email}": "staff_admin",
    "/admin/users/{email}/approve": "staff_admin",
    "/admin/users/{email}/reject": "staff_admin",
    "/admin/audit": "staff_admin",
    "/admin/audit/export": "staff_admin",
}

FRAMEWORK_PATHS = {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}


def test_5_3_every_route_has_explicit_auth_policy(tmp_path: Path) -> None:
    app, _ = build_test_app(
        database_url=f"sqlite:///{tmp_path / 'rbac_matrix.db'}",
        seed_data_dir=tmp_path / "seed",
    )
    missing: list[str] = []
    for route in app.routes:
        path = getattr(route, "path", None)
        if not path or path in FRAMEWORK_PATHS:
            continue
        if path not in ROUTE_POLICIES:
            missing.append(path)
    assert not missing, f"Routes missing from ROUTE_POLICIES: {sorted(set(missing))}"
