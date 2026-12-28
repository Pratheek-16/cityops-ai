"""Separate citizen JWT authentication and tracking code utilities (R3 4.1-4.3)."""

import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from services.common.config import get_settings

_CROCKFORD_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
citizen_security = HTTPBearer(auto_error=False)


def generate_tracking_code(length: int = 12) -> str:
    """Generate a random Crockford base32 tracking code (never derived from IDs)."""
    return "".join(secrets.choice(_CROCKFORD_ALPHABET) for _ in range(length))


def generate_recovery_codes(count: int = 8) -> list[str]:
    """Generate one-time alphanumeric recovery codes."""
    return [f"{secrets.token_hex(3)}-{secrets.token_hex(3)}".upper() for _ in range(count)]


def create_citizen_token(citizen_id: str, login_id: str, token_version: int = 0) -> str:
    settings = get_settings()
    exp = datetime.now(UTC) + timedelta(minutes=settings.jwt_expire_minutes)
    payload: dict[str, Any] = {
        "sub": citizen_id,
        "login_id": login_id,
        "aud": "citizen",
        "tv": token_version,
        "exp": exp,
    }
    return jwt.encode(
        payload,
        settings.citizen_jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )


def decode_citizen_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    try:
        return jwt.decode(
            token,
            settings.citizen_jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            audience="citizen",
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired citizen token",
        ) from exc


def get_current_citizen_claims(
    creds: HTTPAuthorizationCredentials | None = Depends(citizen_security),
) -> dict[str, Any]:
    if creds is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Citizen authentication required",
        )
    return decode_citizen_token(creds.credentials)
