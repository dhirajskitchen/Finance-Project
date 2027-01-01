from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import require_scopes
from app.api.v1.portfolios import resolve_ticker
from app.core.config import settings
from app.core.db import get_db
from app.core.security import PORTFOLIO_READ, PORTFOLIO_WRITE
from app.models import User, WatchlistItem
from app.schemas.portfolio import TickerIn
from app.services.portfolio import market_row
from app.services.risk import load_closes

router = APIRouter(prefix="/watchlist", tags=["watchlist"])


@router.get("")
def get_watchlist(db: Session = Depends(get_db), user: User = Depends(require_scopes(PORTFOLIO_READ))):
    """Watched tickers with price, signal, sentiment and the last ~30 sessions for a sparkline."""
    tickers = list(
        db.scalars(
            select(WatchlistItem.ticker)
            .where(WatchlistItem.user_id == user.id)
            .order_by(WatchlistItem.added_at)
        )
    )
    if not tickers:
        return []
    closes, rows = load_closes(db, tickers, days=120), market_row(db, tickers)
    return [
        {
            **rows[t],
            "sparkline": [float(v) for v in closes[t].dropna().tail(30)] if t in closes.columns else [],
        }
        for t in tickers
    ]


@router.post("", status_code=201)
def add(
    body: TickerIn, db: Session = Depends(get_db), user: User = Depends(require_scopes(PORTFOLIO_WRITE))
) -> dict:
    """Adding a ticker that is already there is a no-op."""
    if db.get(WatchlistItem, (user.id, body.ticker)) is None:
        n = db.scalar(select(func.count()).select_from(WatchlistItem).where(WatchlistItem.user_id == user.id))
        if (n or 0) >= settings.max_watchlist:
            raise HTTPException(409, f"Watchlist limit reached ({settings.max_watchlist})")
        resolve_ticker(db, body.ticker)
        db.add(WatchlistItem(user_id=user.id, ticker=body.ticker))
        db.commit()
    return {"ticker": body.ticker}


@router.delete("/{ticker}", status_code=204)
def remove(ticker: str, db: Session = Depends(get_db), user: User = Depends(require_scopes(PORTFOLIO_WRITE))):
    row = db.get(WatchlistItem, (user.id, ticker.upper()))
    if row is None:
        raise HTTPException(404, "Not on your watchlist")
    db.delete(row)
    db.commit()
