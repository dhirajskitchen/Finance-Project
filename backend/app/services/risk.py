"""Portfolio risk. Pure functions on numpy/pandas; `portfolio_risk` is the only one that touches the database."""

from datetime import date, timedelta
from statistics import NormalDist

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Portfolio, Price, Ticker

LOOKBACK_DAYS = 252
MIN_OBS = 60
FFILL_LIMIT = 5
MC_PATHS = 10_000
SEED = 42
ANNUAL = np.sqrt(252)
METHODS = ("historical", "parametric", "monte_carlo")


def align_returns(closes: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """closes: dates x tickers, NaN where a ticker has no bar. Short gaps are forward-filled.

    Returns (returns with no NaN, tickers dropped for having fewer than MIN_OBS usable observations).
    """
    filled = closes.sort_index().ffill(limit=FFILL_LIMIT)
    rets = filled.pct_change(fill_method=None)
    short = [t for t in rets.columns if rets[t].notna().sum() < MIN_OBS]
    return rets.drop(columns=short).dropna().tail(LOOKBACK_DAYS), short


def tail_risk(pnl: np.ndarray, level: float) -> tuple[float, float]:
    """(VaR, expected shortfall) from simulated or historical returns, both as positive loss fractions."""
    cut = np.quantile(pnl, 1 - level)
    return max(0.0, float(-cut)), max(0.0, float(-pnl[pnl <= cut].mean()))


def parametric_tail(sigma: float, level: float) -> tuple[float, float]:
    """Normal distribution with zero mean: one-day drift is negligible next to volatility."""
    z = NormalDist().inv_cdf(level)
    return z * sigma, sigma * NormalDist().pdf(z) / (1 - level)


def simulate(cov: np.ndarray, weights: np.ndarray, paths: int = MC_PATHS) -> np.ndarray:
    """Correlated normal one-day returns. Eigen-decomposition also works for singular covariances."""
    vals, vecs = np.linalg.eigh(cov)
    root = vecs * np.sqrt(np.clip(vals, 0, None))
    z = np.random.default_rng(SEED).standard_normal((paths, len(weights)))
    return z @ root.T @ weights


def risk_contributions(cov: np.ndarray, weights: np.ndarray) -> np.ndarray:
    """Share of portfolio variance per holding: w_i (Σw)_i / σ². Sums to 1; negative for hedges."""
    marginal = cov @ weights
    var = float(weights @ marginal)
    return weights * marginal / var if var > 0 else np.zeros_like(weights)


def concentration(weights: pd.Series) -> dict:
    w = weights.sort_values(ascending=False)
    return {
        "largest_ticker": str(w.index[0]),
        "largest_share": float(w.iloc[0]),
        "top3_share": float(w.iloc[:3].sum()),
        "hhi": float((w**2).sum()),
    }


def histogram(pnl: np.ndarray, value: float, bins: int = 40) -> list[dict]:
    lo, hi = np.quantile(pnl, [0.001, 0.999])
    counts, edges = np.histogram(np.clip(pnl, lo, hi) * value, bins=bins)
    return [
        {"from": float(a), "to": float(b), "count": int(c)}
        for c, a, b in zip(counts, edges[:-1], edges[1:], strict=False)
    ]


def compute_risk(
    closes: pd.DataFrame, values: pd.Series, sectors: dict[str, str], method: str = "historical"
) -> dict:
    """values: market value per ticker, for tickers that have a price."""
    if method not in METHODS:
        raise ValueError(f"unknown method {method}")
    total = float(values.sum())
    weights_all = values / total
    exposure = weights_all.groupby(lambda t: sectors.get(t, "Unknown")).sum().sort_values(ascending=False)
    rets, short = align_returns(closes[list(values.index)])
    last_valid = closes.apply(pd.Series.last_valid_index)
    newest = last_valid.max()
    out: dict = {
        "method": method,
        "total_value": total,
        "as_of": newest,
        "insufficient_history": sorted(short),
        "stale_prices": sorted(
            t for t in values.index if np.busday_count(last_valid[t], newest) > FFILL_LIMIT
        ),
        "concentration": concentration(weights_all),
        "sector_exposure": [{"sector": s, "share": float(v)} for s, v in exposure.items()],
        "available": False,
    }
    if rets.shape[1] == 0 or len(rets) < MIN_OBS:
        return out

    tickers = list(rets.columns)
    covered = float(values[tickers].sum())
    w = (values[tickers] / covered).to_numpy()
    cov = np.atleast_2d(np.cov(rets.to_numpy(), rowvar=False))
    sigma = float(np.sqrt(w @ cov @ w))
    asset_sigma = np.sqrt(np.diag(cov))
    hist, mc = rets.to_numpy() @ w, simulate(cov, w)

    var: dict[str, dict] = {}
    for m in METHODS:
        var[m] = {}
        for level in (0.95, 0.99):
            v, es = (
                parametric_tail(sigma, level)
                if m == "parametric"
                else tail_risk(hist if m == "historical" else mc, level)
            )
            var[m][str(round(level * 100))] = {
                "pct": v,
                "amount": v * covered,
                "es_pct": es,
                "es_amount": es * covered,
            }
    share = risk_contributions(cov, w)
    pvar95 = var["parametric"]["95"]["amount"]
    corr = None
    if len(tickers) > 1:
        with np.errstate(divide="ignore", invalid="ignore"):
            c = np.nan_to_num(cov / np.outer(asset_sigma, asset_sigma))
        np.fill_diagonal(c, 1.0)
        corr = {
            "tickers": tickers,
            "matrix": [[round(float(x), 4) for x in row] for row in c],
            "average": float(c[np.triu_indices(len(tickers), 1)].mean()),
        }
    sample = hist if method == "historical" else mc
    return {
        **out,
        "available": True,
        "covered_value": covered,
        "n_observations": len(rets),
        "var": var,
        "volatility_annual": sigma * float(ANNUAL),
        "diversification_ratio": float(w @ asset_sigma / sigma) if sigma > 0 else 1.0,
        "contributions": sorted(
            (
                {
                    "ticker": t,
                    "weight": float(wi),
                    "risk_share": float(s),
                    "component_var_95": float(s * pvar95),
                    "volatility_annual": float(a * ANNUAL),
                }
                for t, wi, s, a in zip(tickers, w, share, asset_sigma, strict=False)
            ),
            key=lambda r: -r["risk_share"],
        ),
        "correlation": corr,
        "histogram": histogram(sample, covered),
        "histogram_source": "past daily returns" if method == "historical" else "simulated days (normal)",
    }


def load_closes(db: Session, tickers: list[str], days: int = 400) -> pd.DataFrame:
    start = date.today() - timedelta(days=days)
    rows = db.execute(
        select(Price.date, Price.ticker, Price.close).where(Price.ticker.in_(tickers), Price.date >= start)
    ).all()
    df = pd.DataFrame(rows, columns=["date", "ticker", "close"])
    return df.pivot(index="date", columns="ticker", values="close").sort_index()


def portfolio_risk(db: Session, portfolio: Portfolio, method: str = "historical") -> dict | None:
    """None when no holding has a price yet."""
    qty = {h.ticker: h.quantity for h in portfolio.holdings}
    if not qty:
        return None
    closes = load_closes(db, list(qty))
    if closes.empty:
        return None
    last = closes.ffill().iloc[-1]
    values = pd.Series({t: q * last[t] for t, q in qty.items() if t in last.index})
    sectors = {
        s: sec for s, sec in db.execute(select(Ticker.symbol, Ticker.sector).where(Ticker.symbol.in_(qty)))
    }
    result = compute_risk(closes, values, sectors, method)
    result["missing_prices"] = sorted(set(qty) - set(values.index))
    return result
