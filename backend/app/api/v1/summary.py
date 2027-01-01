from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import owned_portfolio, require_scopes
from app.core.db import get_db
from app.core.security import PORTFOLIO_READ, SUMMARY_GENERATE, utcnow
from app.models import User
from app.services import summary as service
from app.services.llm_client import LLMClient, get_llm

router = APIRouter(prefix="/portfolios", tags=["summary"])


@router.get("/{portfolio_id}/summary")
def latest(
    portfolio_id: int, db: Session = Depends(get_db), user: User = Depends(require_scopes(PORTFOLIO_READ))
):
    """The most recent summary, if any, and what is left of today's quota."""
    p = owned_portfolio(db, user, portfolio_id)
    return {"summary": service.as_dict(service.latest(db, p.id)), "quota": service.quota(db, user)}


@router.post("/{portfolio_id}/summary")
def generate(
    portfolio_id: int,
    regenerate: bool = Query(False, description="Skip the stored summary for unchanged figures"),
    db: Session = Depends(get_db),
    user: User = Depends(require_scopes(SUMMARY_GENERATE)),
    llm: LLMClient | None = Depends(get_llm),
):
    p = owned_portfolio(db, user, portfolio_id)
    metrics = service.build_metrics(db, p)
    if metrics is None:
        raise HTTPException(409, "Add a holding with price history first")
    if not regenerate:
        hit = service.find_cached(db, p.id, service.metrics_hash(metrics))
        if hit:  # free: no LLM call, so it doesn't count against the quota
            return {"summary": service.as_dict(hit, cached=True), "quota": service.quota(db, user)}
    quota = service.quota(db, user)
    if quota["remaining"] <= 0:
        wait = int((quota["resets_at"] - utcnow()).total_seconds())
        raise HTTPException(
            429, f"You've used all {quota['limit']} summaries for today", headers={"Retry-After": str(wait)}
        )
    row = service.create(db, user, p, metrics, llm)
    return {"summary": service.as_dict(row), "quota": service.quota(db, user)}
