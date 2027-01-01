from datetime import date

from pydantic import BaseModel


class PriceBar(BaseModel):
    date: date
    open: float
    high: float
    low: float
    close: float
    volume: float | None

    model_config = {"from_attributes": True}


class PriceSeries(BaseModel):
    ticker: str
    prices: list[PriceBar]
    last_updated: date | None
    stale: bool = False


class SignalOut(BaseModel):
    ticker: str
    date: date  # date of the price bar the signal was computed from
    horizon_days: int
    prediction: str  # most likely class: down | flat | up
    action: str  # sell | hold | buy, from the configured probability thresholds
    probability: float  # probability of the class behind the action
    probabilities: dict[str, float]
    model_version: str
    disclaimer: str = "Decision support from a statistical model with a small edge. Not financial advice."


class Contribution(BaseModel):
    feature: str
    label: str
    value: float | None
    format: str  # number | percent | ratio
    shap: float  # contribution to the explained class, in log-odds
    lean: str  # buy | sell: which way the feature tilts the model overall
    caption: str


class ExplainOut(BaseModel):
    ticker: str
    as_of: date
    model_version: str
    prediction: str  # sell | hold | buy
    explained_class: str
    probabilities: dict[str, float]
    base_value: float
    contributions: list[Contribution]
    disclaimer: str = "Educational tool, not financial advice."


class ForecastPoint(BaseModel):
    date: date
    ets: float
    naive: float
    lower80: float
    upper80: float
    lower95: float
    upper95: float


class ModelError(BaseModel):
    mae: float
    mape: float
    direction_accuracy: float | None


class ForecastEval(BaseModel):
    window_days: int
    naive: ModelError
    ets: ModelError
    ets_beats_naive: bool
    mae_improvement_pct: float


class ForecastOut(BaseModel):
    ticker: str
    last_close: float
    last_date: date
    forecast: list[ForecastPoint]
    evaluation: ForecastEval
    note: str


class TickerOut(BaseModel):
    symbol: str
    name: str
    sector: str
    industry: str | None
    exchange: str
    currency: str

    model_config = {"from_attributes": True}
