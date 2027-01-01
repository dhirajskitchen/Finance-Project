from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import owned_portfolio, require_scopes
from app.core.db import get_db
from app.core.security import PORTFOLIO_READ
from app.models import User
from app.services.risk import portfolio_risk

router = APIRouter(prefix="/portfolios", tags=["risk"])


@router.get("/{portfolio_id}/risk")
def risk(
    portfolio_id: int,
    method: Literal["historical", "parametric", "monte_carlo"] = Query("historical"),
    db: Session = Depends(get_db),
    user: User = Depends(require_scopes(PORTFOLIO_READ)),
):
    """Computed from the current holdings, so an edit shows up at once. All three VaR methods are always
    returned; `method` picks the one behind the histogram."""
    result = portfolio_risk(db, owned_portfolio(db, user, portfolio_id), method)
    if result is None:
        raise HTTPException(404, "Add a holding with price history to see risk figures")
    return result
