"""Jobs requested by the API (new ticker, admin re-run) are rows in job_runs; the worker polls for them."""

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.security import utcnow
from app.models import JobRun


def enqueue(db: Session, job_name: str, params: dict | None = None) -> JobRun:
    """An identical job that is still waiting is reused instead of queued twice."""
    for run in db.scalars(select(JobRun).where(JobRun.job_name == job_name, JobRun.status == "queued")):
        if (run.params or {}) == (params or {}):
            return run
    run = JobRun(job_name=job_name, status="queued", params=params)
    db.add(run)
    db.commit()
    return run


def claim_next(db: Session) -> JobRun | None:
    run = db.scalar(select(JobRun).where(JobRun.status == "queued").order_by(JobRun.id).limit(1))
    if run is None:
        return None
    won = db.execute(
        update(JobRun)
        .where(JobRun.id == run.id, JobRun.status == "queued")
        .values(status="running", started_at=utcnow())
        .execution_options(synchronize_session=False)
    ).rowcount
    db.commit()
    if won != 1:
        return None
    db.refresh(run)
    return run
