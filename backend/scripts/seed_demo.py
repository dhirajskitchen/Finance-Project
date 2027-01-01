"""Create (or reset) the shared read-only demo account: python -m scripts.seed_demo

Run after prices have been ingested, so average costs can be taken from real past prices.
"""

from datetime import date, timedelta

from sqlalchemy import select

from app.core.db import SessionLocal
from app.jobs import seed_universe
from app.models import Holding, Portfolio, Price, User, WatchlistItem
from app.services.auth import DEMO_EMAIL

PORTFOLIOS = {
    ("Long-term growth", "USD"): {"AAPL": 30, "MSFT": 12, "NVDA": 40, "JPM": 20, "JNJ": 25, "XOM": 30, "KO": 60},
    ("India large caps", "INR"): {
        "RELIANCE.NS": 60, "TCS.NS": 20, "HDFCBANK.NS": 50, "INFY.NS": 45, "ITC.NS": 150,
    },
}  # fmt: skip
WATCHLIST = ["GOOGL", "AMZN", "TSLA", "META", "AMD", "LLY", "SBIN.NS"]


def main() -> None:
    with SessionLocal() as db:
        seed_universe(db)
        user = db.scalar(select(User).where(User.email == DEMO_EMAIL))
        if user is None:
            user = User(email=DEMO_EMAIL, name="Demo user", role="demo", default_currency="USD")
            db.add(user)
            db.flush()
        for p in list(user.portfolios):
            db.delete(p)
        for w in db.scalars(select(WatchlistItem).where(WatchlistItem.user_id == user.id)):
            db.delete(w)
        db.flush()
        year_ago = date.today() - timedelta(days=365)
        for (name, currency), holdings in PORTFOLIOS.items():
            p = Portfolio(user_id=user.id, name=name, base_currency=currency)
            for ticker, qty in holdings.items():
                bought_at = db.scalar(
                    select(Price.close)
                    .where(Price.ticker == ticker, Price.date >= year_ago)
                    .order_by(Price.date)
                    .limit(1)
                )
                p.holdings.append(Holding(ticker=ticker, quantity=qty, avg_price=round(bought_at or 0, 2)))
            db.add(p)
        db.add_all(WatchlistItem(user_id=user.id, ticker=t) for t in WATCHLIST)
        db.commit()
        print("Demo account ready")


if __name__ == "__main__":
    main()
