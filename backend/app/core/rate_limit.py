from fastapi import Request
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.core.config import settings
from app.core.security import decode_access_token


def user_or_ip(request: Request) -> str:
    """Signed-in callers are limited per user, everyone else per client IP. Demo visitors share one user."""
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    claims = decode_access_token(token) if scheme.lower() == "bearer" and token else None
    return f"user:{claims.user_id}" if claims and claims.role != "demo" else f"ip:{get_remote_address(request)}"


limiter = Limiter(
    key_func=user_or_ip,
    default_limits=[settings.rate_limit_default],
    storage_uri=settings.redis_url or "memory://",
    # If Redis goes away, keep limiting per process instead of failing requests
    in_memory_fallback=[settings.rate_limit_default] if settings.redis_url else [],
    in_memory_fallback_enabled=bool(settings.redis_url),
)


def general_limit(request: Request) -> None:
    """App-wide dependency that applies the default limit to every endpoint without its own.

    slowapi's middleware is not used: it looks endpoints up in `app.routes`, where current FastAPI versions
    nest included routers, and it lets everything through when it finds nothing.
    """
    if limiter.enabled:
        limiter._check_request_limit(request, request.scope["endpoint"], in_middleware=True)


auth_limit = limiter.limit(lambda: settings.rate_limit_auth, key_func=get_remote_address)
