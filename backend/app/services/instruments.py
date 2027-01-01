"""Ticker search, and adding instruments from outside the training universe on first use."""

import logging
import re

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from app.core.cache import cached
from app.core.config import settings
from app.models import Holding, Ticker, WatchlistItem
from app.services import providers
from app.services.job_queue import enqueue
from app.services.providers.base import Instrument, market_of, safe_message

log = logging.getLogger(__name__)
TICKER_RE = re.compile(r"^[A-Z0-9.\-]{1,20}$")
QUERY_RE = re.compile(r"[^A-Za-z0-9 .&'\-]")


class UnknownTicker(Exception):
    pass


class TrackingLimit(Exception):
    pass


def external_search(query: str) -> list[dict]:
    """Cached for a day. Provider trouble means no external matches, not an error."""
    try:
        return (
            cached(
                f"search:{query.upper()}",
                86400,
                lambda: [i.as_dict() for i in providers.search_provider().search_symbol(query) or []] or None,
            )
            or []
        )
    except Exception as e:
        log.warning("symbol search failed: %s", safe_message(e))
        return []


def _as_dict(t: Ticker, tracked: bool = True) -> dict:
    return {
        "symbol": t.symbol,
        "name": t.name,
        "sector": t.sector,
        "exchange": t.exchange,
        "currency": t.currency,
        "tracked": tracked,
    }


def search(db: Session, query: str, limit: int = 10) -> list[dict]:
    query = QUERY_RE.sub("", query).strip()
    if not query:
        return []
    q = query.lower()
    symbol, name = func.lower(Ticker.symbol), func.lower(Ticker.name)
    rows = db.scalars(
        select(Ticker)
        .where(
            Ticker.is_active, or_(symbol.startswith(q, autoescape=True), name.contains(q, autoescape=True))
        )
        .order_by(case((symbol == q, 0), (symbol.startswith(q, autoescape=True), 1), else_=2), Ticker.symbol)
        .limit(limit)
    )
    out = [_as_dict(t) for t in rows]
    if len(out) < 5 and len(query) >= 2:
        known = {r["symbol"] for r in out}
        out += [
            {k: i[k] for k in ("symbol", "name", "sector", "exchange", "currency")} | {"tracked": False}
            for i in external_search(query)
            if i["symbol"] not in known and TICKER_RE.match(i["symbol"])
        ]
    return out[:limit]


def ensure_ticker(db: Session, symbol: str) -> Ticker:
    """The instrument row for a symbol. Unknown symbols are checked with the provider, added, and queued for a
    price backfill and a first signal."""
    symbol = symbol.strip().upper()
    row = db.get(Ticker, symbol)
    if row is not None:
        if not row.is_active:
            row.is_active = True
            db.commit()
            enqueue(db, "backfill_ticker", {"ticker": symbol})
        return row
    if not TICKER_RE.match(symbol) or market_of(symbol) is None:
        raise UnknownTicker(symbol)
    match = next((i for i in external_search(symbol) if i["symbol"] == symbol), None)
    if match is None:
        raise UnknownTicker(symbol)
    if (
        db.scalar(select(func.count()).select_from(Ticker).where(Ticker.is_active)) or 0
    ) >= settings.max_tracked_tickers:
        raise TrackingLimit
    found = Instrument(**match)
    row = Ticker(**found.as_dict(), in_universe=False, is_active=True)
    db.add(row)
    db.commit()
    enqueue(db, "backfill_ticker", {"ticker": symbol})
    return row


def tracked_symbols(db: Session) -> list[str]:
    """What the worker keeps fresh: the training universe plus everything held or watched."""
    used = select(Holding.ticker).union(select(WatchlistItem.ticker))
    return sorted(
        db.scalars(
            select(Ticker.symbol).where(Ticker.is_active, or_(Ticker.in_universe, Ticker.symbol.in_(used)))
        )
    )
