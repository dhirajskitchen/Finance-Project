import pandas as pd
from sqlalchemy import select

from app.core.db import SessionLocal
from app.ml.features import compute_features, make_target, sentiment_features
from app.models import Price, SentimentDaily, Ticker


def load_prices(tickers: list[str] | None = None) -> pd.DataFrame:
    q = select(Price.ticker, Price.date, Price.high, Price.low, Price.close, Price.volume)
    if tickers:
        q = q.where(Price.ticker.in_(tickers))
    else:  # train on the fixed universe only, not on whatever users happen to hold
        q = q.join(Ticker, Ticker.symbol == Price.ticker).where(Ticker.in_universe)
    with SessionLocal() as db:
        df = pd.read_sql(q.order_by(Price.ticker, Price.date), db.connection())
    df["date"] = pd.to_datetime(df["date"])
    return df


def load_sentiment() -> pd.DataFrame:
    q = select(
        SentimentDaily.ticker, SentimentDaily.date, SentimentDaily.mean_score, SentimentDaily.n_headlines
    )
    with SessionLocal() as db:
        return pd.read_sql(q.order_by(SentimentDaily.ticker, SentimentDaily.date), db.connection())


def build_dataset(
    prices: pd.DataFrame, horizon: int, k: float = 0.5, sentiment: pd.DataFrame | None = None
) -> pd.DataFrame:
    """Pooled feature table for all tickers: one row per (ticker, date) with features, forward return, label.
    Rows whose label can't be computed (the last `horizon` days) are dropped."""
    parts = []
    news = dict(list(sentiment.groupby("ticker"))) if sentiment is not None and len(sentiment) else {}
    for ticker, g in prices.groupby("ticker"):
        feats = compute_features(g)
        fwd, label = make_target(g, feats, horizon, k)
        part = feats.join(sentiment_features(feats.index, news.get(ticker))).assign(
            ticker=ticker, fwd_ret=fwd, label=label
        )
        parts.append(part.dropna(subset=["label"] + list(feats.columns[:1])))
    out = pd.concat(parts).reset_index().rename(columns={"index": "date"})
    out["label"] = out["label"].astype(int)
    return out.sort_values(["date", "ticker"]).reset_index(drop=True)
