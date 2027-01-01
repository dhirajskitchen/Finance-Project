"""Valuation of a portfolio: positions with price, weight, P&L, signal and sentiment, and value over time."""

from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Portfolio, Price, Ticker
from app.services import sentiment, signal_service
from app.services.risk import FFILL_LIMIT, load_closes


def last_two_closes(db: Session, tickers: list[str]) -> dict[str, list[tuple[date, float]]]:
    """Newest first. Uses a per-ticker row number so one query covers every ticker, however old its data is."""
    if not tickers:
        return {}
    rn = func.row_number().over(partition_by=Price.ticker, order_by=Price.date.desc()).label("rn")
    sub = select(Price.ticker, Price.date, Price.close, rn).where(Price.ticker.in_(tickers)).subquery()
    out: dict[str, list[tuple[date, float]]] = {}
    for t, d, c in db.execute(
        select(sub.c.ticker, sub.c.date, sub.c.close)
        .where(sub.c.rn <= 2)
        .order_by(sub.c.ticker, sub.c.date.desc())
    ):
        out.setdefault(t, []).append((d, c))
    return out


def is_stale(as_of: date | None) -> bool:
    return as_of is None or (date.today() - as_of).days > settings.stale_after_days


def market_row(db: Session, tickers: list[str]) -> dict[str, dict]:
    """Price, day change, signal and sentiment per ticker, shared by holdings and watchlist tables."""
    closes = last_two_closes(db, tickers)
    signals = signal_service.stored_signals(db, tickers)
    info = {t.symbol: t for t in db.scalars(select(Ticker).where(Ticker.symbol.in_(tickers)))}
    out = {}
    for t in tickers:
        bars = closes.get(t, [])
        price, prev = (bars[0][1] if bars else None), (bars[1][1] if len(bars) > 1 else None)
        out[t] = {
            "ticker": t,
            "name": info[t].name,
            "sector": info[t].sector,
            "currency": info[t].currency,
            "price": price,
            "price_date": bars[0][0] if bars else None,
            "day_change_pct": price / prev - 1 if price and prev else None,
            "signal": signals.get(t),
            "sentiment": sentiment.recent_mean(db, t),
        }
    return out


def overview(db: Session, portfolio: Portfolio) -> dict:
    market = market_row(db, [h.ticker for h in portfolio.holdings])
    positions, total, previous, cost = [], 0.0, 0.0, 0.0
    for h in portfolio.holdings:
        m = market[h.ticker]
        value = h.quantity * m["price"] if m["price"] is not None else None
        paid = h.quantity * h.avg_price
        if value is not None:
            total += value
            previous += value / (1 + (m["day_change_pct"] or 0.0))
            cost += paid
        positions.append(
            {
                **m,
                "id": h.id,
                "quantity": h.quantity,
                "avg_price": h.avg_price,
                "value": value,
                "pnl": value - paid if value is not None else None,
                "pnl_pct": value / paid - 1 if value is not None and paid > 0 else None,
            }
        )
    for p in positions:
        p["weight"] = p["value"] / total if p["value"] is not None and total > 0 else None
    dates = [p["price_date"] for p in positions if p["price_date"]]
    as_of = max(dates) if dates else None
    return {
        "id": portfolio.id,
        "name": portfolio.name,
        "base_currency": portfolio.base_currency,
        "total_value": total,
        "total_cost": cost,
        "pnl": total - cost,
        "day_change": total - previous,
        "day_change_pct": total / previous - 1 if previous > 0 else None,
        "as_of": as_of,
        "stale": bool(positions) and is_stale(as_of),
        "positions": positions,
    }


def value_history(db: Session, portfolio: Portfolio, days: int = 366) -> list[dict]:
    """What today's holdings would have been worth on past days (trades aren't recorded, so this is not the
    account's real history). Starts once every holding has a price."""
    qty = {h.ticker: h.quantity for h in portfolio.holdings}
    if not qty:
        return []
    closes = load_closes(db, list(qty), days).ffill(limit=FFILL_LIMIT)
    if closes.empty:
        return []
    values = closes.dropna().mul({t: qty[t] for t in closes.columns}).sum(axis=1)
    return [{"date": d, "value": float(v)} for d, v in values.items()]


def since(days: int | None) -> date | None:
    return date.today() - timedelta(days=days) if days else None
