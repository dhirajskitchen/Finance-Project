"""Run a job by hand: python -m app.jobs <seed|prices|news|sentiment|signals|risk|retrain|cleanup>

The worker (app.worker.main) runs the same functions on a schedule."""

import argparse
import logging
import time

from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.core.universe import UNIVERSE, market
from app.models import Ticker
from app.services.market_data import YFinanceProvider, refresh_ticker
from app.services.providers.base import safe_message

log = logging.getLogger("jobs")


def seed_universe(db: Session) -> None:
    for symbol, name, sector in UNIVERSE:
        exchange, currency = market(symbol)
        db.merge(
            Ticker(
                symbol=symbol,
                name=name,
                sector=sector,
                exchange=exchange,
                currency=currency,
                in_universe=True,
                is_active=True,
            )
        )
    db.commit()


def refresh_prices(db: Session, tickers: list[str], provider=None, pause: float = 0.5) -> list[str]:
    """Returns the tickers that failed so the caller can exit non-zero (scheduled runs then alert)."""
    provider = provider or YFinanceProvider()
    failed = []
    for t in tickers:
        try:
            log.info("%s: %d rows", t, refresh_ticker(db, provider, t))
        except Exception as e:
            db.rollback()
            failed.append(t)
            log.error("%s: refresh failed: %s", t, safe_message(e))
        time.sleep(pause)
    if failed:
        log.error("%d/%d tickers failed: %s", len(failed), len(tickers), ",".join(failed))
    return failed


def compute_signals(db: Session, tickers: list[str]) -> dict:
    from app.services import signal_service

    stored, no_history, failed = 0, [], []
    for t in tickers:
        try:
            sig = signal_service.compute_signal(db, t)
            if sig is None:
                no_history.append(t)
                continue
            signal_service.store_signal(db, sig)
            stored += 1
        except Exception:
            db.rollback()
            failed.append(t)
            log.exception("%s: signal failed", t)
    log.info("signals: %d stored, no history %s, failed %s", stored, no_history, failed)
    return {"signals": stored, "no_history": no_history, "failed": failed}


def main() -> None:
    from app.services import instruments
    from app.worker import jobs as worker_jobs

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "job", choices=["seed", "prices", "news", "sentiment", "signals", "risk", "retrain", "cleanup"]
    )
    ap.add_argument("--tickers", default="", help="comma-separated; prices and signals only")
    ap.add_argument("--days", type=int, help="news only: backfill this many days")
    ap.add_argument("--per-day", type=int, help="news only: keep at most this many headlines per day")
    args = ap.parse_args()
    with SessionLocal() as db:
        seed_universe(db)
        tickers = [t.strip().upper() for t in args.tickers.split(",") if t.strip()]
        tickers = tickers or instruments.tracked_symbols(db)
        if args.job == "prices":
            if refresh_prices(db, tickers):
                raise SystemExit(1)
        elif args.job == "signals":
            compute_signals(db, tickers)
        elif args.job != "seed":
            run = {
                "news": lambda: worker_jobs.ingest_news(db, args.days, args.per_day),
                "sentiment": lambda: worker_jobs.score_sentiment(db),
                "risk": lambda: worker_jobs.risk_snapshots(db),
                "retrain": lambda: worker_jobs.retrain_model(db),
                "cleanup": lambda: worker_jobs.cleanup(db),
            }[args.job]
            log.info("%s: %s", args.job, run())


if __name__ == "__main__":
    main()
