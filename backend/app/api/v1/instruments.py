from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_scopes
from app.core.db import get_db
from app.core.security import SIGNALS_READ
from app.models import Ticker
from app.schemas.stocks import TickerOut
from app.services import instruments

router = APIRouter(
    prefix="/instruments", tags=["instruments"], dependencies=[Depends(require_scopes(SIGNALS_READ))]
)


@router.get("", response_model=list[TickerOut])
def list_instruments(db: Session = Depends(get_db)):
    """Everything currently tracked."""
    return list(db.scalars(select(Ticker).where(Ticker.is_active).order_by(Ticker.symbol)))


@router.get("/search")
def search(q: str = Query(min_length=1, max_length=40), db: Session = Depends(get_db)):
    """Type-ahead by symbol or name. `tracked: false` means picking it starts a backfill."""
    return instruments.search(db, q)
