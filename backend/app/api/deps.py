from collections.abc import Callable

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import ADMIN, AccessClaims, decode_access_token
from app.models import Portfolio, Ticker, User


def get_claims(request: Request) -> AccessClaims:
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    claims = decode_access_token(token) if scheme.lower() == "bearer" and token else None
    if claims is None:
        raise HTTPException(401, "Not authenticated", headers={"WWW-Authenticate": "Bearer"})
    return claims


def get_current_user(claims: AccessClaims = Depends(get_claims), db: Session = Depends(get_db)) -> User:
    user = db.get(User, claims.user_id)
    if user is None:
        raise HTTPException(401, "Not authenticated", headers={"WWW-Authenticate": "Bearer"})
    return user


def require_scopes(*needed: str) -> Callable[..., User]:
    """Dependency: the caller, if their access token carries every scope listed."""

    def check(claims: AccessClaims = Depends(get_claims), user: User = Depends(get_current_user)) -> User:
        if not set(needed) <= claims.scopes:
            raise HTTPException(403, "Your account can't do this")
        # Checked against the database as well, so a demoted admin loses access before the token expires
        if ADMIN in needed and user.role != "admin":
            raise HTTPException(403, "Your account can't do this")
        return user

    return check


def not_demo(user: User = Depends(get_current_user)) -> User:
    if user.role == "demo":
        raise HTTPException(403, "The shared demo account is read-only")
    return user


def owned_portfolio(db: Session, user: User, portfolio_id: int) -> Portfolio:
    """Every lookup is scoped to the caller; someone else's id is indistinguishable from a missing one."""
    p = db.scalar(select(Portfolio).where(Portfolio.id == portfolio_id, Portfolio.user_id == user.id))
    if p is None:
        raise HTTPException(404, "Portfolio not found")
    return p


def known_ticker(ticker: str, db: Session = Depends(get_db)) -> Ticker:
    row = db.get(Ticker, ticker.upper())
    if row is None:
        raise HTTPException(404, "Ticker not supported")
    return row
