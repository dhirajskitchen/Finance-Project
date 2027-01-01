from datetime import date

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import cache
from app.core.db import get_db
from app.models import Price
from app.services.portfolio import is_stale

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
def ready(response: Response, db: Session = Depends(get_db)) -> dict:
    """503 when a dependency is down. Old data is reported but doesn't fail the check: the app still works."""
    newest: date | None = None
    try:
        newest = db.scalar(select(func.max(Price.date)))
        database = True
    except Exception:
        database = False
    redis = cache.ping()
    ok = database and redis is not False
    response.status_code = 200 if ok else 503
    return {
        "status": "ready" if ok else "unavailable",
        "database": database,
        "redis": "not configured" if redis is None else redis,
        "data_as_of": newest,
        "data_stale": is_stale(newest),
    }
