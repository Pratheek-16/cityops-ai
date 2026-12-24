"""JWT authentication and role-based access control (RBAC) for CityOps API."""

from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from services.common.config import get_settings

_HASHER = PasswordHasher()


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id (S4)."""
    return _HASHER.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an Argon2 hash (S4)."""
    try:
        return _HASHER.verify(password_hash, password)
    except VerifyMismatchError:
        return False

ROLES = ("Admin", "Operator", "Department Officer", "Viewer")
DEFAULT_INSECURE_SECRET = "change-me-in-production-super-secret-key"

# Demo users (only permitted outside production; never use in APP_ENV=production)
DEMO_USERS: dict[str, dict[str, str]] = {
    "admin@cityops.local": {"role": "Admin", "password": "admin-dev-password"},
    "operator@cityops.local": {"role": "Operator", "password": "operator-dev-password"},
    "officer@cityops.local": {
        "role": "Department Officer",
        "password": "officer-dev-password",
        "department": "water_sanitation",
    },
    "viewer@cityops.local": {"role": "Viewer", "password": "viewer-dev-password"},
}

security = HTTPBearer(auto_error=False)


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    email: str
    department: str | None = None


def validate_jwt_secret_for_env() -> None:
    """Refuse weak/default JWT secret in production (S4)."""
    settings = get_settings()
    if settings.app_env.lower() == "production" and (
        settings.jwt_secret_key == DEFAULT_INSECURE_SECRET
        or len(settings.jwt_secret_key) < 32
    ):
        raise RuntimeError(
            "In production (APP_ENV=production), JWT_SECRET_KEY must be set to a "
            "non-default value of at least 32 characters."
        )


def create_access_token(
    email: str,
    role: str,
    department: str | None = None,
) -> str:
    settings = get_settings()
    exp = datetime.now(UTC) + timedelta(minutes=settings.jwt_expire_minutes)
    payload: dict[str, Any] = {"sub": email, "role": role, "exp": exp}
    if department:
        payload["department"] = department
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    try:
        return jwt.decode(
            token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm]
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        ) from exc


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(security),
) -> dict[str, Any]:
    if creds is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    return decode_token(creds.credentials)


def require_roles(*allowed_roles: str):
    """Dependency enforcing that the authenticated user holds one of allowed_roles."""

    def _checker(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        if user.get("role") not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.get('role')}' lacks permission; requires {allowed_roles}",
            )
        return user

    return _checker
