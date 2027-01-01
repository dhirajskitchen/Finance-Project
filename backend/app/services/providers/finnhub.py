from datetime import date, datetime, timezone

import httpx
import pandas as pd

from app.core.config import settings
from app.services.providers.base import HttpProvider, Instrument, NewsItem, ProviderError, market_of


class FinnhubClient(HttpProvider):
    """Free tier: quote, search and US company news. Daily candles are paywalled (HTTP 403)."""

    name = "finnhub"
    BASE = "https://finnhub.io/api/v1"

    def __init__(self, api_key: str | None = None, client: httpx.Client | None = None):
        super().__init__(api_key or settings.finnhub_api_key, client)

    def _headers(self) -> dict[str, str]:
        # A header, not ?token=, so the key can't end up in logged URLs or exception text
        return {"X-Finnhub-Token": self.api_key}

    def quote(self, ticker: str) -> dict:
        return self._get("/quote", symbol=ticker)

    def company_news(self, ticker: str, start: date, end: date) -> list[dict]:
        return self._get("/company-news", symbol=ticker, **{"from": start.isoformat(), "to": end.isoformat()})

    def latest_quote(self, ticker: str) -> dict | None:
        q = self.quote(ticker)
        return {"price": float(q["c"]), "previous_close": q.get("pc")} if q.get("c") else None

    def search_symbol(self, query: str) -> list[Instrument]:
        out = []
        for r in self._get("/search", q=query, exchange="US").get("result", []):
            symbol = str(r.get("symbol", "")).upper()
            if r.get("type") in ("Common Stock", "ETP", "ADR") and market_of(symbol) == ("US", "USD"):
                out.append(Instrument(symbol=symbol, name=str(r.get("description") or symbol).title()[:120]))
        return out[:10]

    def daily_ohlcv(self, ticker: str, start: date, end: date | None = None) -> pd.DataFrame:
        def ts(d: date) -> int:
            return int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp())

        j = self._get(
            "/stock/candle",
            symbol=ticker,
            resolution="D",
            **{"from": ts(start), "to": ts(end or date.today())},
        )
        if j.get("s") != "ok":
            raise ProviderError(f"finnhub: no candles for {ticker}")
        return pd.DataFrame(
            {
                "date": [datetime.fromtimestamp(t, timezone.utc).date() for t in j["t"]],
                "open": j["o"],
                "high": j["h"],
                "low": j["l"],
                "close": j["c"],
                "volume": j["v"],
            }
        )

    def headlines(self, ticker: str, name: str, start: date, end: date) -> list[NewsItem]:
        return [
            NewsItem(
                title=r["headline"].strip(),
                url=r["url"],
                source=r.get("source") or "Unknown",
                published_at=datetime.fromtimestamp(r["datetime"], timezone.utc),
            )
            for r in self.company_news(ticker, start, end)
            if r.get("headline") and r.get("url") and r.get("datetime")
        ]
