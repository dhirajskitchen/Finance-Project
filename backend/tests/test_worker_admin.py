from datetime import date, timedelta

import httpx
import numpy as np
import pandas as pd
import pytest
from sqlalchemy import select

from app.core import cache
from app.core.config import settings
from app.ml import registry
from app.models import Holding, JobRun, ModelVersion, RiskSnapshot, Signal, Ticker
from app.services import instruments, job_queue, market_data, providers
from app.services.providers import FallbackProvider, TwelveDataProvider
from app.services.providers.base import Instrument, ProviderError, safe_message, with_retry
from app.worker import main as worker
from app.worker.registry import JOBS
from tests.test_risk import seed


class FakeMarket:
    def __init__(self, known=()):
        self.known = {i.symbol: i for i in known}

    def search_symbol(self, query):
        return [i for s, i in self.known.items() if s.startswith(query.upper())]

    def daily_ohlcv(self, ticker, start, end=None):
        n = 400
        close = 50 * np.exp(np.cumsum(np.random.default_rng(3).normal(0, 0.01, n)))
        dates = [date.today() - timedelta(days=n - i) for i in range(n)]
        return pd.DataFrame(
            {
                "date": dates,
                "open": close,
                "high": close * 1.01,
                "low": close * 0.99,
                "close": close,
                "volume": 1e6,
            }
        )

    def latest_quote(self, ticker):
        return {"price": 12.5, "previous_close": 12.0}


@pytest.fixture()
def fake(monkeypatch):
    p = FallbackProvider(
        [
            FakeMarket(
                [
                    Instrument("PLTR", "Palantir", "Technology", exchange="NASDAQ"),
                    Instrument("WIPRO.NS", "Wipro", "Technology", exchange="NSE", currency="INR"),
                ]
            )
        ]
    )
    for f in ("market_provider", "quote_provider", "search_provider"):
        monkeypatch.setattr(providers, f, lambda: p)
    return p


def _drain(db):
    while run := job_queue.claim_next(db):
        worker.execute(db, run)


def test_new_ticker_is_added_backfilled_and_scored(api, db, fake):
    found = api.get("/api/v1/instruments/search?q=plt").json()
    assert found == [
        {
            "symbol": "PLTR",
            "name": "Palantir",
            "sector": "Technology",
            "exchange": "NASDAQ",
            "currency": "USD",
            "tracked": False,
        }
    ]
    pid = api.post("/api/v1/portfolios", json={"name": "P"}).json()["id"]
    url = f"/api/v1/portfolios/{pid}"
    assert (
        api.post(f"{url}/holdings", json={"ticker": "PLTR", "quantity": 1, "avg_price": 1}).status_code == 201
    )
    assert api.get(f"{url}/overview").json()["positions"][0]["price"] is None  # "loading data" in the UI
    assert db.query(JobRun).one().params == {"ticker": "PLTR"}
    _drain(db)
    pos = api.get(f"{url}/overview").json()["positions"][0]
    assert (
        pos["price"] > 0
        and pos["signal"]["action"] in ("buy", "hold", "sell")
        and len(pos["signal"]["drivers"]) == 2
    )
    assert db.query(JobRun).one().status == "success"
    assert "PLTR" in instruments.tracked_symbols(db)
    db.query(Holding).delete()
    assert "PLTR" not in instruments.tracked_symbols(db)  # no longer worth API calls


def test_currency_must_match_and_limits_apply(api, db, fake, monkeypatch):
    pid = api.post("/api/v1/portfolios", json={"name": "P", "base_currency": "USD"}).json()["id"]
    url = f"/api/v1/portfolios/{pid}/holdings"
    r = api.post(url, json={"ticker": "WIPRO.NS", "quantity": 1, "avg_price": 1})
    assert r.status_code == 422 and "INR" in r.json()["error"]["message"]
    monkeypatch.setattr(settings, "max_tracked_tickers", 1)
    assert api.post(url, json={"ticker": "PLTR", "quantity": 1, "avg_price": 1}).status_code == 409
    assert api.post(url, json={"ticker": "VOD.L", "quantity": 1, "avg_price": 1}).status_code == 422


