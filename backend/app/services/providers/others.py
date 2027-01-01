"""Adapters for providers that are off by default: Twelve Data, Alpha Vantage and NewsAPI."""

from datetime import date, datetime

import pandas as pd

from app.services.providers.base import COLUMNS, HttpProvider, Instrument, NewsItem, ProviderError, market_of


def _frame(rows: list[dict], start: date, end: date | None) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=COLUMNS)
    df["date"] = pd.to_datetime(df["date"]).dt.date
    for c in COLUMNS[1:]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df[(df["date"] >= start) & (df["date"] <= (end or date.today()))]
    return df.sort_values("date").reset_index(drop=True)


class TwelveDataProvider(HttpProvider):
    name = "twelvedata"
    BASE = "https://api.twelvedata.com"

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"apikey {self.api_key}"}

    def _symbol(self, ticker: str) -> dict[str, str]:
        base, _, suffix = ticker.rpartition(".")
        exchange = {"NS": "NSE", "BO": "BSE"}.get(suffix)
        return {"symbol": base, "exchange": exchange} if exchange else {"symbol": ticker}

    def _checked(self, path: str, **params) -> dict:
        j = self._get(path, **params)
        if j.get("status") == "error":  # errors come back as HTTP 200
            raise ProviderError(f"twelvedata: {str(j.get('message'))[:120]}")
        return j

    def daily_ohlcv(self, ticker: str, start: date, end: date | None = None) -> pd.DataFrame:
        j = self._checked(
            "/time_series",
            **self._symbol(ticker),
            interval="1day",
            start_date=start.isoformat(),
            outputsize=5000,
            adjust="all",
        )
        return _frame([{**v, "date": v["datetime"]} for v in j.get("values", [])], start, end)

    def latest_quote(self, ticker: str) -> dict | None:
        j = self._checked("/quote", **self._symbol(ticker))
        return {"price": float(j["close"]), "previous_close": float(j["previous_close"])}

    def search_symbol(self, query: str) -> list[Instrument]:
        out = []
        for r in self._checked("/symbol_search", symbol=query).get("data", []):
            suffix = {"NSE": ".NS", "BSE": ".BO"}.get(r.get("exchange"), "")
            if r.get("country") != "United States" and not suffix:
                continue
            symbol = r["symbol"].upper() + suffix
            _, currency = market_of(symbol) or ("", "USD")
            out.append(
                Instrument(symbol, r["instrument_name"][:120], exchange=r["exchange"][:20], currency=currency)
            )
        return out[:10]


class AlphaVantageProvider(HttpProvider):
    """Free keys get the latest ~100 unadjusted bars, so this suits daily top-ups rather than backfills."""

    name = "alphavantage"
    BASE = "https://www.alphavantage.co"

    def _query(self, function: str, **params) -> dict:
        j = self._get("/query", function=function, apikey=self.api_key, **params)
        for key in ("Error Message", "Note", "Information"):
            if key in j:
                raise ProviderError(f"alphavantage: {key.lower()}")  # the text can echo the key back
        return j

    def daily_ohlcv(self, ticker: str, start: date, end: date | None = None) -> pd.DataFrame:
        size = "compact" if (date.today() - start).days < 130 else "full"
        j = self._query("TIME_SERIES_DAILY", symbol=ticker, outputsize=size)
        fields = {
            "open": "1. open",
            "high": "2. high",
            "low": "3. low",
            "close": "4. close",
            "volume": "5. volume",
        }
        rows = [
            {"date": d, **{k: v[src] for k, src in fields.items()}}
            for d, v in j.get("Time Series (Daily)", {}).items()
        ]
        return _frame(rows, start, end)

    def latest_quote(self, ticker: str) -> dict | None:
        q = self._query("GLOBAL_QUOTE", symbol=ticker).get("Global Quote", {})
        if not q.get("05. price"):
            return None
        return {"price": float(q["05. price"]), "previous_close": float(q["08. previous close"])}

    def search_symbol(self, query: str) -> list[Instrument]:
        return [
            Instrument(r["1. symbol"].upper(), r["2. name"][:120])
            for r in self._query("SYMBOL_SEARCH", keywords=query).get("bestMatches", [])
            if r.get("4. region") == "United States"
        ]


class NewsApiProvider(HttpProvider):
    name = "newsapi"
    BASE = "https://newsapi.org/v2"

    def _headers(self) -> dict[str, str]:
        return {"X-Api-Key": self.api_key}

    def headlines(self, ticker: str, name: str, start: date, end: date) -> list[NewsItem]:
        j = self._get(
            "/everything",
            q=f'"{name}"',
            searchIn="title",
            language="en",
            sortBy="publishedAt",
            pageSize=100,
            **{"from": start.isoformat(), "to": end.isoformat()},
        )
        return [
            NewsItem(
                title=a["title"].strip(),
                url=a["url"],
                source=(a.get("source") or {}).get("name") or "Unknown",
                published_at=datetime.fromisoformat(a["publishedAt"].replace("Z", "+00:00")),
            )
            for a in j.get("articles", [])
            if a.get("title") and a.get("url") and a["title"] != "[Removed]"
        ]
