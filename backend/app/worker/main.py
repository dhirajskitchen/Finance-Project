"""Worker entrypoint: python -m app.worker.main. Run exactly one instance, or jobs run twice.

Everything executes on a single thread, one job at a time, which keeps memory bounded (FinBERT and training
never overlap) and means jobs can't race each other.
"""

import logging
import time

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.core.logging import configure_logging
from app.core.observability import init_sentry
from app.core.security import utcnow
from app.models import JobRun
from app.services.job_queue import claim_next, enqueue
from app.services.providers.base import safe_message, usage
from app.worker.registry import JOBS

log = logging.getLogger("worker")


def execute(db: Session, run: JobRun) -> bool:
    """Run one claimed job, record the outcome, and queue whatever follows it."""
    job = JOBS.get(run.job_name)
    usage(drain=True)
    start = time.perf_counter()
    run_id, name, params = run.id, run.job_name, dict(run.params or {})
    try:
        if job is None:
            raise RuntimeError("unknown job")
        details, status = job.fn(db, **params), "success"
    except Exception as e:
        db.rollback()
        log.exception("job %s failed", name)
        details, status = {"error": safe_message(e)}, "failed"
    if calls := usage(drain=True):
        details = {**details, "provider_usage": calls}
    db.execute(
        update(JobRun).where(JobRun.id == run_id).values(status=status, finished_at=utcnow(), details=details)
    )
    db.commit()
    log.info(
        "job done",
        extra={"fields": {"job": name, "status": status, "s": round(time.perf_counter() - start, 1)}},
    )
    if status == "success" and job:
        for following in job.then:
            enqueue(db, following)
    return status == "success"


def drain_queue() -> None:
    with SessionLocal() as db:
        while run := claim_next(db):
            execute(db, run)


def request(name: str, **params) -> None:
    with SessionLocal() as db:
        enqueue(db, name, params or None)


INTERRUPTED = "worker restarted"


def recover_interrupted(db: Session) -> None:
    """Jobs cut off by a crash or redeploy would show as running forever. Run each again, but only once in a
    row: a job that brings the worker down must not do so in a loop."""
    for run in list(db.scalars(select(JobRun).where(JobRun.status == "running"))):
        previous = db.scalar(
            select(JobRun)
            .where(JobRun.job_name == run.job_name, JobRun.id < run.id)
            .order_by(JobRun.id.desc())
            .limit(1)
        )
        run.status, run.finished_at, run.details = "failed", utcnow(), {"error": INTERRUPTED}
        db.commit()
        if previous is None or (previous.details or {}).get("error") != INTERRUPTED:
            enqueue(db, run.job_name, run.params or None)


def startup() -> None:
    from app.jobs import seed_universe
    from app.ml.registry import register_bundled

    with SessionLocal() as db:
        seed_universe(db)
        register_bundled(db)
        recover_interrupted(db)
        if db.scalar(select(JobRun.id).limit(1)) is None:  # first start: don't wait for the next market close
            enqueue(db, "ingest_prices")
            enqueue(db, "ingest_news")


def build_scheduler() -> BlockingScheduler:
    s = BlockingScheduler(
        timezone="UTC", job_defaults={"coalesce": True, "max_instances": 1, "misfire_grace_time": 3600}
    )
    s.add_job(
        request, CronTrigger(day_of_week="mon-fri", hour=16, minute=15, timezone="Asia/Kolkata"),
        args=["ingest_prices"], kwargs={"market": "india"}, id="prices_india",
    )  # fmt: skip
    s.add_job(
        request, CronTrigger(day_of_week="mon-fri", hour=16, minute=45, timezone="America/New_York"),
        args=["ingest_prices"], kwargs={"market": "us"}, id="prices_us",
    )  # fmt: skip
    s.add_job(request, IntervalTrigger(minutes=45), args=["ingest_news"], id="news")
    s.add_job(request, CronTrigger(hour=2, minute=30), args=["risk_snapshots"], id="risk")
    s.add_job(request, CronTrigger(hour=3, minute=0), args=["cleanup"], id="cleanup")
    s.add_job(request, CronTrigger(day="1st sun", hour=4), args=["retrain_model"], id="retrain")
    s.add_job(drain_queue, IntervalTrigger(seconds=3), id="queue")
    return s


def main() -> None:
    configure_logging()
    # It warns every 3 seconds that the queue is busy whenever a job takes longer than that
    logging.getLogger("apscheduler").setLevel(logging.ERROR)
    init_sentry()
    startup()
    log.info("worker started")
    build_scheduler().start()


if __name__ == "__main__":
    main()
