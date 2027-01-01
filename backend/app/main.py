from fastapi import APIRouter, Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.sessions import SessionMiddleware

from app.api.v1 import (
    admin,
    auth,
    health,
    instruments,
    models,
    portfolios,
    risk,
    stocks,
    summary,
    users,
    watchlist,
)
from app.core.config import settings
from app.core.errors import install_error_handlers
from app.core.logging import RequestContextMiddleware, configure_logging
from app.core.observability import init_sentry
from app.core.rate_limit import general_limit, limiter


def create_app() -> FastAPI:
    configure_logging()
    init_sentry()
    if settings.is_prod and len(settings.jwt_secret) < 32:
        raise RuntimeError("JWT_SECRET must be at least 32 characters in production")
    app = FastAPI(
        title="Explainable Portfolio Risk & Signal Dashboard",
        description="Educational tool, not financial advice.",
        version="1.0.0",
        docs_url=None if settings.is_prod else "/docs",
        openapi_url=None if settings.is_prod else "/openapi.json",
        redoc_url=None,
        dependencies=[Depends(general_limit)],
    )
    app.state.limiter = limiter
    install_error_handlers(app)

    # Last added runs first: request context wraps everything, so every response gets an ID and headers
    # Short-lived signed cookie that only carries the OAuth state, nonce and PKCE verifier during login
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.jwt_secret or "dev-only-insecure",
        session_cookie="oauth_state",
        max_age=600,
        same_site="lax",
        https_only=settings.cookie_secure,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=sorted(settings.origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Requested-With"],
        expose_headers=["X-Request-ID", "Retry-After"],
    )
    app.add_middleware(RequestContextMiddleware)

    v1 = APIRouter(prefix="/api/v1")
    for module in (
        auth,
        users,
        instruments,
        portfolios,
        risk,
        summary,
        watchlist,
        stocks,
        models,
        admin,
        health,
    ):
        v1.include_router(module.router)
    app.include_router(v1)
    app.include_router(health.router, include_in_schema=False)  # also at the root, for platform probes
    limiter.exempt(health.health)
    limiter.exempt(health.ready)
    return app


app = create_app()
