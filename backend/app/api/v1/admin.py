from collections import Counter
from datetime import timedelta
from statistics import median, quantiles

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import require_scopes
from app.core.db import get_db
from app.core.logging import latencies_ms
from app.core.security import ADMIN, as_utc, utcnow
from app.models import Headline, JobRun, ModelVersion, Portfolio, Price, Signal, Summary, Ticker, User
from app.services import audit
from app.services.job_queue import enqueue
from app.services.portfolio import is_stale
from app.services.providers.base import usage
from app.worker.registry import JOBS

router = APIRouter(prefix="/admin", tags=["admin"])
admin = require_scopes(ADMIN)


def _run(r: JobRun) -> dict:
    done = r.started_at and r.finished_at
    return {
        "id": r.id,
        "job_name": r.job_name,
        "status": r.status,
        "created_at": as_utc(r.created_at),
        "started_at": as_utc(r.started_at) if r.started_at else None,
        "duration_s": round((r.finished_at - r.started_at).total_seconds(), 1) if done else None,  # type: ignore[operator]
        "params": r.params,
        "details": r.details,
    }


@router.get("/jobs")
def jobs(db: Session = Depends(get_db), _: User = Depends(admin)):
    newest = select(func.max(JobRun.id)).group_by(JobRun.job_name)
    last = {r.job_name: _run(r) for r in db.scalars(select(JobRun).where(JobRun.id.in_(newest)))}
    return {
        "jobs": [
            {"name": n, "schedule": j.schedule, "last_run": last.get(n)} for n, j in JOBS.items() if j.manual
        ],
        "recent": [_run(r) for r in db.scalars(select(JobRun).order_by(JobRun.id.desc()).limit(25))],
    }


@router.post("/jobs/{name}/run", status_code=202)
def run_job(name: str, request: Request, db: Session = Depends(get_db), user: User = Depends(admin)):
    if name not in JOBS or not JOBS[name].manual:
        raise HTTPException(404, "No such job")
    run = enqueue(db, name)
    audit.record(db, "admin_job_run", user.id, request, job=name)
    db.commit()
    return _run(run)


@router.get("/stats")
def stats(db: Session = Depends(get_db), _: User = Depends(admin)):
    def count(model, *where) -> int:
        return db.scalar(select(func.count()).select_from(model).where(*where)) or 0

    per_ticker = (
        select(Ticker.exchange, Ticker.symbol, func.max(Price.date).label("last"))
        .outerjoin(Price, Price.ticker == Ticker.symbol)
        .where(Ticker.is_active)
        .group_by(Ticker.exchange, Ticker.symbol)
        .subquery()
    )
    freshness = db.execute(
        select(
            per_ticker.c.exchange,
            func.count(),
            func.max(per_ticker.c.last),
            func.min(per_ticker.c.last),
            func.count(per_ticker.c.last),
        ).group_by(per_ticker.c.exchange)
    )
    since = utcnow() - timedelta(days=30)
    calls: Counter[str] = Counter(usage())  # this API process since it started, plus 30 days of jobs
    for details in db.scalars(select(JobRun.details).where(JobRun.created_at >= since)):
        calls.update((details or {}).get("provider_usage", {}))
    lat = sorted(latencies_ms)
    return {
        "users": count(User, User.role != "demo"),
        "portfolios": count(Portfolio),
        "summaries": count(Summary),
        "summaries_fallback": count(Summary, Summary.fallback_used),
        "headlines": count(Headline),
        "headlines_unscored": count(Headline, Headline.scored_at.is_(None)),
        "signals_as_of": db.scalar(select(func.max(Signal.date))),
        "freshness": [
            {
                "exchange": ex,
                "tickers": n,
                "with_prices": have,
                "newest": new,
                "oldest": old,
                "stale": is_stale(new),
            }
            for ex, n, new, old, have in freshness
        ],
        "models": [
            {
                "version": m.version,
                "trained_at": as_utc(m.trained_at),
                "train_end_date": m.train_end_date,
                "is_active": m.is_active,
                "holdout": m.metrics["holdout"],
                "baseline": m.baseline_metrics["majority_class"]["holdout"],
            }
            for m in db.scalars(select(ModelVersion).order_by(ModelVersion.id.desc()).limit(10))
        ],
        "provider_calls": [
            {"provider": p, "calls": calls[f"{p}.calls"], "errors": calls[f"{p}.errors"]}
            for p in sorted({k.split(".")[0] for k in calls})
        ],
        "latency_ms": {
            "requests": len(lat),
            "p50": round(median(lat), 1),
            "p95": round(quantiles(lat, n=20)[-1], 1),
        }
        if len(lat) >= 2
        else None,
    }
