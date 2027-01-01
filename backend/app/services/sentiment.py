"""FinBERT scoring and daily aggregation. Scoring runs in the worker only; the API reads stored rows."""

import logging
from collections.abc import Callable
from datetime import date, datetime, timedelta
from functools import lru_cache

import pandas as pd
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import upsert
from app.core.security import as_utc, utcnow
from app.models import Headline, SentimentDaily
from app.services.providers.base import session_close

log = logging.getLogger(__name__)
Scorer = Callable[[list[str]], list[tuple[str, float]]]


def trading_day(published_at: datetime, ticker: str) -> date:
    """First trading day whose close comes after the headline.

    News after the close belongs to the next day, and weekend news to Monday, so features at day t never see
    anything published after that day's close. Exchange holidays are handled when joining to actual price
    dates (see ml.features.sentiment_features).
    """
    tz, close = session_close(ticker)
    local = as_utc(published_at).astimezone(tz)
    day = local.date() + timedelta(days=1 if local.time() >= close else 0)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


@lru_cache(maxsize=1)
def _finbert():
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    tok = AutoTokenizer.from_pretrained(settings.finbert_model)
    model = AutoModelForSequenceClassification.from_pretrained(settings.finbert_model).eval()
    return torch, tok, model, {i: label.lower() for i, label in model.config.id2label.items()}


def finbert_scorer(texts: list[str]) -> list[tuple[str, float]]:
    """(label, P(positive) - P(negative)) per headline."""
    torch, tok, model, labels = _finbert()
    idx = {label: i for i, label in labels.items()}
    with torch.inference_mode():
        enc = tok(texts, padding=True, truncation=True, max_length=64, return_tensors="pt")
        probs = model(**enc).logits.softmax(-1)
    score = (probs[:, idx["positive"]] - probs[:, idx["negative"]]).tolist()
    return [(labels[int(i)], float(s)) for i, s in zip(probs.argmax(-1), score, strict=False)]


def score_headlines(db: Session, scorer: Scorer = finbert_scorer, batch: int = 64, limit: int = 20000) -> int:
    """Score everything unscored, newest first, then rebuild the affected daily rows."""
    rows = list(
        db.scalars(
            select(Headline)
            .where(Headline.scored_at.is_(None))
            .order_by(Headline.published_at.desc())
            .limit(limit)
        )
    )
    touched: set[str] = set()
    for i in range(0, len(rows), batch):
        # Similar lengths in one batch means less padding to compute
        chunk = sorted(rows[i : i + batch], key=lambda h: len(h.text))
        for h, (label, score) in zip(chunk, scorer([h.text for h in chunk]), strict=False):
            h.sentiment_label, h.sentiment_score, h.scored_at = label, score, utcnow()
            touched.add(h.ticker)
        db.commit()
    for t in sorted(touched):
        rebuild_daily(db, t)
    return len(rows)


def rebuild_daily(db: Session, ticker: str) -> None:
    rows = db.execute(
        select(Headline.published_at, Headline.sentiment_label, Headline.sentiment_score).where(
            Headline.ticker == ticker, Headline.sentiment_score.is_not(None)
        )
    ).all()
    if not rows:
        return
    df = pd.DataFrame(rows, columns=["at", "label", "score"])
    df["date"] = [trading_day(a, ticker) for a in df["at"]]
    out = [
        {
            "ticker": ticker,
            "date": d,
            "mean_score": float(g["score"].mean()),
            "n_headlines": len(g),
            "pos_share": float((g["label"] == "positive").mean()),
            "neg_share": float((g["label"] == "negative").mean()),
        }
        for d, g in df.groupby("date")
    ]
    # The oldest day may have lost part of its headlines to pruning; keep the row computed when all were there
    oldest = min(r["date"] for r in out)
    earlier = db.scalar(
        select(func.count())
        .select_from(SentimentDaily)
        .where(SentimentDaily.ticker == ticker, SentimentDaily.date < oldest)
    )
    if earlier:
        out = [r for r in out if r["date"] > oldest]
    upsert(db, SentimentDaily, out, ["ticker", "date"])
    db.commit()


def prune_headlines(db: Session) -> int:
    cutoff = utcnow() - timedelta(days=settings.headline_retention_days)
    n = db.execute(delete(Headline).where(Headline.published_at < cutoff)).rowcount
    db.commit()
    return n


def daily_frame(db: Session, ticker: str) -> pd.DataFrame:
    rows = db.execute(
        select(SentimentDaily.date, SentimentDaily.mean_score, SentimentDaily.n_headlines)
        .where(SentimentDaily.ticker == ticker)
        .order_by(SentimentDaily.date)
    ).all()
    return pd.DataFrame(rows, columns=["date", "mean_score", "n_headlines"])


def recent_mean(db: Session, ticker: str, days: int = 7) -> dict | None:
    """Headline-weighted mean over the last week of news, for badges and the summary."""
    rows = db.execute(
        select(SentimentDaily.mean_score, SentimentDaily.n_headlines).where(
            SentimentDaily.ticker == ticker, SentimentDaily.date >= date.today() - timedelta(days=days)
        )
    ).all()
    n = sum(r.n_headlines for r in rows)
    return {"score": sum(r.mean_score * r.n_headlines for r in rows) / n, "n_headlines": n} if n else None


def sentiment_series(db: Session, ticker: str, start: date | None, limit: int = 20) -> dict:
    q = select(SentimentDaily).where(SentimentDaily.ticker == ticker)
    if start:
        q = q.where(SentimentDaily.date >= start)
    daily = db.scalars(q.order_by(SentimentDaily.date))
    heads = db.scalars(
        select(Headline).where(Headline.ticker == ticker).order_by(Headline.published_at.desc()).limit(limit)
    )
    return {
        "ticker": ticker,
        "daily": [
            {
                "date": d.date,
                "mean_score": d.mean_score,
                "n_headlines": d.n_headlines,
                "pos_share": d.pos_share,
                "neg_share": d.neg_share,
            }
            for d in daily
        ],
        "headlines": [
            {
                "title": h.text,
                "source": h.source,
                "url": h.url,
                "published_at": as_utc(h.published_at),
                "label": h.sentiment_label,
                "score": h.sentiment_score,
            }
            for h in heads
        ],
        "last_available": db.scalar(
            select(func.max(SentimentDaily.date)).where(SentimentDaily.ticker == ticker)
        ),
    }
