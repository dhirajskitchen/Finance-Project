"""'Explain my portfolio'. Code computes every figure; the LLM only writes the sentences around them.

The model receives computed metrics and ticker symbols, never portfolio names, headlines or anything a user
typed. Its text is accepted only if every number in it can be traced back to those metrics.
"""

import hashlib
import json
import logging
import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import as_utc, utcnow
from app.models import Portfolio, Summary, User
from app.services import sentiment, signal_service
from app.services.llm_client import LLMClient, LLMError
from app.services.risk import portfolio_risk

log = logging.getLogger(__name__)
CACHE_FOR = timedelta(days=7)
MAX_CHARS = 2600

SYSTEM_PROMPT = """You are writing a brief portfolio explanation for a non-expert.
Use only the numbers in the JSON, written exactly as they appear there. Do not add, derive, sum, round or \
compare numbers yourself, and do not spell numbers out as words.
Do not add forecasts or advice, and do not recommend buying or selling.
If a figure is missing, say it is unavailable.
Cover: portfolio size and one-day VaR, concentration, the main risk contributors, then signals and news tone.
Explain each technical term in plain words the first time you use it. One-day VaR at 95% means: on about 95% \
of days, the loss should stay below this amount; it is not a maximum loss.
Write naturally; never print the JSON's field names as they are.
Write 3 to 5 short paragraphs of plain text: no headings, lists or markdown."""

SYMBOLS = {"USD": "$", "INR": "₹"}


def money(v: float, currency: str) -> str:
    sign = "-" if v < 0 else ""
    return f"{sign}{SYMBOLS.get(currency, currency + ' ')}{abs(v):,.0f}"


def pct(v: float) -> str:
    return f"{v * 100:.1f}%"


def build_metrics(db: Session, portfolio: Portfolio) -> dict | None:
    """Values are preformatted strings, so the model copies them instead of formatting numbers itself."""
    risk = portfolio_risk(db, portfolio)
    if risk is None:
        return None
    cur = portfolio.base_currency
    tickers = [h.ticker for h in portfolio.holdings]
    con = risk["concentration"]
    signals = signal_service.stored_signals(db, tickers)
    actions = [s["action"] for s in signals.values()]
    out: dict = {
        "data as of": str(risk["as_of"]),
        "currency": cur,
        "total value": money(risk["total_value"], cur),
        "number of holdings": len(tickers),
        "largest holding": {"ticker": con["largest_ticker"], "weight": pct(con["largest_share"])},
        "combined weight of top 3 holdings": pct(con["top3_share"]),
        "concentration index (HHI, 0 to 1, higher is more concentrated)": f"{con['hhi']:.2f}",
        "sector exposure": [
            {"sector": s["sector"], "weight": pct(s["share"])} for s in risk["sector_exposure"][:4]
        ],
        "signals": {a: actions.count(a) for a in ("buy", "hold", "sell")}
        | {"look ahead in trading days": settings.signal_horizon}
        if actions
        else "unavailable",
        "holdings without enough history": risk["insufficient_history"] + risk["missing_prices"],
    }
    if risk["available"]:
        var = risk["var"]["historical"]
        out |= {
            "one-day VaR at 95%": {
                "amount": money(var["95"]["amount"], cur),
                "share of value": pct(var["95"]["pct"]),
            },
            "one-day VaR at 99%": {
                "amount": money(var["99"]["amount"], cur),
                "share of value": pct(var["99"]["pct"]),
            },
            "annual volatility": pct(risk["volatility_annual"]),
            "top risk contributors": [
                {"ticker": c["ticker"], "share of risk": pct(c["risk_share"]), "weight": pct(c["weight"])}
                for c in risk["contributions"][:3]
            ],
            "average correlation between holdings": f"{risk['correlation']['average']:.2f}"
            if risk["correlation"]
            else "unavailable",
        }
    else:
        out["risk figures"] = "unavailable: not enough price history"
    tones = []
    for t in sorted(tickers, key=lambda t: -_weight(risk, t))[:3]:
        s = sentiment.recent_mean(db, t)
        if s:
            word = "positive" if s["score"] > 0.1 else "negative" if s["score"] < -0.1 else "neutral"
            tones.append({"ticker": t, "tone": word, "score": f"{s['score']:.2f}"})
    out["news tone over the last 7 days"] = tones or "unavailable"
    return out


