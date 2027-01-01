import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import known_ticker, require_scopes
from app.core.cache import cached
from app.core.config import settings
from app.core.db import get_db
from app.core.security import SIGNALS_READ
from app.models import Ticker
from app.schemas.stocks import ExplainOut, ForecastOut, PriceBar, PriceSeries, SignalOut, TickerOut
from app.services import explain as explain_service
from app.services import forecast as forecast_service
from app.services import market_data, providers, sentiment, signal_service
from app.services.portfolio import is_stale, last_two_closes, since
from app.services.providers.base import safe_message

log = logging.getLogger(__name__)
router = APIRouter(prefix="/stocks", tags=["stocks"], dependencies=[Depends(require_scopes(SIGNALS_READ))])
Range = Literal["1m", "3m", "6m", "1y", "5y", "max"]
RANGES = {"1m": 31, "3m": 93, "6m": 186, "1y": 366, "5y": 366 * 5, "max": None}
NO_SIGNAL = "Signal not computed for this ticker yet; it will appear after the next update"


@router.get("/{ticker}", response_model=TickerOut)
def profile(t: Ticker = Depends(known_ticker)):
    return t


@router.get("/{ticker}/prices", response_model=PriceSeries)
def prices(range: Range = Query("1y"), t: Ticker = Depends(known_ticker), db: Session = Depends(get_db)):
    last = market_data.latest_price_date(db, t.symbol)
    return PriceSeries(
        ticker=t.symbol,
        prices=[PriceBar.model_validate(p) for p in market_data.get_prices(db, t.symbol, since(RANGES[range]))],
        last_updated=last,
        stale=last is not None and is_stale(last),
    )


@router.get("/{ticker}/quote")
def quote(t: Ticker = Depends(known_ticker), db: Session = Depends(get_db)):
    """Delayed quote, cached for a minute. Falls back to the last stored close if no provider answers."""
    try:
        q = cached(f"quote:{t.symbol}", 60, lambda: providers.quote_provider().latest_quote(t.symbol))
    except Exception as e:
        log.warning("quote %s failed: %s", t.symbol, safe_message(e))
        q = None
    if q:
        return {"ticker": t.symbol, **q, "source": "delayed", "currency": t.currency}
    bars = last_two_closes(db, [t.symbol]).get(t.symbol)
    if not bars:
        raise HTTPException(404, "No price for this ticker yet")
    prev = bars[1][1] if len(bars) > 1 else None
    return {
        "ticker": t.symbol,
        "price": bars[0][1],
        "previous_close": prev,
        "source": "close",
        "currency": t.currency,
    }


@router.get("/{ticker}/signal", response_model=SignalOut)
def signal(t: Ticker = Depends(known_ticker), db: Session = Depends(get_db)):
    sig = signal_service.latest_signal(db, t.symbol)
    if sig is None:
        raise HTTPException(404, NO_SIGNAL)
    return sig


@router.get("/{ticker}/explain", response_model=ExplainOut)
def explain(
    top: int = Query(6, ge=1, le=30), t: Ticker = Depends(known_ticker), db: Session = Depends(get_db)
):
    sig = signal_service.latest_signal(db, t.symbol)
    if sig is None:
        raise HTTPException(404, NO_SIGNAL)
    cls = sig["explained_class"]
    return {
        "ticker": t.symbol,
        "as_of": sig["date"],
        "model_version": sig["model_version"],
        "prediction": sig["action"],
        "explained_class": cls,
        "probabilities": sig["probabilities"],
        "base_value": sig["shap"]["base"][cls],
        "contributions": explain_service.contributions(sig["shap"], cls, top),
    }


@router.get("/{ticker}/sentiment")
def sentiment_series(
    range: Range = Query("3m"), t: Ticker = Depends(known_ticker), db: Session = Depends(get_db)
):
    return sentiment.sentiment_series(db, t.symbol, since(RANGES[range]))


@router.get("/{ticker}/forecast", response_model=ForecastOut)
def forecast(t: Ticker = Depends(known_ticker), db: Session = Depends(get_db)):
    last = market_data.latest_price_date(db, t.symbol)
    horizon = settings.signal_horizon
    result = cached(
        f"forecast:{t.symbol}:{last}:{horizon}",
        6 * 3600,
        lambda: forecast_service.build_forecast(db, t.symbol, horizon),
    )
    if result is None:
        raise HTTPException(404, "Not enough price history to forecast")
    return result
