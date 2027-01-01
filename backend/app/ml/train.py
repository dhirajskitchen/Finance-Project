"""Train and evaluate the signal classifier.

    python -m app.ml.train --horizon 1

Protocol (everything time-ordered, nothing shuffled):
  1. The last HOLDOUT_DAYS trading days are never used for model selection.
  2. Hyper-parameters are chosen by walk-forward CV on the earlier data only.
  3. The chosen config is compared with baselines in CV and, once, on the holdout.
  4. Probabilities are calibrated (Platt) on the out-of-fold CV predictions, which precede the holdout.
  5. Sentiment features are kept only if they lower log-loss on the days that have news coverage.
  6. The shipped model is then refit on all labelled data.
"""

import argparse
import itertools
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from app.ml.calibration import apply_platt, fit_platt
from app.ml.dataset import build_dataset, load_prices, load_sentiment
from app.ml.evaluate import (
    classification_metrics,
    directional_edge,
    expected_calibration_error,
    long_flat_backtest,
)
from app.ml.features import CLASSES, FEATURES, SENTIMENT_FEATURES
from app.ml.validation import walk_forward_splits

log = logging.getLogger(__name__)
ARTIFACT_DIR = Path(__file__).parent / "artifacts"
DOCS_DIR = Path(__file__).resolve().parents[3] / "docs"
HOLDOUT_DAYS = 252
SEED = 42
MIN_SENTIMENT_DAYS = 90
MIN_SENTIMENT_GAIN = 0.0005  # log-loss; below this it is noise

BASE_PARAMS: dict[str, Any] = dict(
    objective="multiclass",
    num_class=3,
    learning_rate=0.03,
    feature_fraction=0.8,
    bagging_fraction=0.8,
    bagging_freq=1,
    reg_lambda=10.0,
    random_state=SEED,
    deterministic=True,
    force_row_wise=True,
    n_jobs=4,
    verbose=-1,
)
GRID = {
    "num_leaves": [7, 15],
    "min_child_samples": [200, 800],
    "n_estimators": [100, 300],
}


def fit_lgbm(X: pd.DataFrame, y: np.ndarray, cfg: dict) -> lgb.LGBMClassifier:
    return lgb.LGBMClassifier(**BASE_PARAMS, **cfg).fit(X, y)


def fit_logreg(X: pd.DataFrame, y: np.ndarray):
    return make_pipeline(
        SimpleImputer(strategy="median"), StandardScaler(), LogisticRegression(max_iter=500, C=0.1)
    ).fit(X, y)


def persistence_pred(df: pd.DataFrame, horizon: int, k: float) -> np.ndarray:
    """'Same as before': classify the *trailing* horizon-day return with the same flat band."""
    trailing = df["ret_lag_1"] if horizon == 1 else df["mom_5"] if horizon == 5 else df[f"mom_{horizon}"]
    band = k * df["volatility_20"] * np.sqrt(horizon)
    return np.where(trailing > band, 2, np.where(trailing < -band, 0, 1))


def prior_proba(y_train: np.ndarray, n: int) -> np.ndarray:
    p = np.bincount(y_train, minlength=3) / len(y_train)
    return np.tile(p, (n, 1))


def evaluate_models(train: pd.DataFrame, test: pd.DataFrame, cfg: dict, horizon: int, k: float):
    """Fit every model on `train`, score on `test`. Returns (metrics per model, predictions)."""
    X_tr, y_tr = train[FEATURES], train["label"].to_numpy()
    X_te, y_te = test[FEATURES], test["label"].to_numpy()

    gbm_p = fit_lgbm(X_tr, y_tr, cfg).predict_proba(X_te)
    lr_p = fit_logreg(X_tr, y_tr).predict_proba(X_te)
    maj_p = prior_proba(y_tr, len(test))
    pers = persistence_pred(test, horizon, k)

    metrics = {
        "lightgbm": classification_metrics(y_te, gbm_p.argmax(1), gbm_p),
        "logistic_regression": classification_metrics(y_te, lr_p.argmax(1), lr_p),
        "majority_class": classification_metrics(y_te, maj_p.argmax(1), maj_p),
        "persistence": classification_metrics(y_te, pers),
    }
    return metrics, {"lightgbm": gbm_p, "logreg": lr_p}


def pool(fold_metrics: list[dict]) -> dict:
    """Average per-fold metrics (weighted by fold size) for a compact summary."""
    out = {}
    for model in fold_metrics[0]:
        n = np.array([f[model]["n"] for f in fold_metrics], dtype=float)
        row = {}
        for key in ("accuracy", "macro_f1", "log_loss"):
            if key in fold_metrics[0][model]:
                row[key] = float(np.average([f[model][key] for f in fold_metrics], weights=n))
        out[model] = row
    return out


