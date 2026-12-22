from typing import Literal

from pydantic import Field

from app.schemas.common import ApiModel

Interval = Literal["monthly", "half_yearly", "annual"]


class Prices(ApiModel):
    monthly: float | None = Field(None, ge=0)
    half_yearly: float | None = Field(None, ge=0)
    annual: float | None = Field(None, ge=0)


class Limits(ApiModel):
    admins: int = Field(0, ge=0, description="0 = unlimited")
    messagesPerMonth: int = Field(0, ge=0, description="0 = unlimited")


class PlanIn(ApiModel):
    name: str = Field(min_length=1, max_length=60)
    description: str = Field("", max_length=300)
    currency: str = Field("INR", min_length=3, max_length=3)
    prices: Prices
    features: list[str] = Field(default_factory=list, max_length=20)
    limits: Limits = Field(default_factory=Limits)
    active: bool = True
    highlight: bool = False
    sort: int = Field(10, ge=0, le=999)


class PlanCreate(PlanIn):
    id: str = Field(min_length=2, max_length=40)


class PlanPatch(ApiModel):
    name: str | None = Field(None, min_length=1, max_length=60)
    description: str | None = Field(None, max_length=300)
    currency: str | None = Field(None, min_length=3, max_length=3)
    prices: Prices | None = None
    features: list[str] | None = Field(None, max_length=20)
    limits: Limits | None = None
    active: bool | None = None
    highlight: bool | None = None
    sort: int | None = Field(None, ge=0, le=999)


class CheckoutIn(ApiModel):
    planId: str = Field(max_length=40)
    interval: Interval
    gateway: Literal["razorpay", "paytm", "phonepe", "stripe"]


class CancelIn(ApiModel):
    cancel: bool = True
