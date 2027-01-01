"""Names, schedules and functions of the worker's jobs. Importing this must stay cheap: the API uses it for
the admin page, so heavy libraries are imported inside the job functions."""

from collections.abc import Callable
from dataclasses import dataclass

from app.worker import jobs


@dataclass(frozen=True)
class Job:
    fn: Callable[..., dict]
    schedule: str  # shown to admins; the triggers themselves are in worker/main.py
    manual: bool = True  # can be started from the admin page
    then: tuple[str, ...] = ()  # jobs that run next if this one succeeds


JOBS: dict[str, Job] = {
    "ingest_prices": Job(
        jobs.ingest_prices, "Weekdays after the NSE and US closes", then=("build_signals", "risk_snapshots")
    ),
    "ingest_news": Job(jobs.ingest_news, "Every 45 minutes", then=("score_sentiment",)),
    "score_sentiment": Job(jobs.score_sentiment, "After news"),
    "build_signals": Job(jobs.build_signals, "After prices"),
    "risk_snapshots": Job(jobs.risk_snapshots, "After signals, and nightly"),
    "retrain_model": Job(jobs.retrain_model, "Monthly, first Sunday", then=("build_signals",)),
    "cleanup": Job(jobs.cleanup, "Daily"),
    "backfill_ticker": Job(jobs.backfill_ticker, "When someone adds a new ticker", manual=False),
}