def test_search_ranks_exact_matches_and_escapes_wildcards(api):
    assert api.get("/api/v1/instruments/search?q=t").json()[0]["symbol"] == "T"
    assert api.get("/api/v1/instruments/search?q=apple").json()[0]["symbol"] == "AAPL"
    assert api.get("/api/v1/instruments/search?q=%25").json() == []


def test_quote_prefers_provider_then_last_close(api, db, fake, monkeypatch):
    assert api.get("/api/v1/stocks/AAPL/quote").json()["source"] == "delayed"
    cache.clear()
    monkeypatch.setattr(providers, "quote_provider", lambda: FallbackProvider([]))
    assert api.get("/api/v1/stocks/AAPL/quote").status_code == 404
    last = seed(db, "AAPL")
    q = api.get("/api/v1/stocks/AAPL/quote").json()
    assert q["source"] == "close" and q["price"] == pytest.approx(last)


def test_watchlist(api, db, bob):
    seed(db, "AAPL")
    url = "/api/v1/watchlist"
    assert api.post(url, json={"ticker": "aapl"}).status_code == 201
    assert api.post(url, json={"ticker": "AAPL"}).status_code == 201
    assert api.post(url, json={"ticker": "A;DROP"}).status_code == 422
    rows = api.get(url).json()
    assert len(rows) == 1 and len(rows[0]["sparkline"]) == 30 and rows[0]["price"] > 0
    assert api.get(url, headers=bob).json() == []
    assert api.delete(f"{url}/AAPL", headers=bob).status_code == 404
    assert api.delete(f"{url}/AAPL").status_code == 204 and api.get(url).json() == []


def test_sample_portfolio(api, db):
    seed(db, "AAPL")
    seed(db, "KO")
    body = api.post("/api/v1/portfolios/sample").json()
    assert {h["ticker"] for h in body["holdings"]} == {"AAPL", "KO"}


def test_failed_job_is_recorded_and_does_not_chain(db, monkeypatch):
    def boom(db, **_):
        raise httpx.HTTPStatusError(
            "url?key=SECRET",
            request=httpx.Request("GET", "http://x?key=SECRET"),
            response=httpx.Response(503),
        )

    monkeypatch.setitem(
        worker.JOBS, "ingest_news", worker.JOBS["ingest_news"].__class__(boom, "", then=("score_sentiment",))
    )
    job_queue.enqueue(db, "ingest_news")
    _drain(db)
    run = db.query(JobRun).one()
    db.refresh(run)
    assert run.status == "failed" and run.details == {"error": "HTTP 503"}


def test_queue_reuses_waiting_jobs(db):
    a, b = job_queue.enqueue(db, "cleanup"), job_queue.enqueue(db, "cleanup")
    assert a.id == b.id
    assert (
        job_queue.enqueue(db, "backfill_ticker", {"ticker": "A"}).id
        != job_queue.enqueue(db, "backfill_ticker", {"ticker": "B"}).id
    )
    assert job_queue.claim_next(db).id == a.id
    assert job_queue.enqueue(db, "cleanup").id != a.id  # the first one has started


def test_prices_chain_to_signals_and_snapshots(api, db, fake):
    pid = api.post("/api/v1/portfolios", json={"name": "P"}).json()["id"]
    api.post(f"/api/v1/portfolios/{pid}/holdings", json={"ticker": "AAPL", "quantity": 1, "avg_price": 1})
    db.query(Ticker).filter(Ticker.symbol.not_in(["AAPL", "KO"])).update({"is_active": False})
    db.commit()
    job_queue.enqueue(db, "ingest_prices")
    _drain(db)
    assert [r.job_name for r in db.query(JobRun).order_by(JobRun.id)] == [
        "ingest_prices",
        "build_signals",
        "risk_snapshots",
    ]
    assert db.query(Signal).count() == 2 and db.query(RiskSnapshot).one().metrics["available"]
    JOBS["risk_snapshots"].fn(db)
    assert db.query(RiskSnapshot).count() == 1  # idempotent


