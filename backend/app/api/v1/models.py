from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db
from app.ml import registry
from app.services.explain import label

router = APIRouter(prefix="/models", tags=["models"])


@router.get("/active")
def active(db: Session = Depends(get_db)):
    """Public model-card data: what is live, how it was tested and how it compares with simple baselines."""
    meta = registry.active_model(db).meta
    metrics, baselines = registry.model_metrics(db, meta)
    return {
        "version": meta["version"],
        "trained_at": meta["trained_at"],
        "train_end_date": meta["data_end"],
        "horizon_days": meta["horizon_days"],
        "features": [{"feature": f, "label": label(f)} for f in meta["features"]],
        "thresholds": {"buy": settings.buy_threshold, "sell": settings.sell_threshold},
        "metrics": {
            **metrics,
            "global_importance": [{**g, "label": label(g["feature"])} for g in metrics["global_importance"]],
        },
        "baselines": baselines,
    }
