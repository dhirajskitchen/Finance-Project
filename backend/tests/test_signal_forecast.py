from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from app.core.config import settings
from app.ml.features import compute_features
from app.ml.registry import load_bundled
from app.models import Signal
from app.services import market_data, signal_service
from app.services.market_data import upsert_prices


def _seed(db, ticker="AAPL", n=700, seed=0):
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(rng.normal(0.0004, 0.014, n)))
    end = date(2026, 11, 18)
    dates = [end - timedelta(days=n - 1 - i) for i in range(n)]
    df = pd.DataFrame(
        {
            "date": dates,
            "open": close,
            "high": close * 1.01,
            "low": close * 0.99,
            "close": close,
            "volume": rng.integers(1_000_000, 5_000_000, n).astype(float),
        }
    )
    upsert_prices(db, ticker, df[market_data.COLUMNS])
    return df


def test_signal_endpoint_shape(api, db):
    _seed(db)
    r = api.get("/api/v1/stocks/aapl/signal")
    assert r.status_code == 200
    body = r.json()
    assert body["ticker"] == "AAPL" and body["date"] == "2026-11-18"
    assert body["horizon_days"] == settings.signal_horizon
    assert body["action"] == signal_service.to_action(body["probabilities"])
    assert set(body["probabilities"]) == {"down", "flat", "up"}
    assert sum(body["probabilities"].values()) == pytest.approx(1.0, abs=1e-6)
    assert body["probability"] == body["probabilities"][signal_service.ACTION_CLASS[body["action"]]]
    assert "not financial advice" in body["disclaimer"].lower()


def test_signal_404s(api, db):
    assert api.get("/api/v1/stocks/ZZZZ/signal").status_code == 404  # unsupported
    assert api.get("/api/v1/stocks/MSFT/signal").status_code == 404  # no prices cached
    _seed(db, "KO", n=100)  # too little history for the 200-day features
    assert api.get("/api/v1/stocks/KO/signal").status_code == 404


def test_truncated_lookback_gives_same_features_as_full_history(db):
    """Serving only loads the last ~260 rows; features must equal those computed over the whole history."""
    full = _seed(db, n=1500)
    serving = signal_service.recent_price_frame(db, "AAPL")
    assert len(serving) < len(full)
    a = compute_features(full.assign(date=pd.to_datetime(full["date"]))).iloc[-1]
    b = compute_features(serving.assign(date=pd.to_datetime(serving["date"]))).iloc[-1]
    pd.testing.assert_series_equal(a, b, check_names=False, rtol=1e-6)


def test_stored_signal_is_served_and_stale_version_is_recomputed(api, db):
    _seed(db)
    sig = signal_service.compute_signal(db, "AAPL")
    signal_service.store_signal(db, sig)
    signal_service.store_signal(db, sig)  # idempotent upsert
    assert db.query(Signal).count() == 1

    row = db.query(Signal).one()
    marker = {"down": 0.1, "flat": 0.777, "up": 0.123}  # proves the endpoint reads the stored row
    row.probabilities = marker
    db.commit()
    assert api.get("/api/v1/stocks/AAPL/signal").json()["probabilities"] == marker

    row.model_version = "old-model"
    db.commit()
    assert api.get("/api/v1/stocks/AAPL/signal").json()["probabilities"] != marker  # recomputed


def test_signal_job_stores_all_with_history(db):
    from app.jobs import compute_signals

    _seed(db, "AAPL")
    _seed(db, "KO", n=100)
    compute_signals(db, ["AAPL", "KO", "MSFT"])
    assert [s.ticker for s in db.query(Signal).all()] == ["AAPL"]


def test_forecast_endpoint(api, db):
    _seed(db)
    r = api.get("/api/v1/stocks/AAPL/forecast")
    assert r.status_code == 200
    body = r.json()
    assert len(body["forecast"]) == settings.signal_horizon
    assert all(p["naive"] == body["last_close"] for p in body["forecast"])
    ev = body["evaluation"]
    assert ev["window_days"] == 60 and ev["ets"]["mae"] > 0 and ev["naive"]["mae"] > 0
    assert ev["naive"]["direction_accuracy"] is None
    assert 0 <= ev["ets"]["direction_accuracy"] <= 1
    assert ev["ets_beats_naive"] == (ev["ets"]["mae"] < ev["naive"]["mae"])
    dates = [p["date"] for p in body["forecast"]]
    assert dates == sorted(dates) and dates[0] > body["last_date"]


