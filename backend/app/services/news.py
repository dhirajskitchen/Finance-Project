"""Headline ingestion: fetch, drop duplicates (same URL, same or nearly the same title), store unscored."""

import hashlib
import logging
import re
import time
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import as_utc
from app.models import Headline, Ticker
from app.services.providers import NewsProvider, safe_message, with_retry
from app.services.providers.base import NewsItem

log = logging.getLogger(__name__)
NEAR_DUPLICATE = 0.8  # Jaccard overlap of title words
DUPLICATE_WINDOW = timedelta(days=3)


def title_words(title: str) -> frozenset[str]:
    return frozenset(re.findall(r"[a-z0-9]+", title.lower()))


def title_hash(title: str) -> str:
    return hashlib.sha256(" ".join(re.findall(r"[a-z0-9]+", title.lower())).encode()).hexdigest()


def _similar(a: frozenset[str], b: frozenset[str]) -> bool:
    return bool(a and b) and len(a & b) / len(a | b) >= NEAR_DUPLICATE


def store_headlines(db: Session, ticker: str, items: list[NewsItem], per_day: int | None = None) -> int:
    """per_day caps how many headlines are kept per calendar day (used to bound large backfills)."""
    items = [i for i in items if len(i.url) <= 1000 and i.url.startswith(("http://", "https://"))]
    if not items:
        return 0
    items.sort(key=lambda i: i.published_at)
    near = db.execute(
        select(Headline.published_at, Headline.text, Headline.text_hash, Headline.url).where(
            Headline.ticker == ticker,
            Headline.published_at >= items[0].published_at - DUPLICATE_WINDOW,
            Headline.published_at <= items[-1].published_at + DUPLICATE_WINDOW,
        )
    ).all()
    recent = [(as_utc(r.published_at), title_words(r.text)) for r in near]
    urls = {r.url for r in near} | set(
        db.scalars(
            select(Headline.url).where(Headline.ticker == ticker, Headline.url.in_([i.url for i in items]))
        )
    )
    hashes = [title_hash(i.title) for i in items]
    seen = set(
        db.scalars(
            select(Headline.text_hash).where(Headline.ticker == ticker, Headline.text_hash.in_(hashes))
        )
    )
    added = 0
    per_date: dict[date, int] = {}
    for item, h in zip(items, hashes, strict=False):
        words, day = title_words(item.title), item.published_at.date()
        if h in seen or item.url in urls or (per_day and per_date.get(day, 0) >= per_day):
            continue
        if any(abs(item.published_at - at) <= DUPLICATE_WINDOW and _similar(words, w) for at, w in recent):
            continue
        db.add(
            Headline(
                ticker=ticker,
                published_at=item.published_at,
                source=item.source[:120],
                text=item.title[:1000],
                url=item.url,
                text_hash=h,
            )
        )
        seen.add(h)
        urls.add(item.url)
        recent.append((item.published_at, words))
        per_date[day] = per_date.get(day, 0) + 1
        added += 1
    db.commit()
    return added


def ingest_news(
    db: Session,
    provider: NewsProvider,
    tickers: list[str],
    days: int | None = None,
    pause: float = 1.1,
    per_day: int | None = None,
) -> dict:
    """Incremental by default: from the newest stored headline (or a week back). `days` forces a backfill,
    fetched in week-sized chunks because providers cap items per response. `pause` keeps us under 60 calls/min."""
    today = date.today()
    added, failed = 0, []
    for t in tickers:
        row = db.get(Ticker, t)
        newest = db.scalar(select(func.max(Headline.published_at)).where(Headline.ticker == t))
        if days:
            start = today - timedelta(days=days)
        else:
            start = max(newest.date() - timedelta(days=1) if newest else date.min, today - timedelta(days=7))
        try:
            while start <= today:
                end = min(start + timedelta(days=6), today)
                items = with_retry(lambda: provider.headlines(t, row.name if row else t, start, end))
                added += store_headlines(db, t, items, per_day)
                start = end + timedelta(days=1)
                time.sleep(pause)
        except Exception as e:
            db.rollback()
            failed.append(t)
            log.warning("%s: news failed: %s", t, safe_message(e))
    return {"added": added, "failed": failed}
