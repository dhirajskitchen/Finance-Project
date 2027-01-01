"""Vendor adapters behind two small interfaces. Nothing outside this package knows a vendor's response shape."""

import logging
from collections.abc import Callable
from datetime import date
from typing import TypeVar

import pandas as pd

from app.core.config import settings
from app.services.providers.base import (
    Instrument,
    MarketDataProvider,
    NewsProvider,
    ProviderError,
    safe_message,
    with_retry,
)
from app.services.providers.finnhub import FinnhubClient
from app.services.providers.others import AlphaVantageProvider, NewsApiProvider, TwelveDataProvider
from app.services.providers.yfinance_ import YFinanceProvider

log = logging.getLogger(__name__)
T = TypeVar("T")


def _market(name: str) -> MarketDataProvider | None:
    """None when the provider needs a key that isn't configured."""
    if name == "yfinance":
        return YFinanceProvider()
    if name == "finnhub":
        return FinnhubClient() if settings.finnhub_api_key else None
    if name == "alphavantage":
        return AlphaVantageProvider(settings.alphavantage_api_key) if settings.alphavantage_api_key else None
    if name == "twelvedata":
        return TwelveDataProvider(settings.twelvedata_api_key) if settings.twelvedata_api_key else None
    raise ValueError(f"Unknown market data provider: {name}")


class FallbackProvider:
    """Tries each provider in turn until one returns a non-empty result."""

    def __init__(self, providers: list[MarketDataProvider], retry_delay: float = 2.0):
        self.providers = providers
        self.retry_delay = retry_delay

    def _first(self, what: str, call: Callable[[MarketDataProvider], T], empty: Callable[[T], bool]) -> T:
        result, errors = None, []
        for p in self.providers:
            try:
                result = with_retry(lambda: call(p), base_delay=self.retry_delay)
                if not empty(result):
                    return result
            except Exception as e:
                errors.append(f"{type(p).__name__}: {safe_message(e)}")
                log.warning("%s failed: %s", what, errors[-1])
        if result is None and errors:
            raise ProviderError(f"{what} failed ({'; '.join(errors)})")
        return result  # type: ignore[return-value]

    def daily_ohlcv(self, ticker: str, start: date, end: date | None = None) -> pd.DataFrame:
        return self._first(
            f"history {ticker}", lambda p: p.daily_ohlcv(ticker, start, end), lambda d: d.empty
        )

    def latest_quote(self, ticker: str) -> dict | None:
        return self._first(f"quote {ticker}", lambda p: p.latest_quote(ticker), lambda q: not q)

    def search_symbol(self, query: str) -> list[Instrument]:
        return self._first("symbol search", lambda p: p.search_symbol(query), lambda r: not r)


def _chain(names: list[str], retry_delay: float) -> FallbackProvider:
    found = [p for n in dict.fromkeys(n for n in names if n) if (p := _market(n)) is not None]
    return FallbackProvider(found, retry_delay)


def market_provider() -> FallbackProvider:
    """Price history, for jobs."""
    return _chain([settings.market_provider, settings.market_fallback_provider], 2.0)


def quote_provider() -> FallbackProvider:
    """Interactive lookups (quotes, search) from the API: Finnhub's official quote endpoint comes first."""
    return _chain(["finnhub", settings.market_provider, settings.market_fallback_provider], 0.3)


def search_provider() -> FallbackProvider:
    """The configured provider first: Yahoo covers Indian listings and knows sectors, Finnhub's free tier doesn't."""
    return _chain([settings.market_provider, "finnhub", settings.market_fallback_provider], 0.3)


def news_provider() -> NewsProvider | None:
    if settings.news_provider == "newsapi":
        return NewsApiProvider(settings.newsapi_key) if settings.newsapi_key else None
    return FinnhubClient() if settings.finnhub_api_key else None
