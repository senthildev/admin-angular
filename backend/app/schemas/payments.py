from typing import Literal

from pydantic import Field

from app.schemas.common import ApiModel


class GatewayUpdate(ApiModel):
    enabled: bool | None = None
    mode: Literal["test", "live"] | None = None
    public: dict[str, str] | None = None
    #: New secret values; empty strings keep what's stored.
    secrets: dict[str, str] | None = None
    currencies: list[str] | None = Field(None, max_length=10)
    defaultCurrency: str | None = Field(None, min_length=3, max_length=3)


class RefundIn(ApiModel):
    #: Minor units (paise/cents); omit for a full refund of what's left.
    amount: int | None = Field(None, gt=0)
    reason: str = Field("", max_length=200)
    password: str = Field(min_length=1, max_length=128)
