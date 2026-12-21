"""Password hashing (bcrypt), JWT signing/verification (pyjwt), and city defaults."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import bcrypt
import jwt

from backend.config import (
    CITY_ALIASES,
    CITY_CENTERS,
    JWT_ALGORITHM,
    JWT_EXPIRE_HOURS,
    JWT_SECRET,
)


class AuthError(ValueError):
    """Raised on authentication or token verification failure."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt."""
    if not password or len(password) < 4:
        raise ValueError("Password must be at least 4 characters long.")
    hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt())
    return hashed.decode("utf-8")


def verify_password(password: str, password_hash: str | None) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    if not password or not password_hash:
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(
    user_id: str,
    extra_claims: dict[str, Any] | None = None,
    expires_hours: int | None = None,
    secret: str | None = None,
) -> str:
    """Sign a Bearer JWT containing `sub=user_id`, `iat`, and `exp`."""
    now = datetime.now(UTC)
    ttl_hours = JWT_EXPIRE_HOURS if expires_hours is None else expires_hours
    payload: dict[str, Any] = {
        "sub": user_id,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=ttl_hours)).timestamp()),
    }
    if extra_claims:
        for key, value in extra_claims.items():
            if key not in {"sub", "iat", "exp"}:
                payload[key] = value
    return jwt.encode(payload, secret or JWT_SECRET, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str, secret: str | None = None) -> dict[str, Any]:
    """Verify and decode a Bearer JWT, raising AuthError on failure."""
    if not token or not isinstance(token, str):
        raise AuthError("INVALID_TOKEN", "Missing Bearer token.")
    cleaned = token.strip()
    if cleaned.lower().startswith("bearer "):
        cleaned = cleaned[7:].strip()
    if not cleaned:
        raise AuthError("INVALID_TOKEN", "Missing Bearer token.")
    try:
        payload = jwt.decode(
            cleaned,
            secret or JWT_SECRET,
            algorithms=[JWT_ALGORITHM],
            options={"require": ["sub", "exp"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthError("TOKEN_EXPIRED", "Bearer token has expired.") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthError("INVALID_TOKEN", "Invalid Bearer token.") from exc
    if not payload.get("sub"):
        raise AuthError("INVALID_TOKEN", "Token is missing subject claim.")
    return payload


def get_city_center(city: str) -> dict[str, Any]:
    """Return canonical city name, default lat/lng, and default street address."""
    if not isinstance(city, str) or not city.strip():
        raise ValueError("City must be a non-empty string.")
    key = " ".join(city.strip().lower().split())
    canonical = CITY_ALIASES.get(key)
    if canonical is None or canonical not in CITY_CENTERS:
        supported = ", ".join(sorted(CITY_CENTERS))
        raise ValueError(f"Unsupported city {city!r}. Supported cities: {supported}.")
    info = CITY_CENTERS[canonical]
    return {
        "city": canonical,
        "lat": float(info["lat"]),
        "lng": float(info["lng"]),
        "address": str(info["address"]),
    }
