import logging
from datetime import date, datetime, timedelta, timezone

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import upsert
from app.models import Price
from app.services.providers.base import COLUMNS, MarketDataProvider, session_close  # noqa: F401
from app.services.providers.finnhub import FinnhubClient  # noqa: F401
from app.services.providers.yfinance_ import YFinanceProvider  # noqa: F401

log = logging.getLogger(__name__)


def clean_bars(ticker: str, df: pd.DataFrame, now: datetime | None = None) -> pd.DataFrame:
    """Drop today's bar while the session is still open (it would change after signals were computed from it)
    and bars no real market produces."""
    if df.empty:
        return df
    tz, close = session_close(ticker)
    local = (now or datetime.now(timezone.utc)).astimezone(tz)
    if local.time() < close:
        df = df[df["date"] < local.date()]
    ok = (df[["open", "high", "low", "close"]] > 0).all(axis=1) & (df["high"] >= df["low"] * 0.999)
    if (~ok).any():
        log.warning("%s: dropped %d invalid bars", ticker, int((~ok).sum()))
    return df[ok]


def _readjusted(db: Session, ticker: str, df: pd.DataFrame, last: date) -> bool:
    """A dividend or split rescales all adjusted history. It shows up as overlapping bars that no longer match
    the cached ones; the newest cached bar is skipped because volume and close can still be revised."""
    cached = {p.date: p.close for p in get_prices(db, ticker, df["date"].min()) if p.date < last}
    drift = [abs(c / cached[d] - 1) for d, c in zip(df["date"], df["close"], strict=False) if d in cached]
    return bool(drift) and min(drift) > 0.0005


def upsert_prices(db: Session, ticker: str, df: pd.DataFrame) -> int:
    """Idempotent insert-or-update of daily bars. Returns number of rows written."""
    if df.empty:
        return 0
    rows = [
        {
            "ticker": ticker,
            "date": r.date,
            "open": float(r.open),
            "high": float(r.high),
            "low": float(r.low),
            "close": float(r.close),
            "volume": None if pd.isna(r.volume) else float(r.volume),
        }
        for r in df.itertuples()
    ]
    upsert(db, Price, rows, ["ticker", "date"])
    db.commit()
    return len(rows)


def latest_price_date(db: Session, ticker: str) -> date | None:
    return db.scalar(select(Price.date).where(Price.ticker == ticker).order_by(Price.date.desc()).limit(1))


def get_prices(db: Session, ticker: str, start: date | None = None) -> list[Price]:
    q = select(Price).where(Price.ticker == ticker)
    if start:
        q = q.where(Price.date >= start)
    return list(db.scalars(q.order_by(Price.date)))


def refresh_ticker(db: Session, provider: MarketDataProvider, ticker: str, backfill_years: int = 8) -> int:
    """Fetch only what's missing (full backfill if nothing cached); called from jobs, not the request path."""
    last = latest_price_date(db, ticker)
    full = date.today() - timedelta(days=365 * backfill_years)
    df = clean_bars(ticker, provider.daily_ohlcv(ticker, last - timedelta(days=5) if last else full))
    if last and not df.empty and _readjusted(db, ticker, df, last):
        log.info("%s: adjusted prices changed, reloading history", ticker)
        df = clean_bars(ticker, provider.daily_ohlcv(ticker, full))
    n = upsert_prices(db, ticker, df)
    # Providers like yfinance return an empty frame on throttling, so "no rows" is only fine when the cache is
    # already current (weekends/holidays); otherwise treat it as a failed refresh instead of a silent success
    if n == 0 and (last is None or (date.today() - last).days > settings.stale_after_days):
        raise RuntimeError(f"{ticker}: provider returned no data and cache is stale (last bar {last})")
    return n
