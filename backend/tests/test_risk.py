from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from app.services import risk
from app.services.market_data import COLUMNS, upsert_prices

SECTORS = {"A": "Tech", "B": "Tech", "C": "Energy"}


def _closes(rets: dict[str, np.ndarray]) -> pd.DataFrame:
    idx = pd.bdate_range("2026-01-01", periods=len(next(iter(rets.values()))) + 1).date
    return pd.DataFrame({t: 100 * np.cumprod(np.r_[1, 1 + r]) for t, r in rets.items()}, index=idx)


def test_two_asset_numbers_by_hand():
    """w = (0.6, 0.4), sigma = (2%, 1%), rho = 0.5:
    variance = .36*.0004 + .16*.0001 + 2*.24*.5*.0002 = 0.000208."""
    cov = np.array([[0.0004, 0.0001], [0.0001, 0.0001]])
    w = np.array([0.6, 0.4])
    share = risk.risk_contributions(cov, w)
    assert share == pytest.approx([0.6 * 0.00028 / 0.000208, 0.4 * 0.0001 / 0.000208])
    assert share.sum() == pytest.approx(1)
    var95, _ = risk.parametric_tail(np.sqrt(0.000208), 0.95)
    assert var95 == pytest.approx(1.644854 * 0.0144222, rel=1e-5)


def test_historical_var_is_the_empirical_percentile():
    pnl = np.arange(-50, 51) / 1000  # -5.0% ... +5.0% in 0.1% steps
    var, es = risk.tail_risk(pnl, 0.95)
    assert var == pytest.approx(0.045)
    assert es == pytest.approx(np.mean([0.050, 0.049, 0.048, 0.047, 0.046, 0.045]))


def test_monte_carlo_agrees_with_parametric_and_is_repeatable():
    cov, w = np.array([[0.0004, 0.0001], [0.0001, 0.0001]]), np.array([0.6, 0.4])
    sim = risk.simulate(cov, w)
    assert risk.tail_risk(sim, 0.95)[0] == pytest.approx(
        risk.parametric_tail(np.sqrt(w @ cov @ w), 0.95)[0], rel=0.05
    )
    assert (sim == risk.simulate(cov, w)).all()


def test_full_report():
    rng = np.random.default_rng(1)
    a, c = rng.normal(0, 0.02, 200), rng.normal(0, 0.01, 200)
    closes = _closes({"A": a, "B": a, "C": c})
    r = risk.compute_risk(closes, pd.Series({"A": 500.0, "B": 300.0, "C": 200.0}), SECTORS)
    assert r["total_value"] == 1000 and r["concentration"]["hhi"] == pytest.approx(0.38)
    assert r["concentration"]["largest_ticker"] == "A" and r["concentration"]["top3_share"] == pytest.approx(
        1
    )
    assert r["sector_exposure"][0] == {"sector": "Tech", "share": pytest.approx(0.8)}
    assert sum(x["risk_share"] for x in r["contributions"]) == pytest.approx(1)
    assert sum(x["component_var_95"] for x in r["contributions"]) == pytest.approx(
        r["var"]["parametric"]["95"]["amount"]
    )
    assert r["correlation"]["matrix"][0][1] == pytest.approx(1)  # A and B move together
    assert r["diversification_ratio"] > 1
    for m in risk.METHODS:
        v = r["var"][m]
        assert 0 < v["95"]["pct"] < v["99"]["pct"] and v["95"]["es_pct"] >= v["95"]["pct"]
    assert sum(b["count"] for b in r["histogram"]) == 200


def test_single_holding_has_no_correlation():
    r = risk.compute_risk(
        _closes({"A": np.random.default_rng(0).normal(0, 0.01, 100)}), pd.Series({"A": 10.0}), SECTORS
    )
    assert r["correlation"] is None and r["diversification_ratio"] == pytest.approx(1)
    assert r["contributions"][0]["risk_share"] == pytest.approx(1)


def test_short_history_is_flagged_and_excluded():
    rng = np.random.default_rng(0)
    closes = _closes({"A": rng.normal(0, 0.01, 120), "B": rng.normal(0, 0.01, 120)})
    closes.loc[closes.index[:-20], "B"] = np.nan
    r = risk.compute_risk(closes, pd.Series({"A": 60.0, "B": 40.0}), SECTORS)
    assert r["insufficient_history"] == ["B"] and r["covered_value"] == 60 and r["total_value"] == 100
    only_b = risk.compute_risk(closes[["B"]], pd.Series({"B": 40.0}), SECTORS)
    assert only_b["available"] is False and only_b["concentration"]["largest_share"] == 1


def test_short_gaps_are_filled_and_long_ones_flagged():
    closes = _closes({"A": np.full(100, 0.001), "B": np.tile([0.01, -0.01], 50)})
    closes.iloc[50:53, 1] = np.nan
    rets, short = risk.align_returns(closes)
    assert short == [] and len(rets) == 100
    closes.iloc[-8:, 1] = np.nan
    r = risk.compute_risk(closes, pd.Series({"A": 1.0, "B": 1.0}), SECTORS)
    assert r["stale_prices"] == ["B"]


def seed(db, ticker, n=300, start=100.0, seed=0, vol=0.015):
    close = start * np.exp(np.cumsum(np.random.default_rng(seed).normal(0, vol, n)))
    dates = [date.today() - timedelta(days=n - i) for i in range(n)]
    df = pd.DataFrame(
        {
            "date": dates,
            "open": close,
            "high": close * 1.01,
            "low": close * 0.99,
            "close": close,
            "volume": 1e6,
        }
    )
    upsert_prices(db, ticker, df[COLUMNS])
    return float(close[-1])


def test_risk_endpoint(api, db, bob):
    last = seed(db, "AAPL", seed=1)
    seed(db, "KO", seed=2, vol=0.008)
    pid = api.post("/api/v1/portfolios", json={"name": "P"}).json()["id"]
    url = f"/api/v1/portfolios/{pid}/risk"
    assert api.get(url).status_code == 404  # empty portfolio
    for t in ("AAPL", "KO", "MSFT"):  # MSFT has no prices yet
        api.post(f"/api/v1/portfolios/{pid}/holdings", json={"ticker": t, "quantity": 2, "avg_price": 1})
    body = api.get(url, params={"method": "monte_carlo"}).json()
    assert body["available"] and body["missing_prices"] == ["MSFT"]
    assert sum(b["count"] for b in body["histogram"]) == risk.MC_PATHS
    assert api.get(url, params={"method": "magic"}).status_code == 422
    assert api.get(url, headers=bob).status_code == 404

    over = api.get(f"/api/v1/portfolios/{pid}/overview").json()
    aapl = next(p for p in over["positions"] if p["ticker"] == "AAPL")
    assert aapl["value"] == pytest.approx(2 * last) and aapl["pnl"] == pytest.approx(2 * last - 2)
    assert over["total_value"] == pytest.approx(body["total_value"])
    hist = api.get(f"/api/v1/portfolios/{pid}/history").json()
    assert hist[-1]["value"] == pytest.approx(over["total_value"])
