from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class IdentityOut(BaseModel):
    provider: str
    email: str
    created_at: datetime

    model_config = {"from_attributes": True}


class UserOut(BaseModel):
    id: int
    email: str
    name: str | None
    avatar_url: str | None
    role: str
    scopes: list[str]
    default_currency: str
    identities: list[IdentityOut]


class UserUpdate(BaseModel):
    default_currency: Literal["USD", "INR"]
