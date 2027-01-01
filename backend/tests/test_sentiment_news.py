from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from app.ml.features import SENTIMENT_FEATURES, sentiment_features
from app.models import Headline, SentimentDaily
from app.services import news, sentiment
from app.services.providers.base import NewsItem

UTC = timezone.utc


@pytest.mark.parametrize(
    "when,ticker,expected",
    [
        (datetime(2026, 7, 1, 19, 59, tzinfo=UTC), "AAPL", date(2026, 7, 1)),  # 15:59 New York
        (datetime(2026, 7, 1, 20, 0, tzinfo=UTC), "AAPL", date(2026, 7, 2)),  # at the close: next day
        (datetime(2026, 1, 7, 20, 30, tzinfo=UTC), "AAPL", date(2026, 1, 7)),  # winter time: 15:30
        (datetime(2026, 7, 3, 21, 0, tzinfo=UTC), "AAPL", date(2026, 7, 6)),  # Friday evening: Monday
        (datetime(2026, 7, 4, 12, 0, tzinfo=UTC), "AAPL", date(2026, 7, 6)),  # Saturday
        (datetime(2026, 7, 1, 10, 30, tzinfo=UTC), "TCS.NS", date(2026, 7, 2)),  # 16:00 in Mumbai
    ],
)
def test_news_counts_from_the_first_close_after_it(when, ticker, expected):
    assert sentiment.trading_day(when, ticker) == expected


def _item(title, url, at=datetime(2026, 7, 1, 15, tzinfo=UTC)):
    return NewsItem(title=title, url=url, source="S", published_at=at)


def test_duplicates_by_url_title_and_near_title(db):
    items = [
        _item("Apple beats earnings estimates in record third quarter", "https://x/1"),
        _item("Apple beats earnings estimates in record third quarter!", "https://x/2"),  # same words
        _item("Apple beats earnings estimates in a record third quarter", "https://x/3"),  # nearly the same
        _item("Something else entirely", "https://x/1"),  # same URL
        _item("Apple opens a store in Pune", "https://x/5"),
        _item("Bad link", "javascript:alert(1)"),
    ]
    assert news.store_headlines(db, "AAPL", items) == 2
    assert news.store_headlines(db, "AAPL", items) == 0
    later = _item(
        "Apple beats earnings estimates in a record third quarter",
        "https://x/9",
        datetime(2026, 10, 1, tzinfo=UTC),
    )
    assert news.store_headlines(db, "AAPL", [later]) == 1  # a similar story months later is a new one
    assert news.store_headlines(db, "MSFT", items[:1]) == 1


def test_ingest_continues_after_a_failure(db):
    class P:
        def headlines(self, ticker, name, start, end):
            if ticker == "AAPL":
                raise RuntimeError("blocked")
            return [_item(f"{name} news", "https://x/1")]

    assert news.ingest_news(db, P(), ["AAPL", "MSFT"], pause=0) == {"added": 1, "failed": ["AAPL"]}


def test_scoring_and_daily_aggregation(db):
    items = [
        _item("good one", "https://x/1"),
        _item("bad thing", "https://x/2"),
        _item("good again after close", "https://x/3", datetime(2026, 7, 1, 21, tzinfo=UTC)),
    ]
    news.store_headlines(db, "AAPL", items)
    scorer = lambda ts: [("positive", 0.8) if "good" in t else ("negative", -0.4) for t in ts]  # noqa: E731
    assert sentiment.score_headlines(db, scorer) == 3
    assert sentiment.score_headlines(db, scorer) == 0
    rows = {r.date: r for r in db.query(SentimentDaily).all()}
    assert rows[date(2026, 7, 1)].mean_score == pytest.approx(0.2)
    assert rows[date(2026, 7, 1)].pos_share == rows[date(2026, 7, 1)].neg_share == 0.5
    assert rows[date(2026, 7, 2)].n_headlines == 1


def test_pruning_does_not_rewrite_history(db):
    for i, d in enumerate((1, 1, 2)):
        news.store_headlines(
            db,
            "AAPL",
            [_item(f"story number {i} {'abc'[i]}", f"https://x/{i}", datetime(2026, 7, d, 12, tzinfo=UTC))],
        )
    sentiment.score_headlines(db, lambda ts: [("neutral", 0.1)] * len(ts))
    sentiment.prune_headlines(db)  # all are newer than the cutoff or all older, depending on today's date
    db.query(Headline).filter(Headline.url == "https://x/0").delete()
    db.query(SentimentDaily).filter_by(date=date(2026, 7, 1)).update({"n_headlines": 99})
    db.add(
        SentimentDaily(
            ticker="AAPL", date=date(2026, 6, 30), mean_score=0, n_headlines=1, pos_share=0, neg_share=0
        )
    )
    db.commit()
    sentiment.rebuild_daily(db, "AAPL")
    db.expire_all()
    assert db.query(SentimentDaily).filter_by(date=date(2026, 7, 1)).one().n_headlines == 99


def test_sentiment_features():
    days = pd.DatetimeIndex(["2026-07-01", "2026-07-02", "2026-07-06", "2026-07-07"])  # 3 July: holiday
    daily = pd.DataFrame(
        {
            "date": [date(2026, 7, 2), date(2026, 7, 3), date(2026, 7, 6), date(2026, 7, 8)],
            "mean_score": [0.5, 1.0, 0.0, 0.9],
            "n_headlines": [2, 1, 1, 5],
        }
    )
    f = sentiment_features(days, daily)
    assert list(f.columns) == SENTIMENT_FEATURES
    assert f.iloc[0].isna().all()  # before coverage: unknown, not neutral
    assert f.loc["2026-07-02", "n_headlines"] == 2 and f.loc["2026-07-02", "sent_1d"] == 0.5
    assert f.loc["2026-07-06", "sent_1d"] == pytest.approx(0.5)  # holiday news joins the next session
    assert f.loc["2026-07-07", "sent_1d"] == 0 and f.loc["2026-07-07", "n_headlines"] == 0  # a quiet day
    assert f.loc["2026-07-07", "sent_3d"] == pytest.approx((1.0 + 1.0) / 4)  # 8 July isn't visible yet
    assert sentiment_features(days, None).isna().all().all()


def test_sentiment_features_do_not_see_the_future():
    days = pd.bdate_range("2026-01-01", periods=40)
    rng = np.random.default_rng(0)
    daily = pd.DataFrame(
        {"date": days.date, "mean_score": rng.normal(size=40), "n_headlines": rng.integers(1, 9, 40)}
    )
    changed = daily.copy()
    changed.loc[25:, ["mean_score", "n_headlines"]] = [-9.0, 77]
    a, b = sentiment_features(days, daily), sentiment_features(days, changed)
    pd.testing.assert_frame_equal(a.iloc[:25], b.iloc[:25])


def test_sentiment_endpoint(api, db):
    at = datetime.now(UTC) - timedelta(days=3)
    news.store_headlines(db, "AAPL", [_item("good", "https://x/1", at)])
    sentiment.score_headlines(db, lambda ts: [("positive", 0.9)] * len(ts))
    body = api.get("/api/v1/stocks/AAPL/sentiment?range=1m").json()
    assert body["headlines"][0]["label"] == "positive" and body["daily"][0]["n_headlines"] == 1
    empty = api.get("/api/v1/stocks/MSFT/sentiment").json()
    assert empty["daily"] == [] and empty["last_available"] is None
