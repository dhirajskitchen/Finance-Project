"""API server for the browser tests: python -m scripts.e2e_server SESSIONS_FILE

Uses a throwaway database with made-up prices and no outside services, so results don't depend on the market,
the network or anyone's keys. OAuth can't run in a test, so sign-in sessions are created here and their refresh
tokens written to SESSIONS_FILE. Nothing in the app itself knows about this script.
"""

import json
import os
import secrets
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

WORKDIR = Path(tempfile.mkdtemp(prefix="e2e-"))
os.environ.update(
    ENV="dev",
    DATABASE_URL=os.environ.get("E2E_DATABASE_URL", f"sqlite:///{(WORKDIR / 'e2e.db').as_posix()}"),
    FRONTEND_ORIGIN=os.environ.get("E2E_ORIGIN", "http://localhost:4173"),
    JWT_SECRET=secrets.token_hex(32),
    COOKIE_SECURE="false",
    RATE_LIMIT_DEFAULT="2000/minute",
    RATE_LIMIT_AUTH="200/minute",
    **dict.fromkeys(
        ("REDIS_URL", "SENTRY_DSN", "FINNHUB_API_KEY", "GEMINI_API_KEY", "TWELVEDATA_API_KEY", "ADMIN_EMAILS"), ""
    ),
)

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import uvicorn  # noqa: E402

from app.core.db import Base, SessionLocal, engine  # noqa: E402
from app.jobs import compute_signals, seed_universe  # noqa: E402
from app.main import app  # noqa: E402
from app.ml.registry import register_bundled  # noqa: E402
from app.models import Headline, SentimentDaily  # noqa: E402
from app.services import auth, providers  # noqa: E402
from app.services.market_data import upsert_prices  # noqa: E402
from scripts import seed_demo  # noqa: E402


def made_up_prices(seed: int, days: int = 520) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(end=date.today() - timedelta(days=1), periods=days)
    close = 100 * np.exp(np.cumsum(rng.normal(0.0004, 0.015, days)))
    spread = close * rng.uniform(0.002, 0.015, days)
    return pd.DataFrame(
        {
            "date": dates.date,
            "open": close + spread * rng.uniform(-0.5, 0.5, days),
            "high": close + spread,
            "low": close - spread,
            "close": close,
            "volume": rng.integers(1_000_000, 9_000_000, days),
        }
    )


def main(sessions_file: str) -> None:
    nothing = providers.FallbackProvider([])
    for factory in ("market_provider", "quote_provider", "search_provider"):
        setattr(providers, factory, lambda: nothing)
    Base.metadata.create_all(engine)
    tickers = sorted({t for held in seed_demo.PORTFOLIOS.values() for t in held} | set(seed_demo.WATCHLIST))
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        seed_universe(db)
        register_bundled(db)
        for i, t in enumerate(tickers):
            upsert_prices(db, t, made_up_prices(i))
        compute_signals(db, tickers)
        db.add(
            Headline(
                ticker="AAPL",
                text="Apple beats expectations",
                source="Example News",
                url="https://example.com/news/1",
                published_at=now - timedelta(hours=3),
                text_hash="e2e",
                sentiment_label="positive",
                sentiment_score=0.9,
                scored_at=now,
            )
        )
        db.add(
            SentimentDaily(
                ticker="AAPL",
                date=date.today() - timedelta(days=1),
                mean_score=0.9,
                n_headlines=1,
                pos_share=1,
                neg_share=0,
            )
        )
        sessions = {}
        for name in ("owner", "settings", "admin"):
            user = auth.upsert_user(db, "google", name, f"{name}@example.com", name.title())
            user.role = "admin" if name == "admin" else "user"
            db.commit()
            sessions[name] = auth.start_session(db, user.id)
        db.commit()
    seed_demo.main()
    Path(sessions_file).write_text(json.dumps(sessions))
    uvicorn.run(app, port=int(os.environ.get("E2E_API_PORT", "8010")), log_level="warning")


if __name__ == "__main__":
    main(sys.argv[1])
