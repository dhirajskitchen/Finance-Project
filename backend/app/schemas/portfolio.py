from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

Currency = Literal["USD", "INR"]


class PortfolioName(BaseModel):
    name: str = Field(min_length=1, max_length=100)

    @field_validator("name")
    @classmethod
    def strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("name must not be blank")
        return v


class PortfolioIn(PortfolioName):
    base_currency: Currency | None = None  # defaults to the user's setting


class TickerIn(BaseModel):
    ticker: str = Field(min_length=1, max_length=20, pattern=r"^\s*[A-Za-z0-9.\-]{1,20}\s*$")

    @field_validator("ticker")
    @classmethod
    def upper(cls, v: str) -> str:
        return v.strip().upper()


class HoldingUpdate(BaseModel):
    quantity: float = Field(gt=0, le=1e9, allow_inf_nan=False)
    avg_price: float = Field(ge=0, le=1e9, allow_inf_nan=False)


class HoldingIn(TickerIn, HoldingUpdate):
    pass


class HoldingOut(BaseModel):
    id: int
    ticker: str
    quantity: float
    avg_price: float

    model_config = {"from_attributes": True}


class PortfolioOut(BaseModel):
    id: int
    name: str
    base_currency: str
    created_at: datetime | None
    holdings: list[HoldingOut]

    model_config = {"from_attributes": True}
