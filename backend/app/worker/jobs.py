"""Scheduled work. Every function takes a session, is safe to run again, and returns details for job_runs.
Raising marks the run failed; partial failures are reported in the details."""

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import upsert
from app.core.security import utcnow
from app.models import Portfolio, RiskSnapshot, Ticker
from app.services import instruments, providers

log = logging.getLogger("jobs")


def ingest_prices(db: Session, market: str | None = None) -> dict:
    """market: 'india', 'us' or None for everything."""
    from app.jobs import refresh_prices

    tickers = instruments.tracked_symbols(db)
    if market:
        tickers = [t for t in tickers if t.endswith((".NS", ".BO")) == (market == "india")]
    failed = refresh_prices(db, tickers, provider=providers.market_provider())
    if tickers and len(failed) == len(tickers):
        raise RuntimeError("every price refresh failed")
    return {"tickers": len(tickers), "failed": failed}


def ingest_news(db: Session, days: int | None = None, per_day: int | None = None) -> dict:
    from app.services import news

    provider = providers.news_provider()
    if provider is None:
        return {"skipped": "no news API key configured"}
    tickers = instruments.tracked_symbols(db)
    if provider.__class__.__name__ == "FinnhubClient":  # its free tier only covers US companies
        tickers = [t for t in tickers if not t.endswith((".NS", ".BO"))]
    result = news.ingest_news(db, provider, tickers, days=days, per_day=per_day)
    if tickers and len(result["failed"]) == len(tickers):
        raise RuntimeError("every news request failed")
    return {"tickers": len(tickers), **result}


def score_sentiment(db: Session) -> dict:
    from app.services import sentiment

    return {"scored": sentiment.score_headlines(db)}


def build_signals(db: Session, tickers: list[str] | None = None) -> dict:
    from app.jobs import compute_signals

    return compute_signals(db, tickers or instruments.tracked_symbols(db))


def risk_snapshots(db: Session) -> dict:
    from app.services.risk import portfolio_risk

    done, failed = 0, []
    for pid in list(db.scalars(select(Portfolio.id).order_by(Portfolio.id))):
        try:
            p = db.get(Portfolio, pid)
            risk = portfolio_risk(db, p) if p else None
            if risk is None:
                continue
            as_of = risk["as_of"]
            metrics = {k: v for k, v in risk.items() if k not in ("histogram", "as_of")}
            row = {"portfolio_id": pid, "as_of": as_of, "metrics": metrics, "created_at": utcnow()}
            upsert(db, RiskSnapshot, [row], ["portfolio_id", "as_of"])
            db.commit()
            done += 1
        except Exception:
            db.rollback()
            failed.append(pid)
            log.exception("risk snapshot failed for portfolio %s", pid)
    return {"snapshots": done, "failed": failed}


def retrain_model(db: Session) -> dict:
    from app.core.config import settings
    from app.ml.registry import register_candidate
    from app.ml.train import train_model

    booster, meta, report = train_model(settings.signal_horizon)
    return register_candidate(db, booster, meta, report)


def cleanup(db: Session) -> dict:
    from app.services.auth import purge_tokens
    from app.services.sentiment import prune_headlines

    return {"tokens_deleted": purge_tokens(db), "headlines_deleted": prune_headlines(db)}


def backfill_ticker(db: Session, ticker: str) -> dict:
    """History, first signal and recent news for a ticker a user just added."""
    from app.services import market_data, news, sentiment

    rows = market_data.refresh_ticker(db, providers.market_provider(), ticker)
    result = {"ticker": ticker, "bars": rows, **build_signals(db, [ticker])}
    provider = providers.news_provider()
    if provider and not ticker.endswith((".NS", ".BO")) and db.get(Ticker, ticker):
        result["news"] = news.ingest_news(db, provider, [ticker])["added"]
        try:
            sentiment.score_headlines(db, limit=500)
        except Exception:  # prices and the signal are already saved; the next scoring run catches up
            db.rollback()
            log.exception("sentiment scoring failed during backfill")
    return result