def test_admin_endpoints(client, db, admin, alice):
    registry.register_bundled(db)
    seed(db, "AAPL")
    names = [j["name"] for j in client.get("/api/v1/admin/jobs", headers=admin).json()["jobs"]]
    assert "retrain_model" in names and "backfill_ticker" not in names
    assert client.post("/api/v1/admin/jobs/cleanup/run", headers=alice).status_code == 403
    assert client.post("/api/v1/admin/jobs/cleanup/run", headers=admin).json()["status"] == "queued"
    assert client.post("/api/v1/admin/jobs/nope/run", headers=admin).status_code == 404
    s = client.get("/api/v1/admin/stats", headers=admin).json()
    assert s["users"] == 2 and s["models"][0]["is_active"]
    assert {f["exchange"] for f in s["freshness"]} == {"US", "NSE"}


def test_scheduler_covers_every_scheduled_job():
    scheduled = {j.args[0] for j in worker.build_scheduler().get_jobs() if j.args}
    chained = {n for j in JOBS.values() for n in j.then}
    assert scheduled | chained | {"backfill_ticker"} == set(JOBS)


# --- model registry


def _report(loss, base=1.09):
    m = {"accuracy": 0.4, "macro_f1": 0.3, "log_loss": loss, "n": 10}
    hold = {"lightgbm_calibrated": m, **{b: {**m, "log_loss": base} for b in registry.BASELINES}}
    return {
        "holdout": hold,
        "cv": {
            "folds": 1,
            "mean_metrics": {"lightgbm": m, **{b: m for b in registry.BASELINES}},
            "direction": {},
        },
        "holdout_direction": {},
        "calibration_holdout": {"calibrated": {"ece": 0.01, "reliability": []}},
        "data": {"class_balance": {}},
        "sentiment_experiment": {},
        "global_importance": [],
    }


def test_retrained_model_goes_live_only_if_it_does_not_degrade(db):
    registry.register_bundled(db)
    registry.register_bundled(db)  # idempotent
    bundled = registry.active_model(db)
    live = db.query(ModelVersion).one()
    gain = (
        live.baseline_metrics["majority_class"]["holdout"]["log_loss"] - live.metrics["holdout"]["log_loss"]
    )

    def candidate(version, edge):
        meta = {**bundled.meta, "version": version}
        meta.pop("report", None)
        return registry.register_candidate(db, bundled.booster, meta, _report(1.09 - edge))

    assert candidate("worse", gain - 0.01)["promoted"] is False
    assert registry.active_model(db).meta["version"] == bundled.meta["version"]
    assert candidate("better", gain + 0.01)["promoted"] is True
    model = registry.active_model(db)
    assert model.meta["version"] == "better"
    x = np.zeros((1, len(model.meta["features"])))
    assert model.booster.predict(x) == pytest.approx(bundled.booster.predict(x))  # survives the round trip
    assert db.query(ModelVersion).filter_by(is_active=True).count() == 1


def test_model_card_is_public(client):
    body = client.get("/api/v1/models/active").json()
    assert body["metrics"]["global_importance"][0]["label"] and "majority_class" in body["baselines"]


def test_ready(client, db):
    body = client.get("/ready").json()
    assert body["status"] == "ready" and body["data_stale"] is True
    seed(db, "AAPL")
    assert client.get("/ready").json()["data_stale"] is False


# --- providers


def test_fallback_order_and_errors():
    class Down(FakeMarket):
        def daily_ohlcv(self, *a):
            raise httpx.ConnectError("no route")

        def search_symbol(self, q):
            return []

    chain = FallbackProvider([Down(), FakeMarket([Instrument("AB", "A")])], retry_delay=0)
    assert len(chain.daily_ohlcv("A", date.today())) == 400
    assert chain.search_symbol("a")[0].symbol == "AB"
    with pytest.raises(ProviderError, match="ConnectError"):
        FallbackProvider([Down()], retry_delay=0).daily_ohlcv("A", date.today())
    assert FallbackProvider([Down()]).search_symbol("a") == []


