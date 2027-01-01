from datetime import date, timedelta

import pandas as pd

from app.services.providers.base import COLUMNS, Instrument, market_of, record_call


class YFinanceProvider:
    """Unofficial Yahoo client. Bulk history runs in scheduled jobs only; Yahoo blocks many cloud IPs, so the
    API uses this just for symbol search, with results cached."""

    name = "yfinance"

    def daily_ohlcv(self, ticker: str, start: date, end: date | None = None) -> pd.DataFrame:
        import yfinance as yf

        ok = False
        try:
            df = yf.download(
                ticker,
                start=start.isoformat(),
                end=(end + timedelta(days=1)).isoformat() if end else None,
                progress=False,
                auto_adjust=True,
                multi_level_index=False,
            )
            ok = df is not None and not df.empty
        finally:
            record_call(self.name, ok)
        if df is None or df.empty:
            return pd.DataFrame(columns=COLUMNS)
        df = df.reset_index().rename(columns=str.lower)
        df["date"] = pd.to_datetime(df["date"]).dt.date
        return df[COLUMNS].dropna(subset=["open", "high", "low", "close"])

    def latest_quote(self, ticker: str) -> dict | None:
        import yfinance as yf

        ok = False
        try:
            info = yf.Ticker(ticker).fast_info
            price = info["lastPrice"]
            ok = bool(price)
            return {"price": float(price), "previous_close": info.get("previousClose")} if price else None
        finally:
            record_call(self.name, ok)

    def search_symbol(self, query: str) -> list[Instrument]:
        import yfinance as yf

        ok = False
        try:
            quotes = yf.Search(query, max_results=10, news_count=0).quotes
            ok = True
        finally:
            record_call(self.name, ok)
        out = []
        for q in quotes:
            symbol = str(q.get("symbol", "")).upper()
            market = market_of(symbol)
            if q.get("quoteType") not in ("EQUITY", "ETF") or market is None:
                continue
            exchange = q.get("exchDisp") or market[0]
            if market[0] == "US" and "OTC" in str(exchange).upper():
                continue
            out.append(
                Instrument(
                    symbol=symbol,
                    name=str(q.get("longname") or q.get("shortname") or symbol)[:120],
                    sector=str(q.get("sector") or ("ETF" if q["quoteType"] == "ETF" else "Unknown"))[:60],
                    industry=q.get("industry"),
                    exchange=str(exchange)[:20],
                    currency=market[1],
                )
            )
        return out
