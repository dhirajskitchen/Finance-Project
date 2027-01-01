import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import jwt

from app.core.config import settings

ALGORITHM = "HS256"
ISSUER = "portfolio-dashboard"
AUDIENCE = "portfolio-dashboard-api"

PORTFOLIO_READ = "portfolio:read"
PORTFOLIO_WRITE = "portfolio:write"
SIGNALS_READ = "signals:read"
SUMMARY_GENERATE = "summary:generate"
ADMIN = "admin:*"

_USER_SCOPES = [PORTFOLIO_READ, PORTFOLIO_WRITE, SIGNALS_READ, SUMMARY_GENERATE]
ROLE_SCOPES: dict[str, list[str]] = {
    "user": _USER_SCOPES,
    "demo": [PORTFOLIO_READ, SIGNALS_READ, SUMMARY_GENERATE],
    "admin": [*_USER_SCOPES, ADMIN],
}


@dataclass(frozen=True)
class AccessClaims:
    user_id: int
    role: str
    scopes: frozenset[str]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(dt: datetime) -> datetime:
    """SQLite returns naive datetimes; treat them as UTC."""
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _secret() -> str:
    if not settings.jwt_secret:
        raise RuntimeError("JWT_SECRET is not set")
    return settings.jwt_secret


def create_access_token(user_id: int, role: str = "user") -> str:
    now = utcnow()
    payload = {
        "sub": str(user_id),
        "iss": ISSUER,
        "aud": AUDIENCE,
        "type": "access",
        "role": role,
        "scopes": ROLE_SCOPES.get(role, []),
        "jti": uuid.uuid4().hex,
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_minutes),
    }
    return jwt.encode(payload, _secret(), algorithm=ALGORITHM)


def decode_access_token(token: str) -> AccessClaims | None:
    """Returns the claims, or None for any invalid/expired/wrong-type token."""
    try:
        payload = jwt.decode(
            token,
            _secret(),
            algorithms=[ALGORITHM],
            issuer=ISSUER,
            audience=AUDIENCE,
            options={"require": ["exp", "sub", "iss", "aud"]},
        )
        if payload.get("type") != "access":
            return None
        return AccessClaims(
            int(payload["sub"]), str(payload.get("role", "user")), frozenset(payload.get("scopes", []))
        )
    except (jwt.PyJWTError, ValueError):
        return None


def new_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