def sentiment_experiment(df: pd.DataFrame, cfg: dict, embargo: int) -> dict:
    """Do sentiment features help on the days that have news? Same rows, same config, with and without them."""
    covered = np.sort(df.loc[df["n_headlines"].notna(), "date"].unique())
    if len(covered) < MIN_SENTIMENT_DAYS:
        return {"covered_days": len(covered), "use": False, "reason": "not enough days of news history"}
    days = np.sort(df["date"].unique())
    first = int(np.searchsorted(days, covered[0])) + MIN_SENTIMENT_DAYS // 2
    losses: dict[str, list[float]] = {"price": [], "price_and_sentiment": []}
    sizes = []
    for lo in range(first, len(days), 21):
        train = df[df["date"] < days[lo - embargo]]
        test = df[(df["date"] >= days[lo]) & (df["date"] <= days[min(lo + 20, len(days) - 1)])]
        test = test[test["n_headlines"].notna()]
        if test.empty:
            continue
        sizes.append(len(test))
        y = test["label"].to_numpy()
        for name, cols in (("price", FEATURES), ("price_and_sentiment", FEATURES + SENTIMENT_FEATURES)):
            p = fit_lgbm(train[cols], train["label"].to_numpy(), cfg).predict_proba(test[cols])
            losses[name].append(classification_metrics(y, p.argmax(1), p)["log_loss"])
    if not sizes:
        return {"covered_days": len(covered), "use": False, "reason": "no test window with news"}
    mean = {k_: float(np.average(v, weights=sizes)) for k_, v in losses.items()}
    gain = mean["price"] - mean["price_and_sentiment"]
    return {
        "covered_days": len(covered),
        "test_rows": int(sum(sizes)),
        "log_loss": mean,
        "gain": gain,
        "use": gain > MIN_SENTIMENT_GAIN,
        "reason": "lower log-loss with sentiment"
        if gain > MIN_SENTIMENT_GAIN
        else "no meaningful improvement",
    }


def global_importance(booster: lgb.Booster, X: pd.DataFrame, sample: int = 2000) -> list[dict]:
    """Mean absolute SHAP value per feature (averaged over classes) on the most recent rows."""
    recent = X.tail(sample)
    contrib = np.asarray(booster.predict(recent, pred_contrib=True)).reshape(len(recent), len(CLASSES), -1)
    mean_abs = np.abs(contrib[:, :, :-1]).mean(axis=(0, 1))
    order = np.argsort(-mean_abs)
    return [{"feature": X.columns[i], "importance": float(mean_abs[i])} for i in order]