def test_retry_only_for_transient_errors():
    calls = []

    def fail(code):
        def f():
            calls.append(code)
            raise httpx.HTTPStatusError(
                "x", request=httpx.Request("GET", "http://x?token=K"), response=httpx.Response(code)
            )

        return f

    for code, n in ((429, 3), (403, 1)):
        calls.clear()
        with pytest.raises(httpx.HTTPStatusError) as e:
            with_retry(fail(code), base_delay=0)
        assert len(calls) == n and "K" not in safe_message(e.value)


def test_twelvedata_maps_indian_symbols_and_errors(respx_mock):
    route = respx_mock.get("https://api.twelvedata.com/time_series").mock(
        return_value=httpx.Response(
            200,
            json={
                "values": [
                    {
                        "datetime": "2026-12-30",
                        "open": "1",
                        "high": "2",
                        "low": "1",
                        "close": "1.5",
                        "volume": "9",
                    }
                ]
            },
        )
    )
    df = TwelveDataProvider("k").daily_ohlcv("TCS.NS", date(2026, 12, 1))
    assert df.iloc[0]["close"] == 1.5 and route.calls[0].request.url.params["exchange"] == "NSE"
    assert "apikey" not in str(route.calls[0].request.url)
    respx_mock.get("https://api.twelvedata.com/time_series").mock(
        return_value=httpx.Response(200, json={"status": "error", "message": "limit"})
    )
    with pytest.raises(ProviderError):
        TwelveDataProvider("k").daily_ohlcv("A", date(2026, 12, 1))


def test_open_session_and_broken_bars_are_dropped():
    from datetime import datetime, timezone

    day = date(2026, 12, 30)
    df = pd.DataFrame(
        {
            "date": [day - timedelta(days=2), day - timedelta(days=1), day],
            "open": 1.0,
            "high": [2.0, 0.5, 2.0],
            "low": 1.0,
            "close": 1.0,
            "volume": 1.0,
        }
    )
    during = market_data.clean_bars("AAPL", df, datetime(2026, 12, 30, 16, 0, tzinfo=timezone.utc))
    after = market_data.clean_bars("AAPL", df, datetime(2026, 12, 30, 21, 30, tzinfo=timezone.utc))
    assert list(during["date"]) == [day - timedelta(days=2)] and day in set(after["date"])


def test_history_is_reloaded_after_a_price_adjustment(db):
    class P(FakeMarket):
        factor, starts = 1.0, []

        def daily_ohlcv(self, ticker, start, end=None):
            self.starts.append(start)
            df = super().daily_ohlcv(ticker, start)
            df[["open", "high", "low", "close"]] *= self.factor
            return df[df["date"] >= start]

    p = P()
    market_data.refresh_ticker(db, p, "AAPL")
    first = market_data.get_prices(db, "AAPL")[0].close
    market_data.refresh_ticker(db, p, "AAPL")
    assert len(p.starts) == 2
    p.factor = 0.99  # a dividend rescales history
    market_data.refresh_ticker(db, p, "AAPL")
    db.expire_all()
    assert len(p.starts) == 4 and market_data.get_prices(db, "AAPL")[0].close == pytest.approx(first * 0.99)


def test_interrupted_job_runs_again_once(db):
    from app.worker.main import recover_interrupted

    def statuses():
        return [r.status for r in db.scalars(select(JobRun).order_by(JobRun.id))]

    db.add(JobRun(job_name="ingest_prices", status="running", params={"market": "us"}))
    db.commit()
    recover_interrupted(db)
    assert statuses() == ["failed", "queued"]
    again = db.scalars(select(JobRun).where(JobRun.status == "queued")).one()
    assert again.params == {"market": "us"}

    again.status = "running"  # and the worker dies again
    db.commit()
    recover_interrupted(db)
    assert statuses() == ["failed", "failed"]