def test_forecast_needs_history(api, db):
    _seed(db, "KO", n=50)
    assert api.get("/api/v1/stocks/KO/forecast").status_code == 404
    assert api.get("/api/v1/stocks/ZZZZ/forecast").status_code == 404


def test_shipped_model_artifacts_are_consistent():
    m = load_bundled(settings.signal_horizon)
    from app.ml.features import CLASSES, FEATURES, SENTIMENT_FEATURES

    assert m.meta["features"] in (FEATURES, FEATURES + SENTIMENT_FEATURES) and m.meta["classes"] == CLASSES
    assert m.booster.num_feature() == len(m.meta["features"])


def test_forecast_bands_widen_with_time(api, db):
    _seed(db)
    f = api.get("/api/v1/stocks/AAPL/forecast").json()["forecast"]
    for p in f:
        assert p["lower95"] < p["lower80"] < p["ets"] < p["upper80"] < p["upper95"]
    assert f[-1]["upper95"] - f[-1]["lower95"] > f[0]["upper95"] - f[0]["lower95"]


def test_explanation_matches_shap_library(api, db):
    import shap

    _seed(db)
    sig = signal_service.compute_signal(db, "AAPL")
    model = load_bundled(settings.signal_horizon)
    x = pd.DataFrame([sig["features"]])[model.meta["features"]].astype(float)
    reference = np.asarray(shap.TreeExplainer(model.booster).shap_values(x))  # (1, features, classes)
    mine = np.array([[f["shap"][c] for c in ("down", "flat", "up")] for f in sig["shap"]["features"]])
    np.testing.assert_allclose(mine, reference[0], atol=1e-6)
    # Contributions plus the base value add up to the model's raw score
    raw = model.booster.predict(x, raw_score=True)[0]
    total = mine.sum(axis=0) + [sig["shap"]["base"][c] for c in ("down", "flat", "up")]
    np.testing.assert_allclose(total, raw, atol=1e-6)


def test_explain_endpoint(api, db):
    _seed(db)
    sig = api.get("/api/v1/stocks/AAPL/signal").json()
    body = api.get("/api/v1/stocks/AAPL/explain").json()
    assert body["prediction"] == sig["action"] and len(body["contributions"]) == 6
    sizes = [abs(c["shap"]) for c in body["contributions"]]
    assert sizes == sorted(sizes, reverse=True)
    assert all(c["caption"] and c["lean"] in ("buy", "sell") for c in body["contributions"])
    assert api.get("/api/v1/stocks/MSFT/explain").status_code == 404


def test_action_thresholds():
    act = lambda d, u: signal_service.to_action({"down": d, "flat": 1 - d - u, "up": u})  # noqa: E731
    b, s = settings.buy_threshold, settings.sell_threshold
    assert act(0.1, b) == "buy" and act(s, 0.2) == "sell" and act(s - 0.01, b - 0.01) == "hold"
    assert act(s + 0.1, b + 0.05) == "sell"  # both clear: the wider margin wins


def test_every_feature_has_a_caption():
    from app.ml.features import FEATURES, SENTIMENT_FEATURES
    from app.services.explain import TEMPLATES

    assert set(TEMPLATES) == set(FEATURES + SENTIMENT_FEATURES)
    for _, _, rule in TEMPLATES.values():
        assert all(rule(v) for v in (-5.0, 0.0, 0.5, 5.0, 90.0))


def test_calibration_fixes_overconfidence():
    from app.ml.calibration import apply_platt, fit_platt

    rng = np.random.default_rng(0)
    true = rng.dirichlet([3, 4, 3], 6000)
    y = np.array([rng.choice(3, p=p) for p in true])
    sharp = true**2.5 / (true**2.5).sum(axis=1, keepdims=True)
    fixed = apply_platt(sharp[3000:], fit_platt(y[:3000], sharp[:3000]))
    loss = lambda p: -np.log(p[np.arange(3000), y[3000:]]).mean()  # noqa: E731
    assert loss(fixed) < loss(sharp[3000:]) and fixed.sum(axis=1) == pytest.approx(1)
