"""First-time data load: python -m scripts.seed_universe [--demo]

Seeds the ticker universe, backfills about 8 years of prices, registers the bundled model and computes the
first signals. Safe to run again. The worker does the same work by itself on its first start.
"""

import argparse
import logging

from app.core.db import SessionLocal
from app.jobs import compute_signals, refresh_prices, seed_universe
from app.ml.registry import register_bundled
from app.services import instruments, providers
from scripts import seed_demo


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true", help="also create the demo account")
    args = ap.parse_args()
    with SessionLocal() as db:
        seed_universe(db)
        register_bundled(db)
        tickers = instruments.tracked_symbols(db)
        failed = refresh_prices(db, tickers, provider=providers.market_provider())
        compute_signals(db, tickers)
    if args.demo:
        seed_demo.main()
    if failed:
        raise SystemExit(f"{len(failed)} tickers failed: {', '.join(failed)}")


if __name__ == "__main__":
    main()
