"""Turns stored SHAP values into the API's explanation. Captions come from templates, never from the LLM."""

from collections.abc import Callable

Rule = Callable[[float], str]


def _sign(up: str, down: str, flat: str, eps: float) -> Rule:
    return lambda v: up if v > eps else down if v < -eps else flat


def _rsi(v: float) -> str:
    if v >= 70:
        return "RSI is high (overbought territory)"
    if v <= 30:
        return "RSI is low (oversold territory)"
    return "RSI is in its normal range"


def _ratio(what: str, high: float, low: float) -> Rule:
    return lambda v: (
        f"{what} is well above average"
        if v >= high
        else f"{what} is well below average"
        if v <= low
        else f"{what} is close to average"
    )


def _level(what: str, high: float, low: float) -> Rule:
    return (
        lambda v: f"{what} is high" if v >= high else f"{what} is low" if v <= low else f"{what} is moderate"
    )


def _past_return(label: str, eps: float) -> Rule:
    return _sign(f"Price rose {label}", f"Price fell {label}", f"Price was flat {label}", eps)


# feature -> (label, format, caption rule). Formats: number, percent, ratio (x times)
TEMPLATES: dict[str, tuple[str, str, Rule]] = {
    "rsi_14": ("RSI (14 days)", "number", _rsi),
    "macd": (
        "MACD",
        "percent",
        _sign("Short-term trend is above the longer trend", "Short-term trend is below the longer trend",
              "Short- and longer-term trends agree", 0.001),
    ),
    "macd_signal": (
        "MACD signal line",
        "percent",
        _sign("Smoothed momentum is positive", "Smoothed momentum is negative", "Smoothed momentum is neutral", 0.001),
    ),
    "macd_hist": (
        "MACD histogram",
        "percent",
        _sign("Momentum is strengthening", "Momentum is weakening", "Momentum is steady", 0.0005),
    ),
    "mom_5": ("5-day return", "percent", _past_return("over the last 5 days", 0.005)),
    "mom_10": ("10-day return", "percent", _past_return("over the last 10 days", 0.005)),
    "mom_20": ("20-day return", "percent", _past_return("over the last 20 days", 0.01)),
    "vol_spike": ("Volume vs 20-day average", "ratio", _ratio("Trading volume", 1.5, 0.67)),
    "ma_ratio_20": (
        "Price vs 20-day average",
        "percent",
        _sign("Price is above its 20-day average", "Price is below its 20-day average",
              "Price is at its 20-day average", 0.005),
    ),
    "ma_ratio_50": (
        "Price vs 50-day average",
        "percent",
        _sign("Price is above its 50-day average", "Price is below its 50-day average",
              "Price is at its 50-day average", 0.005),
    ),
    "ma_ratio_20_50": (
        "20-day vs 50-day average",
        "percent",
        _sign("The 20-day average is above the 50-day", "The 20-day average is below the 50-day",
              "The 20- and 50-day averages are level", 0.005),
    ),
    "ma_ratio_50_200": (
        "50-day vs 200-day average",
        "percent",
        _sign("Long-term trend is up (50-day above 200-day)", "Long-term trend is down (50-day below 200-day)",
              "Long-term trend is flat", 0.01),
    ),
    "volatility_20": ("20-day volatility (daily)", "percent", _level("Recent volatility", 0.025, 0.01)),
    "vol_ratio_5_20": ("5-day vs 20-day volatility", "ratio", _ratio("This week's volatility", 1.3, 0.7)),
    "range_pct": ("Daily high-low range", "percent", _level("Today's trading range", 0.03, 0.01)),
    "atr_14": ("Average true range (14 days)", "percent", _level("The typical daily range", 0.03, 0.012)),
    "bb_pos": (
        "Bollinger band position",
        "number",
        _sign("Price is near its upper Bollinger band", "Price is near its lower Bollinger band",
              "Price is inside its Bollinger bands", 0.8),
    ),
    "obv_chg_20": (
        "On-balance volume (20 days)",
        "percent",
        _sign("More volume traded on up days than down days", "More volume traded on down days than up days",
              "Volume was balanced between up and down days", 0.1),
    ),
    "ret_lag_1": ("Latest daily return", "percent", _past_return("in the latest session", 0.002)),
    "ret_lag_2": ("Return one day earlier", "percent", _past_return("one session earlier", 0.002)),
    "ret_lag_3": ("Return two days earlier", "percent", _past_return("two sessions earlier", 0.002)),
    "sent_1d": (
        "News sentiment (1 day)",
        "number",
        _sign("Latest news tone is positive", "Latest news tone is negative", "Latest news tone is neutral", 0.1),
    ),
    "sent_3d": (
        "News sentiment (3 days)",
        "number",
        _sign("Recent news tone is positive", "Recent news tone is negative", "Recent news tone is neutral", 0.1),
    ),
    "sent_chg": (
        "Change in news sentiment",
        "number",
        _sign("News tone is improving", "News tone is worsening", "News tone is steady", 0.1),
    ),
    "n_headlines": ("Headlines today", "number", _level("News volume", 10, 1)),
}  # fmt: skip


def label(feature: str) -> str:
    return TEMPLATES[feature][0] if feature in TEMPLATES else feature


def _caption(feature: str, value: float | None) -> str:
    if feature not in TEMPLATES:
        return feature
    name, _, rule = TEMPLATES[feature]
    return f"{name} is unavailable" if value is None else rule(value)


def contributions(shap: dict, predicted: str, top: int = 6) -> list[dict]:
    """Top features by absolute contribution to the predicted class. `lean` says which way each one tilts the
    model overall: toward Buy when it raises "up" more than "down"."""
    rows = []
    for f in shap["features"]:
        tilt = f["shap"]["up"] - f["shap"]["down"]
        rows.append(
            {
                "feature": f["feature"],
                "label": label(f["feature"]),
                "value": f["value"],
                "format": TEMPLATES.get(f["feature"], ("", "number"))[1],
                "shap": f["shap"][predicted],
                "lean": "buy" if tilt > 0 else "sell",
                "caption": _caption(f["feature"], f["value"]),
            }
        )
    return sorted(rows, key=lambda r: -abs(r["shap"]))[:top]
