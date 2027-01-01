from datetime import date

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import upsert
from app.ml.calibration import apply_platt
from app.ml.features import CLASSES, MIN_HISTORY, SENTIMENT_FEATURES, compute_features, sentiment_features
from app.ml.registry import active_model
from app.models import Price, Signal
from app.services.explain import contributions
from app.services.sentiment import daily_frame

ACTION_CLASS = {"sell": "down", "hold": "flat", "buy": "up"}
# Longest lookback plus warm-up for the recursive indicators (EMA/Wilder RSI): their memory decays below ~1e-9
# after ~300 rows, so serving features match those computed over the full history used in training
LOOKBACK_ROWS = MIN_HISTORY + 300


def to_action(probabilities: dict[str, float]) -> str:
    """Buy or Sell when that side clears its threshold (the wider margin wins), otherwise Hold."""
    buy = probabilities["up"] - settings.buy_threshold
    sell = probabilities["down"] - settings.sell_threshold
    if max(buy, sell) < 0:
        return "hold"
    return "buy" if buy >= sell else "sell"


def recent_price_frame(db: Session, ticker: str) -> pd.DataFrame:
    rows = db.execute(
        select(Price.date, Price.high, Price.low, Price.close, Price.volume)
        .where(Price.ticker == ticker)
        .order_by(Price.date.desc())
        .limit(LOOKBACK_ROWS)
    ).all()
    df = pd.DataFrame(rows, columns=["date", "high", "low", "close", "volume"])
    return df.sort_values("date").reset_index(drop=True)


def compute_signal(db: Session, ticker: str) -> dict | None:
    """Score and explain the latest cached bar. None when there isn't enough history for the features."""
    prices = recent_price_frame(db, ticker)
    if len(prices) < MIN_HISTORY + 1:
        return None
    model = active_model(db)
    columns = model.meta["features"]
    feats = compute_features(prices)
    if set(SENTIMENT_FEATURES) & set(columns):
        feats = feats.join(sentiment_features(feats.index, daily_frame(db, ticker)))
    last = feats.iloc[[-1]][columns]
    if last["rsi_14"].isna().any():
        return None
    proba = apply_platt(np.asarray(model.booster.predict(last)), model.meta.get("calibration"))[0]
    # pred_contrib is LightGBM's built-in TreeSHAP: the same values as shap.TreeExplainer (checked in the
    # tests) without shipping the shap package. One block per class: a value per feature, then the base value.
    contrib = np.asarray(model.booster.predict(last, pred_contrib=True)).reshape(len(CLASSES), -1)
    values = {c: (None if pd.isna(v) else float(v)) for c, v in last.iloc[0].items()}
    return {
        "ticker": ticker,
        "date": prices["date"].iloc[-1],
        "prediction": CLASSES[int(np.argmax(proba))],
        "probabilities": {c: float(p) for c, p in zip(CLASSES, proba, strict=False)},
        "model_version": model.meta["version"],
        "features": values,
        "shap": {
            "base": {c: float(contrib[i, -1]) for i, c in enumerate(CLASSES)},
            "features": [
                {
                    "feature": f,
                    "value": values[f],
                    "shap": {c: float(contrib[i, j]) for i, c in enumerate(CLASSES)},
                }
                for j, f in enumerate(columns)
            ],
        },
    }


def store_signal(db: Session, sig: dict) -> None:
    upsert(
        db,
        Signal,
        [
            {
                "ticker": sig["ticker"],
                "date": sig["date"],
                "model_version": sig["model_version"],
                "prediction": sig["prediction"],
                "probability": sig["probabilities"][sig["prediction"]],
                "probabilities": sig["probabilities"],
                "features": sig["features"],
                "shap_json": sig["shap"],
            }
        ],
        ["ticker", "date", "model_version"],
    )
    db.commit()


def _public(sig: dict) -> dict:
    """Shape shared by the signal and explain endpoints. The action is derived from thresholds at read time, so
    a config change applies at once; the explanation covers the class behind that action."""
    action = to_action(sig["probabilities"])
    explained = ACTION_CLASS[action]
    return {
        "ticker": sig["ticker"],
        "date": sig["date"],
        "horizon_days": settings.signal_horizon,
        "prediction": sig["prediction"],
        "action": action,
        "probability": sig["probabilities"][explained],
        "probabilities": sig["probabilities"],
        "model_version": sig["model_version"],
        "explained_class": explained,
        "shap": sig["shap"],
    }


def _from_row(row: Signal) -> dict:
    return _public(
        {
            "ticker": row.ticker,
            "date": row.date,
            "prediction": row.prediction,
            "probabilities": row.probabilities,
            "model_version": row.model_version,
            "shap": row.shap_json,
        }
    )


def latest_signal(db: Session, ticker: str) -> dict | None:
    """Prefer the row the worker stored; score on the fly if the newest bar hasn't been scored by this model."""
    last_bar: date | None = db.scalar(
        select(Price.date).where(Price.ticker == ticker).order_by(Price.date.desc()).limit(1)
    )
    if last_bar is None:
        return None
    version = active_model(db).meta["version"]
    row = db.scalar(
        select(Signal).where(
            Signal.ticker == ticker, Signal.date == last_bar, Signal.model_version == version
        )
    )
    if row is not None and row.probabilities and row.shap_json:
        return _from_row(row)
    sig = compute_signal(db, ticker)
    return _public(sig) if sig else None


def stored_signals(db: Session, tickers: list[str]) -> dict[str, dict]:
    """Newest stored signal per ticker for tables and badges; tickers never scored are absent."""
    if not tickers:
        return {}
    version = active_model(db).meta["version"]
    rows = db.scalars(
        select(Signal)
        .where(Signal.ticker.in_(tickers), Signal.model_version == version, Signal.shap_json.is_not(None))
        .order_by(Signal.ticker, Signal.date.desc())
        .distinct(Signal.ticker)
        if db.get_bind().dialect.name == "postgresql"
        else select(Signal)
        .where(Signal.ticker.in_(tickers), Signal.model_version == version, Signal.shap_json.is_not(None))
        .order_by(Signal.date)  # later dates overwrite earlier ones below
    )
    out = {}
    for row in rows:
        sig = _from_row(row)
        sig["drivers"] = contributions(sig.pop("shap"), sig["explained_class"], top=2)
        out[row.ticker] = sig
    return out
