"""Seed static geography, policy, and sensor reference data after migrations."""

import json
import secrets

from services.api.auth import hash_password, validate_demo_users_for_env
from services.common.config import get_settings
from services.common.database import get_session_factory
from services.common.models import User


def seed_demo_users(database_url: str | None = None) -> dict[str, str]:
    """Seed hashed demo users ONLY when ENABLE_DEMO_USERS=true (never in production)."""
    settings = get_settings()
    validate_demo_users_for_env()
    if not settings.enable_demo_users:
        return {}

    db_url = database_url or settings.database_url
    specs = [
        ("admin@cityops.local", "Admin", None, settings.demo_admin_password),
        ("operator@cityops.local", "Operator", None, settings.demo_operator_password),
        (
            "officer@cityops.local",
            "Department Officer",
            "water_sanitation",
            settings.demo_officer_password,
        ),
        ("viewer@cityops.local", "Viewer", None, settings.demo_viewer_password),
    ]
    created: dict[str, str] = {}
    with get_session_factory(db_url)() as db:
        for email, role, dept, env_pw in specs:
            if db.get(User, email) is not None:
                continue
            password = env_pw or secrets.token_urlsafe(16)
            db.add(
                User(
                    email=email,
                    role=role,
                    department=dept,
                    password_hash=hash_password(password),
                    is_active=True,
                )
            )
            created[email] = password
        db.commit()
    return created


if __name__ == "__main__":
    from data.generators.seed_all import main

    result = main(include_complaints=False)
    demo_passwords = seed_demo_users()
    if demo_passwords:
        print("Created demo users (printed ONCE — store safely):")
        for email, pw in demo_passwords.items():
            print(f"  {email}: {pw}")
    print(json.dumps(result, sort_keys=True))
