"""JWT authentication and role-based access control (RBAC) for CityOps API."""

from datetime import datetime, timedelta
from typing import Any

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from pydantic import BaseModel

from services.common.config import get_settings

ROLES = ("Admin", "Operator", "Department Officer", "Viewer")

# Demo users (passwords hashed/verified via env or demo store; never hardcode prod secrets)
DEMO_USERS: dict[str, dict[str, str]] = {
    "admin@cityops.local": {"role": "Admin", "password": "admin-dev-password"},
    "operator@cityops.local": {"role": "Operator", "password": "operator-dev-password"},
    "officer@cityops.local": {
        "role": "Department Officer",
        "password": "officer-dev-password",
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


def create_access_token(email: str, role: str) -> str:
    settings = get_settings()
    exp = datetime.utcnow() + timedelta(minutes=settings.jwt_expire_minutes)
    payload = {"sub": email, "role": role, "exp": exp}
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