def train_model(horizon: int, k: float = 0.5) -> tuple[lgb.Booster, dict, dict]:
    """Run the whole protocol. Returns (booster, metadata needed for serving, full report)."""
    embargo = max(horizon, 5)
    df = build_dataset(load_prices(), horizon, k, load_sentiment())
    days = np.sort(df["date"].unique())
    holdout_start = days[-HOLDOUT_DAYS]
    balance = dict(
        zip(CLASSES, np.round(np.bincount(df["label"], minlength=3) / len(df), 4).tolist(), strict=False)
    )
    log.info("%d rows, %d tickers, balance %s", len(df), df["ticker"].nunique(), balance)

    # --- model selection: walk-forward CV on pre-holdout data only
    tune = df[df["date"] < holdout_start].reset_index(drop=True)
    folds = list(walk_forward_splits(tune["date"], embargo=embargo, end=tune["date"].nunique()))
    best_cfg, best_ll, grid_log = None, np.inf, []
    for values in itertools.product(*GRID.values()):
        cfg = dict(zip(GRID, values, strict=False))
        lls = []
        for tr, te in folds:
            p = fit_lgbm(tune.loc[tr, FEATURES], tune.loc[tr, "label"].to_numpy(), cfg).predict_proba(
                tune.loc[te, FEATURES]
            )
            lls.append(classification_metrics(tune.loc[te, "label"].to_numpy(), p.argmax(1), p)["log_loss"])
        mean_ll = float(np.mean(lls))
        grid_log.append({**cfg, "cv_log_loss": mean_ll})
        log.info("%s cv log-loss %.4f", cfg, mean_ll)
        if mean_ll < best_ll:
            best_cfg, best_ll = cfg, mean_ll
    assert best_cfg is not None, "no walk-forward folds: not enough history"

    # --- CV comparison with baselines using the chosen config
    fold_metrics, oof_y, oof_p, oof_idx = [], [], [], []
    for tr, te in folds:
        m, preds = evaluate_models(tune.loc[tr], tune.loc[te], best_cfg, horizon, k)
        fold_metrics.append(m)
        oof_y.append(tune.loc[te, "label"].to_numpy())
        oof_p.append(preds["lightgbm"])
        oof_idx.append(te)
    platt = fit_platt(np.concatenate(oof_y), np.concatenate(oof_p))
    cv_edge = directional_edge(
        tune.loc[np.concatenate(oof_idx)], apply_platt(np.concatenate(oof_p), platt), horizon
    )

    # --- one-shot holdout: train on everything before the (embargoed) holdout
    hold = df[df["date"] >= holdout_start].reset_index(drop=True)
    gap_day = days[np.searchsorted(days, holdout_start) - embargo]
    hold_metrics, hold_preds = evaluate_models(df[df["date"] < gap_day], hold, best_cfg, horizon, k)
    y_hold, raw = hold["label"].to_numpy(), hold_preds["lightgbm"]
    calibrated = apply_platt(raw, platt)
    hold_metrics["lightgbm_calibrated"] = classification_metrics(y_hold, calibrated.argmax(1), calibrated)

    sentiment = sentiment_experiment(df, best_cfg, embargo)
    features = FEATURES + SENTIMENT_FEATURES if sentiment["use"] else FEATURES
    final = fit_lgbm(df[features], df["label"].to_numpy(), best_cfg).booster_

    report = {
        "horizon_days": horizon,
        "flat_band_k": k,
        "data": {
            "rows": len(df),
            "tickers": int(df["ticker"].nunique()),
            "start": str(days[0])[:10],
            "end": str(days[-1])[:10],
            "holdout_start": str(holdout_start)[:10],
            "class_balance": balance,
        },
        "grid": grid_log,
        "best_params": best_cfg,
        "cv": {"folds": len(folds), "mean_metrics": pool(fold_metrics), "direction": cv_edge},
        "holdout": hold_metrics,
        "holdout_direction": directional_edge(hold, calibrated, horizon),
        "calibration_holdout": {
            "raw": expected_calibration_error(y_hold, raw),
            "calibrated": expected_calibration_error(y_hold, calibrated),
        },
        "holdout_probability_quantiles": {
            c: np.round(np.quantile(calibrated[:, i], [0.05, 0.5, 0.9, 0.95]), 4).tolist()
            for i, c in enumerate(CLASSES)
        },
        "sentiment_experiment": sentiment,
        "global_importance": global_importance(final, df[features]),
    }
    if horizon == 1:
        report["backtest_holdout"] = long_flat_backtest(hold, calibrated.argmax(1))
    now = datetime.now(timezone.utc)
    meta = {
        "version": f"lgbm-h{horizon}-{now:%Y%m%d%H%M}",
        "trained_at": now.isoformat(timespec="seconds"),
        "horizon_days": horizon,
        "flat_band_k": k,
        "features": features,
        "classes": CLASSES,
        "params": {**BASE_PARAMS, **best_cfg},
        "calibration": platt,
        "data_end": report["data"]["end"],
        "holdout_accuracy": hold_metrics["lightgbm_calibrated"]["accuracy"],
    }
    return final, meta, report


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--horizon", type=int, default=5)
    ap.add_argument("--k", type=float, default=0.5, help="flat band = k * vol20 * sqrt(horizon)")
    ap.add_argument("--no-save", action="store_true", help="evaluate only; do not write artifacts")
    args = ap.parse_args()
    booster, meta, report = train_model(args.horizon, args.k)

    log.info("CV (mean over folds):")
    for name, row in report["cv"]["mean_metrics"].items():
        log.info("  %-20s %s", name, {k_: round(v, 4) for k_, v in row.items()})
    log.info("Holdout:")
    for name, row in report["holdout"].items():
        log.info(
            "  %-20s acc=%.4f f1=%.4f logloss=%s",
            name, row["accuracy"], row["macro_f1"], round(row["log_loss"], 4) if "log_loss" in row else "n/a",
        )  # fmt: skip
    for key in ("holdout_direction", "holdout_probability_quantiles", "sentiment_experiment"):
        log.info("%s: %s", key, report[key])
    log.info("ECE raw/calibrated: %s", [round(v["ece"], 4) for v in report["calibration_holdout"].values()])
    if args.no_save:
        return
    ARTIFACT_DIR.mkdir(exist_ok=True)
    DOCS_DIR.mkdir(exist_ok=True)
    booster.save_model(str(ARTIFACT_DIR / f"model_h{args.horizon}.txt"))
    (ARTIFACT_DIR / f"meta_h{args.horizon}.json").write_text(
        json.dumps({**meta, "report": report}, indent=2), encoding="utf8"
    )
    (DOCS_DIR / f"metrics_h{args.horizon}.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    log.info("saved %s", meta["version"])


if __name__ == "__main__":
    main()
