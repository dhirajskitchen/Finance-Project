"""Which model is live. Retrained models are stored in `model_versions` (text and metadata), so the API and the
worker share them through the database. Until a retrain is promoted, the model bundled in the repo is used."""

import json
import logging
from dataclasses import dataclass
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

import lightgbm as lgb
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import ModelVersion

log = logging.getLogger(__name__)
ARTIFACT_DIR = Path(__file__).parent / "artifacts"
BASELINES = ("majority_class", "persistence", "logistic_regression")
MAX_DEGRADATION = 0.002  # holdout log-loss a candidate may lose before it is rejected


@dataclass(frozen=True)
class LoadedModel:
    booster: lgb.Booster
    meta: dict


@lru_cache(maxsize=4)
def load_bundled(horizon: int) -> LoadedModel:
    meta = json.loads((ARTIFACT_DIR / f"meta_h{horizon}.json").read_text(encoding="utf8"))
    return LoadedModel(lgb.Booster(model_file=str(ARTIFACT_DIR / f"model_h{horizon}.txt")), meta)


_loaded: dict[str, LoadedModel] = {}


def active_model(db: Session, horizon: int | None = None) -> LoadedModel:
    horizon = horizon or settings.signal_horizon
    row = db.scalar(
        select(ModelVersion).where(ModelVersion.is_active, ModelVersion.horizon_days == horizon).limit(1)
    )
    if row is None:
        return load_bundled(horizon)
    if row.version not in _loaded:
        bundled = load_bundled(horizon)
        if row.version == bundled.meta["version"]:
            return bundled
        if not row.artifact:
            log.error("model %s has no stored artifact; using the bundled model", row.version)
            return bundled
        _loaded.clear()
        _loaded[row.version] = LoadedModel(lgb.Booster(model_str=row.artifact), row.meta)
    return _loaded[row.version]


def split_metrics(report: dict) -> tuple[dict, dict]:
    """(metrics, baseline_metrics) as stored in model_versions and shown in the UI."""
    hold = report["holdout"]
    compact = ("accuracy", "macro_f1", "log_loss", "n")
    metrics = {
        "holdout": {k: v for k, v in hold["lightgbm_calibrated"].items() if k in compact},
        "cv": {"folds": report["cv"]["folds"], **report["cv"]["mean_metrics"]["lightgbm"]},
        "direction": report["holdout_direction"],
        "cv_direction": report["cv"]["direction"],
        "ece": report["calibration_holdout"]["calibrated"]["ece"],
        "reliability": report["calibration_holdout"]["calibrated"]["reliability"],
        "class_balance": report["data"]["class_balance"],
        "data": report["data"],
        "sentiment_experiment": report["sentiment_experiment"],
        "global_importance": report["global_importance"],
    }
    baselines = {
        b: {
            "holdout": {k: v for k, v in hold[b].items() if k in compact},
            "cv": report["cv"]["mean_metrics"][b],
        }
        for b in BASELINES
    }
    return metrics, baselines


def _add(
    db: Session, meta: dict, report: dict, active: bool, artifact: str | None, path: str | None
) -> ModelVersion:
    metrics, baselines = split_metrics(report)
    row = ModelVersion(
        name="lightgbm",
        version=meta["version"],
        horizon_days=meta["horizon_days"],
        trained_at=datetime.fromisoformat(meta["trained_at"]),
        train_end_date=date.fromisoformat(meta["data_end"]),
        metrics=metrics,
        baseline_metrics=baselines,
        meta={k: v for k, v in meta.items() if k != "report"},
        artifact=artifact,
        artifact_path=path,
        is_active=active,
    )
    db.add(row)
    return row


def _activate(db: Session, horizon: int, version: str) -> None:
    db.execute(
        update(ModelVersion)
        .where(ModelVersion.horizon_days == horizon)
        .values(is_active=ModelVersion.version == version)
    )


def register_bundled(db: Session) -> None:
    """Record the repo's model on startup of the worker. A newly deployed bundle that is more recent than the
    live model replaces it; an older one doesn't undo a promoted retrain."""
    horizon = settings.signal_horizon
    meta = load_bundled(horizon).meta
    if db.scalar(select(ModelVersion.id).where(ModelVersion.version == meta["version"])):
        return
    _add(db, meta, meta["report"], False, None, f"app/ml/artifacts/model_h{horizon}.txt")
    db.flush()
    live = db.scalar(select(ModelVersion).where(ModelVersion.is_active, ModelVersion.horizon_days == horizon))
    if live is None or live.train_end_date <= date.fromisoformat(meta["data_end"]):
        _activate(db, horizon, meta["version"])
    db.commit()


def register_candidate(db: Session, booster: lgb.Booster, meta: dict, report: dict) -> dict:
    """Store a retrained model and make it live unless it degrades. Both models are judged by how much they
    improve on their own majority-class baseline, because their holdout periods differ."""

    def edge(holdout: float, baseline: float) -> float:
        return baseline - holdout

    horizon = meta["horizon_days"]
    live = db.scalar(select(ModelVersion).where(ModelVersion.is_active, ModelVersion.horizon_days == horizon))
    row = _add(db, meta, report, False, booster.model_to_string(), None)
    db.flush()
    new = edge(
        row.metrics["holdout"]["log_loss"], row.baseline_metrics["majority_class"]["holdout"]["log_loss"]
    )
    old = (
        edge(
            live.metrics["holdout"]["log_loss"],
            live.baseline_metrics["majority_class"]["holdout"]["log_loss"],
        )
        if live
        else None
    )
    promote = old is None or new >= old - MAX_DEGRADATION
    if promote:
        _activate(db, horizon, row.version)
    db.commit()
    return {"version": row.version, "promoted": promote, "edge": new, "previous_edge": old}


def model_metrics(db: Session, meta: dict) -> tuple[dict, dict]:
    row = db.scalar(select(ModelVersion).where(ModelVersion.version == meta["version"]))
    return (row.metrics, row.baseline_metrics) if row else split_metrics(meta["report"])
