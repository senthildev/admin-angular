"""Payment gateway adapter contract.

Adapters never decide that a payment succeeded from a browser callback: they create orders,
verify webhook signatures, normalise verified webhook events and issue refunds. Amounts are
integers in minor units (paise, cents) everywhere in the admin platform.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from app.core.exceptions import ProviderError

GATEWAYS = ("razorpay", "paytm", "phonepe", "stripe")


@dataclass
class GatewayConfig:
    """Resolved configuration: public values plus decrypted secrets (server-side only)."""

    gateway: str
    mode: str  # "test" | "live"
    public: dict[str, str] = field(default_factory=dict)
    secrets: dict[str, str] = field(default_factory=dict)

    def need(self, *keys: str) -> None:
        missing = [k for k in keys if not (self.public.get(k) or self.secrets.get(k))]
        if missing:
            from app.core.exceptions import NotConfigured

            raise NotConfigured(
                f"{self.gateway.title()} is missing: {', '.join(missing)}.", code="gateway_not_configured"
            )


@dataclass
class CheckoutRequest:
    transaction_id: str
    amount: int
    currency: str
    description: str
    customer_email: str = ""
    customer_name: str = ""
    customer_id: str = ""
    return_url: str = ""
    cancel_url: str = ""
    callback_url: str = ""


@dataclass
class Checkout:
    """What the browser needs to open the provider's checkout."""

    order_id: str
    kind: str  # "razorpay_js" | "redirect" | "form_post"
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class WebhookEvent:
    event_id: str
    type: str
    #: normalised: captured | failed | pending | refunded | refund_failed | ignored
    outcome: str
    order_id: str = ""
    payment_id: str = ""
    amount: int | None = None
    currency: str = ""
    method: str = ""
    refund_id: str = ""
    refund_amount: int | None = None
    transaction_id: str = ""
    raw_summary: dict[str, Any] = field(default_factory=dict)


@dataclass
class RefundResult:
    refund_id: str
    status: str  # "pending" | "processed"


@dataclass
class TestResult:
    ok: bool
    supported: bool
    message: str


class Gateway(Protocol):
    name: str

    def test(self, cfg: GatewayConfig) -> TestResult: ...

    def create_checkout(self, cfg: GatewayConfig, req: CheckoutRequest) -> Checkout: ...

    def verify_webhook(self, cfg: GatewayConfig, body: bytes, headers: dict[str, str]) -> WebhookEvent: ...

    def refund(
        self, cfg: GatewayConfig, *, payment_id: str, order_id: str, amount: int, refund_ref: str
    ) -> RefundResult: ...


class InvalidSignature(Exception):
    pass


#: Tests replace this with an httpx.MockTransport-backed client factory.
def make_client(timeout: float = 15.0) -> httpx.Client:
    return httpx.Client(timeout=timeout, transport=_transport)


_transport: httpx.BaseTransport | None = None


def set_transport(transport: httpx.BaseTransport | None) -> None:
    global _transport
    _transport = transport


def provider_call(fn, what: str):
    try:
        r = fn()
    except httpx.HTTPError as exc:
        raise ProviderError(f"{what}: the gateway could not be reached.") from exc
    if r.status_code >= 400:
        try:
            body = r.json()
        except ValueError:
            body = {}
        msg = (body.get("error") or {}) if isinstance(body.get("error"), dict) else {}
        detail = (
            msg.get("description")
            or msg.get("message")
            or body.get("message")
            or body.get("error_description")
            or ""
        )
        raise ProviderError(f"{what} failed ({r.status_code}){': ' + str(detail)[:200] if detail else ''}.")
    return r


def decimal_amount(minor: int) -> str:
    return f"{minor // 100}.{minor % 100:02d}"


def minor_amount(value: Any) -> int:
    from decimal import Decimal

    return int((Decimal(str(value)) * 100).to_integral_value())