def _weight(risk: dict, ticker: str) -> float:
    return next((c["weight"] for c in risk.get("contributions", []) if c["ticker"] == ticker), 0.0)


# --- validation

NUMBER = re.compile(
    r"(?P<money>[$₹€£])?\s?(?P<num>\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s?(?P<pct>%|percent\b|per cent\b)?",
    re.I,
)
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
# "one" and "first" are everyday words rather than figures, so they are not checked
WORDS = {
    w: n
    for n, w in enumerate(
        "two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
        "seventeen eighteen nineteen twenty".split(),
        2,
    )
} | {"thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
VAGUE = re.compile(
    r"\b(half|halves|third|thirds|quarter|quarters|double|doubled|triple|twice|hundred|thousand|million|billion"
    r"|lakh|crore|dozen|k|m|bn)\b",
    re.I,
)
ADVICE = re.compile(
    r"\b(you (should|could|must|need to|ought to|may want to|might want to)|i (recommend|suggest|advise)"
    r"|we (recommend|suggest|advise)|recommend(ed)? (buying|selling|that you)|consider (buying|selling|reducing"
    r"|adding|diversifying|trimming|rebalancing)|guarantee[ds]?|risk-free|(will|going to) (rise|fall|increase"
    r"|decrease|go up|go down|outperform)|time to (buy|sell)|good (investment|buy))\b",
    re.I,
)
# Parameters of the metrics themselves, which a faithful explanation has to mention
ALWAYS_ALLOWED = {
    ("plain", 0.0),
    ("plain", 1.0),
    ("plain", 3.0),
    ("plain", 7.0),
    ("pct", 95.0),
    ("pct", 99.0),
    ("plain", 95.0),
    ("plain", 99.0),
}


def _numbers(text: str) -> list[tuple[str, float, int]]:
    """(kind, value, decimals) with kind in money | pct | plain."""
    out = []
    for m in NUMBER.finditer(text):
        raw = m["num"].replace(",", "")
        kind = "pct" if m["pct"] else "money" if m["money"] else "plain"
        out.append((kind, float(raw), len(raw.partition(".")[2])))
    return out


def _strings(node) -> list[str]:
    if isinstance(node, dict):
        return [s for v in node.values() for s in _strings(v)]
    if isinstance(node, list):
        return [s for v in node for s in _strings(v)]
    return [str(node)]


def validate(text: str, metrics: dict) -> str | None:
    """None if acceptable, otherwise the reason it was rejected."""
    if len(text) > MAX_CHARS:
        return "too long"
    if m := ADVICE.search(text):
        return f"advice phrase: {m.group(0)}"
    values = _strings(metrics)
    dates = {d for v in values for d in DATE.findall(v)}
    for d in DATE.findall(text):
        if d not in dates:
            return f"unknown date {d}"
    allowed = ALWAYS_ALLOWED | {(k, n) for v in values for k, n, _ in _numbers(DATE.sub(" ", v))}
    # Ticker symbols and the sector names can contain digits or words like "Technology"; remove them first
    body = DATE.sub(" ", text)
    for kind, n, decimals in _numbers(body):
        if not any(k == kind and round(a, decimals) == n for k, a in allowed):
            return f"number not in the figures: {n:g} ({kind})"
    plain = {n for k, n in allowed if k == "plain"}
    for w in re.findall(r"[a-z]+", body.lower()):
        if w in WORDS and WORDS[w] not in plain:
            return f"number not in the figures: {w}"
    if m := VAGUE.search(body):
        return f"approximate quantity: {m.group(0)}"
    return None


# --- template


def template_summary(m: dict) -> str:
    """Deterministic version of the same story, used when the LLM is unavailable or fails validation."""
    parts = [
        f"As of {m['data as of']}, this portfolio is worth {m['total value']} across "
        f"{m['number of holdings']} holding{'s' if m['number of holdings'] != 1 else ''}."
    ]
    if "one-day VaR at 95%" in m:
        v = m["one-day VaR at 95%"]
        parts[0] += (
            f" On about 95% of days, past behaviour suggests it would lose less than {v['amount']} "
            f"({v['share of value']} of its value) in a day; this is the one-day Value-at-Risk. "
            f"Its annual volatility, a measure of how much the value swings, is {m['annual volatility']}."
        )
    else:
        parts[0] += " Risk figures are unavailable because there is not enough price history yet."
    top = m["largest holding"]
    sectors = ", ".join(f"{s['sector']} ({s['weight']})" for s in m["sector exposure"])
    parts.append(
        f"The largest holding is {top['ticker']} at {top['weight']}, and the top 3 holdings make up "
        f"{m['combined weight of top 3 holdings']} of the value. Sector exposure: {sectors}."
    )
    if m.get("top risk contributors"):
        names = ", ".join(
            f"{c['ticker']} ({c['share of risk']} of the risk at {c['weight']} of the value)"
            for c in m["top risk contributors"]
        )
        parts.append(f"Most of the day-to-day movement comes from {names}.")
    s, tone = m["signals"], m["news tone over the last 7 days"]
    line = (
        f"The model's current signals are {s['buy']} buy, {s['hold']} hold and {s['sell']} sell."
        if isinstance(s, dict)
        else "Model signals are unavailable."
    )
    line += (
        " News tone over the last 7 days: "
        + ", ".join(f"{t['ticker']} {t['tone']} ({t['score']})" for t in tone)
        + "."
        if isinstance(tone, list)
        else " Recent news sentiment is unavailable."
    )
    parts.append(line)
    return "\n\n".join(parts)


# --- service


def metrics_hash(metrics: dict) -> str:
    return hashlib.sha256(json.dumps(metrics, sort_keys=True).encode()).hexdigest()


def quota(db: Session, user: User) -> dict:
    limit = settings.demo_summary_daily_limit if user.role == "demo" else settings.summary_daily_limit
    now = datetime.now(timezone.utc)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    used = db.scalar(
        select(func.count())
        .select_from(Summary)
        .where(Summary.user_id == user.id, Summary.created_at >= midnight)
    )
    return {
        "limit": limit,
        "remaining": max(0, limit - (used or 0)),
        "resets_at": midnight + timedelta(days=1),
    }


def generate_text(llm: LLMClient | None, metrics: dict) -> tuple[str, bool]:
    """(text, came from the LLM). One retry on a failed check, then the template."""
    prompt = json.dumps(metrics, ensure_ascii=False, indent=1)
    message = prompt
    for attempt in (1, 2) if llm else ():
        try:
            text = llm.generate(SYSTEM_PROMPT, message)  # type: ignore[union-attr]
        except LLMError as e:
            log.warning("summary attempt %d failed: %s", attempt, e)
            continue
        reason = validate(text, metrics)
        if reason is None:
            return text, True
        log.warning("summary attempt %d rejected: %s", attempt, reason)
        message = f"{prompt}\n\nYour previous answer was rejected ({reason}). Follow the rules exactly."
    return template_summary(metrics), False


def find_cached(db: Session, portfolio_id: int, digest: str) -> Summary | None:
    return db.scalar(
        select(Summary)
        .where(
            Summary.portfolio_id == portfolio_id,
            Summary.metrics_hash == digest,
            Summary.validated,
            Summary.created_at >= utcnow() - CACHE_FOR,
        )
        .order_by(Summary.id.desc())
        .limit(1)
    )


def create(db: Session, user: User, portfolio: Portfolio, metrics: dict, llm: LLMClient | None) -> Summary:
    text, from_llm = generate_text(llm, metrics)
    row = Summary(
        portfolio_id=portfolio.id,
        user_id=user.id,
        metrics_hash=metrics_hash(metrics),
        metrics_json=metrics,
        text=text,
        validated=from_llm,
        fallback_used=not from_llm,
        model_name=llm.model if llm and from_llm else None,
    )
    db.add(row)
    db.commit()
    return row


def latest(db: Session, portfolio_id: int) -> Summary | None:
    return db.scalar(
        select(Summary).where(Summary.portfolio_id == portfolio_id).order_by(Summary.id.desc()).limit(1)
    )


def as_dict(row: Summary | None, cached: bool = False) -> dict | None:
    if row is None:
        return None
    return {
        "text": row.text,
        "figures": row.metrics_json,
        "fallback_used": row.fallback_used,
        "model_name": row.model_name,
        "created_at": as_utc(row.created_at),
        "cached": cached,
    }
