import logging
import threading
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import date, datetime
from datetime import time as clock
from typing import Protocol, TypeVar
from zoneinfo import ZoneInfo

import httpx
import pandas as pd

log = logging.getLogger(__name__)
COLUMNS = ["date", "open", "high", "low", "close", "volume"]
T = TypeVar("T")

# Calls and errors per provider since the last drain; jobs store them in job_runs for the admin page
_usage: Counter[str] = Counter()
_usage_lock = threading.Lock()


def record_call(provider: str, ok: bool) -> None:
    with _usage_lock:
        _usage[f"{provider}.calls"] += 1
        if not ok:
            _usage[f"{provider}.errors"] += 1


def usage(drain: bool = False) -> dict[str, int]:
    with _usage_lock:
        out = dict(_usage)
        if drain:
            _usage.clear()
    return out


class ProviderError(RuntimeError):
    """Safe to log or show: never contains a URL or an API key."""


@dataclass(frozen=True)
class Instrument:
    symbol: str
    name: str
    sector: str = "Unknown"
    industry: str | None = None
    exchange: str = "US"
    currency: str = "USD"

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class NewsItem:
    title: str
    url: str
    source: str
    published_at: datetime


class MarketDataProvider(Protocol):
    def daily_ohlcv(self, ticker: str, start: date, end: date | None = None) -> pd.DataFrame:
        """Return a DataFrame with COLUMNS; prices are split/dividend adjusted."""
        ...

    def latest_quote(self, ticker: str) -> dict | None:
        """{"price": float, "previous_close": float | None}, possibly delayed."""
        ...

    def search_symbol(self, query: str) -> list[Instrument]: ...


class NewsProvider(Protocol):
    def headlines(self, ticker: str, name: str, start: date, end: date) -> list[NewsItem]: ...


def market_of(symbol: str) -> tuple[str, str] | None:
    """(exchange, currency) for supported listings: US (no suffix), NSE and BSE. None for anything else."""
    _, dot, suffix = symbol.rpartition(".")
    if not dot or suffix in ("A", "B"):  # BRK.B style share classes are US listings
        return "US", "USD"
    return {"NS": ("NSE", "INR"), "BO": ("BSE", "INR")}.get(suffix)


def session_close(symbol: str) -> tuple[ZoneInfo, clock]:
    """Exchange time zone and closing time."""
    if symbol.endswith((".NS", ".BO")):
        return ZoneInfo("Asia/Kolkata"), clock(15, 30)
    return ZoneInfo("America/New_York"), clock(16, 0)


def _transient(exc: Exception) -> bool:
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code == 429 or exc.response.status_code >= 500
    return isinstance(exc, (httpx.TransportError, ConnectionError, TimeoutError))


def with_retry(fn: Callable[[], T], attempts: int = 3, base_delay: float = 2.0) -> T:
    """Exponential backoff on throttling, server errors and network trouble; other errors raise at once."""
    for i in range(attempts):
        try:
            return fn()
        except Exception as e:
            if i == attempts - 1 or not _transient(e):
                raise
            time.sleep(base_delay * 2**i)
    raise AssertionError("unreachable")


class HttpProvider:
    name = ""
    BASE = ""

    def __init__(self, api_key: str, client: httpx.Client | None = None):
        self.api_key = api_key
        self.client = client or httpx.Client(timeout=20)

    def _headers(self) -> dict[str, str]:
        return {}

    def _get(self, path: str, **params):
        ok = False
        try:
            r = self.client.get(f"{self.BASE}{path}", params=params, headers=self._headers())
            r.raise_for_status()
            ok = True
            return r.json()
        finally:
            record_call(self.name, ok)


def safe_message(exc: Exception) -> str:
    """Error text without the request URL, which can carry an API key for some providers."""
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}"
    if isinstance(exc, httpx.HTTPError):
        return type(exc).__name__
    return str(exc)[:300]
