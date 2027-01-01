from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import owned_portfolio, require_scopes
from app.core.config import settings
from app.core.db import get_db
from app.core.security import PORTFOLIO_READ, PORTFOLIO_WRITE
from app.models import Holding, Portfolio, Price, Ticker, User
from app.schemas.portfolio import (
    HoldingIn,
    HoldingOut,
    HoldingUpdate,
    PortfolioIn,
    PortfolioName,
    PortfolioOut,
)
from app.services import instruments
from app.services import portfolio as portfolio_service

router = APIRouter(prefix="/portfolios", tags=["portfolios"])
reader = require_scopes(PORTFOLIO_READ)
SAMPLE_HOLDINGS = [("AAPL", 15), ("MSFT", 6), ("JPM", 10), ("JNJ", 12), ("XOM", 20), ("KO", 30)]
writer = require_scopes(PORTFOLIO_WRITE)


def resolve_ticker(db: Session, symbol: str) -> Ticker:
    try:
        return instruments.ensure_ticker(db, symbol)
    except instruments.UnknownTicker:
        raise HTTPException(422, f"We couldn't find {symbol} on a supported exchange") from None
    except instruments.TrackingLimit:
        raise HTTPException(409, "This server is tracking as many tickers as it can") from None


def _owned_holding(db: Session, portfolio: Portfolio, holding_id: int) -> Holding:
    h = db.scalar(select(Holding).where(Holding.id == holding_id, Holding.portfolio_id == portfolio.id))
    if h is None:
        raise HTTPException(404, "Holding not found")
    return h


@router.get("", response_model=list[PortfolioOut])
def list_portfolios(db: Session = Depends(get_db), user: User = Depends(reader)):
    return list(db.scalars(select(Portfolio).where(Portfolio.user_id == user.id).order_by(Portfolio.id)))


@router.post("", response_model=PortfolioOut, status_code=201)
def create_portfolio(body: PortfolioIn, db: Session = Depends(get_db), user: User = Depends(writer)):
    count = db.scalar(select(func.count()).select_from(Portfolio).where(Portfolio.user_id == user.id))
    if (count or 0) >= settings.max_portfolios:
        raise HTTPException(409, f"Portfolio limit reached ({settings.max_portfolios})")
    p = Portfolio(user_id=user.id, name=body.name, base_currency=body.base_currency or user.default_currency)
    db.add(p)
    db.commit()
    return p


@router.post("/sample", response_model=PortfolioOut, status_code=201)
def create_sample(db: Session = Depends(get_db), user: User = Depends(writer)):
    """One-click starter portfolio for new users."""
    p = create_portfolio(PortfolioIn(name="Sample portfolio", base_currency="USD"), db, user)
    half_year_ago = date.today() - timedelta(days=182)
    for ticker, quantity in SAMPLE_HOLDINGS:
        # As if bought six months ago, so there are gains and losses to look at
        bought_at = db.scalar(
            select(Price.close)
            .where(Price.ticker == ticker, Price.date >= half_year_ago)
            .order_by(Price.date)
            .limit(1)
        )
        if bought_at:
            p.holdings.append(Holding(ticker=ticker, quantity=quantity, avg_price=round(bought_at, 2)))
    db.commit()
    return p


@router.get("/{portfolio_id}", response_model=PortfolioOut)
def get_portfolio(portfolio_id: int, db: Session = Depends(get_db), user: User = Depends(reader)):
    return owned_portfolio(db, user, portfolio_id)


@router.get("/{portfolio_id}/overview")
def overview(portfolio_id: int, db: Session = Depends(get_db), user: User = Depends(reader)):
    """Holdings with price, value, weight, P&L, signal and sentiment, plus totals."""
    return portfolio_service.overview(db, owned_portfolio(db, user, portfolio_id))


@router.get("/{portfolio_id}/history")
def history(portfolio_id: int, db: Session = Depends(get_db), user: User = Depends(reader)):
    """Value of the current holdings on past days."""
    return portfolio_service.value_history(db, owned_portfolio(db, user, portfolio_id))


@router.patch("/{portfolio_id}", response_model=PortfolioOut)
def rename_portfolio(
    portfolio_id: int,
    body: PortfolioName,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
):
    p = owned_portfolio(db, user, portfolio_id)
    p.name = body.name
    db.commit()
    return p


@router.delete("/{portfolio_id}", status_code=204)
def delete_portfolio(portfolio_id: int, db: Session = Depends(get_db), user: User = Depends(writer)):
    db.delete(owned_portfolio(db, user, portfolio_id))
    db.commit()


@router.post("/{portfolio_id}/holdings", response_model=HoldingOut, status_code=201)
def add_holding(
    portfolio_id: int, body: HoldingIn, db: Session = Depends(get_db), user: User = Depends(writer)
):
    p = owned_portfolio(db, user, portfolio_id)
    if len(p.holdings) >= settings.max_holdings:
        raise HTTPException(409, f"Holding limit reached ({settings.max_holdings})")
    if any(h.ticker == body.ticker for h in p.holdings):
        raise HTTPException(409, "Ticker already in this portfolio; update the existing holding")
    instrument = resolve_ticker(db, body.ticker)
    if instrument.currency != p.base_currency:
        raise HTTPException(
            422, f"{body.ticker} trades in {instrument.currency}, but this portfolio is in {p.base_currency}"
        )
    h = Holding(portfolio_id=p.id, ticker=body.ticker, quantity=body.quantity, avg_price=body.avg_price)
    db.add(h)
    db.commit()
    return h


@router.patch("/{portfolio_id}/holdings/{holding_id}", response_model=HoldingOut)
def update_holding(
    portfolio_id: int,
    holding_id: int,
    body: HoldingUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(writer),
):
    h = _owned_holding(db, owned_portfolio(db, user, portfolio_id), holding_id)
    h.quantity, h.avg_price = body.quantity, body.avg_price
    db.commit()
    return h


@router.delete("/{portfolio_id}/holdings/{holding_id}", status_code=204)
def delete_holding(
    portfolio_id: int, holding_id: int, db: Session = Depends(get_db), user: User = Depends(writer)
):
    db.delete(_owned_holding(db, owned_portfolio(db, user, portfolio_id), holding_id))
    db.commit()
