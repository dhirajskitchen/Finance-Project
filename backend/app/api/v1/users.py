from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, not_demo
from app.api.v1.auth import Provider, _clear_cookie
from app.core.db import get_db
from app.core.security import ROLE_SCOPES, as_utc, utcnow
from app.models import Summary, User, WatchlistItem
from app.schemas.auth import UserOut, UserUpdate
from app.services import audit
from app.services import auth as auth_service

router = APIRouter(prefix="/users/me", tags=["users"])


def _out(user: User) -> dict:
    fields = ("id", "email", "name", "avatar_url", "role", "default_currency", "identities")
    return {f: getattr(user, f) for f in fields} | {"scopes": ROLE_SCOPES.get(user.role, [])}


@router.get("", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return _out(user)


@router.patch("", response_model=UserOut)
def update_me(body: UserUpdate, db: Session = Depends(get_db), user: User = Depends(not_demo)):
    user.default_currency = body.default_currency
    db.commit()
    return _out(user)


@router.delete("", status_code=204)
def delete_me(db: Session = Depends(get_db), user: User = Depends(not_demo)):
    auth_service.delete_account(db, user)
    response = Response(status_code=204)
    _clear_cookie(response)
    return response


@router.delete("/identities/{provider}", response_model=UserOut)
def unlink(
    provider: Provider, request: Request, db: Session = Depends(get_db), user: User = Depends(not_demo)
):
    gone = [i for i in user.identities if i.provider == provider]
    if not gone:
        raise HTTPException(404, "That account isn't connected")
    if len(gone) == len(user.identities):
        raise HTTPException(409, "This is your only way to sign in, so it can't be disconnected")
    for i in gone:
        user.identities.remove(i)
    audit.record(db, "identity_unlinked", user.id, request, provider=provider)
    db.commit()
    return _out(user)


@router.get("/export")
def export(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return {
        "exported_at": utcnow(),
        "profile": {
            "email": user.email,
            "name": user.name,
            "avatar_url": user.avatar_url,
            "role": user.role,
            "default_currency": user.default_currency,
            "created_at": as_utc(user.created_at),
        },
        "connected_accounts": [
            {"provider": i.provider, "email": i.email, "connected_at": as_utc(i.created_at)}
            for i in user.identities
        ],
        "portfolios": [
            {
                "name": p.name,
                "base_currency": p.base_currency,
                "created_at": p.created_at,
                "holdings": [
                    {"ticker": h.ticker, "quantity": h.quantity, "average_cost": h.avg_price}
                    for h in p.holdings
                ],
            }
            for p in user.portfolios
        ],
        "watchlist": list(db.scalars(select(WatchlistItem.ticker).where(WatchlistItem.user_id == user.id))),
        "summaries": [
            {"created_at": s.created_at, "text": s.text, "figures": s.metrics_json}
            for s in db.scalars(select(Summary).where(Summary.user_id == user.id).order_by(Summary.id))
        ],
    }
