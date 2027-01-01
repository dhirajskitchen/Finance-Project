"""Feature engineering shared by training and serving.

Every feature at row t uses only data up to and including the close of day t. Targets look forward and are
built separately in `make_target`; nothing here may use shift(-k).
"""

import numpy as np
import pandas as pd

FEATURES = [
    "rsi_14",
    "macd",
    "macd_signal",
    "macd_hist",
    "mom_5",
    "mom_10",
    "mom_20",
    "vol_spike",
    "ma_ratio_20",
    "ma_ratio_20_50",
    "ma_ratio_50_200",
    "volatility_20",
    "vol_ratio_5_20",
    "range_pct",
    "ret_lag_1",
    "ret_lag_2",
    "ret_lag_3",
    "ma_ratio_50",
    "atr_14",
    "bb_pos",
    "obv_chg_20",
]

# Joined separately by `sentiment_features`; a model uses them only if its metadata lists them
SENTIMENT_FEATURES = ["sent_1d", "sent_3d", "sent_chg", "n_headlines"]

CLASSES = ["down", "flat", "up"]  # integer label = index in this list
MIN_HISTORY = 200  # longest lookback (SMA200); rows before this are NaN

PRICE_COLS = ["date", "high", "low", "close", "volume"]


def _rsi(close: pd.Series, n: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = gain / loss.replace(0, np.nan)
    rsi = 100 - 100 / (1 + rs)
    return rsi.where(loss != 0, 100.0)  # no losses in the window: RSI is 100 by definition


def compute_features(prices: pd.DataFrame) -> pd.DataFrame:
    """prices: columns date, high, low, close, volume for ONE ticker. Returns FEATURES indexed by date."""
    df = prices.sort_values("date").set_index("date")
    close, high, low = df["close"], df["high"], df["low"]
    volume = df["volume"].astype(float)
    ret1 = close.pct_change()

    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    macd_raw = ema12 - ema26
    macd_signal_raw = macd_raw.ewm(span=9, adjust=False).mean()
    sma20, sma50, sma200 = (close.rolling(n).mean() for n in (20, 50, 200))

    prev_close = close.shift(1)
    true_range = pd.concat([high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1).max(
        axis=1
    )
    atr = true_range.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    # On-balance volume over 20 days as a share of the volume traded: +1 all on up days, -1 all on down days
    signed_volume = np.sign(ret1) * volume

    vol_avg = volume.rolling(20).mean()
    vol20 = ret1.rolling(20).std()

    out = pd.DataFrame(
        {
            "rsi_14": _rsi(close),
            # MACD is price-scaled; normalise by price so it is comparable across tickers
            "macd": macd_raw / close,
            "macd_signal": macd_signal_raw / close,
            "macd_hist": (macd_raw - macd_signal_raw) / close,
            "mom_5": close / close.shift(5) - 1,
            "mom_10": close / close.shift(10) - 1,
            "mom_20": close / close.shift(20) - 1,
            "vol_spike": volume / vol_avg.replace(0, np.nan),
            "ma_ratio_20": close / sma20 - 1,
            "ma_ratio_20_50": sma20 / sma50 - 1,
            "ma_ratio_50_200": sma50 / sma200 - 1,
            "volatility_20": vol20,
            "vol_ratio_5_20": ret1.rolling(5).std() / vol20.replace(0, np.nan),
            "range_pct": (high - low) / close,
            "ret_lag_1": ret1,
            "ret_lag_2": ret1.shift(1),
            "ret_lag_3": ret1.shift(2),
            "ma_ratio_50": close / sma50 - 1,
            "atr_14": atr / close,
            # Bollinger position: 0 at the 20-day average, +/-1 at the two-standard-deviation bands
            "bb_pos": (close - sma20) / (2 * close.rolling(20).std()).replace(0, np.nan),
            "obv_chg_20": signed_volume.rolling(20).sum() / volume.rolling(20).sum().replace(0, np.nan),
        },
        index=df.index,
    )
    out = out.replace([np.inf, -np.inf], np.nan)
    out.iloc[: MIN_HISTORY - 1] = np.nan
    return out[FEATURES]


def sentiment_features(index: pd.Index, daily: pd.DataFrame | None) -> pd.DataFrame:
    """SENTIMENT_FEATURES aligned to price dates.

    daily: date, mean_score, n_headlines, where date is the trading day the news could first affect. News dated
    on an exchange holiday rolls forward to the next price date. Days without headlines are neutral (0) with
    n_headlines = 0; days before news coverage began are NaN, because "not collected" is not "no news".
    """
    out = pd.DataFrame(np.nan, index=index, columns=SENTIMENT_FEATURES)
    if daily is None or daily.empty or len(index) == 0:
        return out
    days = pd.DatetimeIndex(pd.to_datetime(index))
    at = pd.DatetimeIndex(pd.to_datetime(daily["date"]))
    pos = days.searchsorted(at)
    keep = pos < len(days)  # news for a session that has no bar yet
    g = pd.DataFrame(
        {
            "pos": pos[keep],
            "n": daily["n_headlines"].to_numpy(dtype=float)[keep],
            "total": (daily["mean_score"] * daily["n_headlines"]).to_numpy(dtype=float)[keep],
        }
    )
    if g.empty:
        return out
    g = g.groupby("pos").sum().reindex(range(len(days)), fill_value=0.0)
    mean = (g["total"] / g["n"].replace(0, np.nan)).fillna(0.0)
    n3 = g["n"].rolling(3, min_periods=1).sum()
    mean3 = (g["total"].rolling(3, min_periods=1).sum() / n3.replace(0, np.nan)).fillna(0.0)
    values = np.column_stack([mean, mean3, mean3 - mean3.shift(3).fillna(0.0), g["n"]])
    covered = np.arange(len(days)) >= days.searchsorted(at.min())
    values[~covered] = np.nan
    return pd.DataFrame(values, index=index, columns=SENTIMENT_FEATURES)


def make_target(
    prices: pd.DataFrame, features: pd.DataFrame, horizon: int, k: float = 0.5
) -> tuple[pd.Series, pd.Series]:
    """Forward `horizon`-day return and its class.

    The flat band is +/- k * volatility_20 * sqrt(horizon), where volatility_20 is known at day t, so the band
    adapts to each stock's own noise without peeking at the future. Rows without a full forward window are NaN.
    """
    close = prices.sort_values("date").set_index("date")["close"]
    fwd = close.shift(-horizon) / close - 1
    band = k * features["volatility_20"] * np.sqrt(horizon)
    label = pd.Series(np.nan, index=fwd.index)
    valid = fwd.notna() & band.notna()
    label[valid & (fwd < -band)] = 0
    label[valid & (fwd.abs() <= band)] = 1
    label[valid & (fwd > band)] = 2
    return fwd, label
