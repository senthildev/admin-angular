"""PhonePe PG (Standard Checkout v2): OAuth client credentials → /checkout/v2/pay; webhooks
are authenticated by `Authorization: SHA256(username:password)` (credentials set on the
PhonePe dashboard)."""

from __future__ import annotations

import hashlib
import hmac
import json

from app.integrations.payments.base import (
    Checkout,
    CheckoutRequest,
    GatewayConfig,
    InvalidSignature,
    RefundResult,
    TestResult,
    WebhookEvent,
    make_client,
    provider_call,
)

HOSTS = {
    "test": (
        "https://api-preprod.phonepe.com/apis/pg-sandbox",
        "https://api-preprod.phonepe.com/apis/pg-sandbox",
    ),
    "live": ("https://api.phonepe.com/apis/identity-manager", "https://api.phonepe.com/apis/pg"),
}


class PhonePe:
    name = "phonepe"

    def _token(self, cfg: GatewayConfig) -> str:
        cfg.need("clientId", "clientVersion", "clientSecret")
        auth_host, _ = HOSTS[cfg.mode]
        with make_client() as c:
            r = provider_call(
                lambda: c.post(
                    f"{auth_host}/v1/oauth/token",
                    data={
                        "client_id": cfg.public["clientId"],
                        "client_version": cfg.public["clientVersion"],
                        "client_secret": cfg.secrets["clientSecret"],
                        "grant_type": "client_credentials",
                    },
                ),
                "PhonePe auth",
            )
        return r.json()["access_token"]

    def test(self, cfg):
        self._token(cfg)
        return TestResult(True, True, "PhonePe accepted the client credentials.")

    def create_checkout(self, cfg, req: CheckoutRequest) -> Checkout:
        token = self._token(cfg)
        _, pg = HOSTS[cfg.mode]
        with make_client() as c:
            r = provider_call(
                lambda: c.post(
                    f"{pg}/checkout/v2/pay",
                    headers={"Authorization": f"O-Bearer {token}"},
                    json={
                        "merchantOrderId": req.transaction_id,
                        "amount": req.amount,
                        "metaInfo": {"udf1": req.transaction_id},
                        "paymentFlow": {
                            "type": "PG_CHECKOUT",
                            "message": req.description[:100],
                            "merchantUrls": {"redirectUrl": req.return_url},
                        },
                    },
                ),
                "PhonePe order",
            )
        data = r.json()
        return Checkout(data.get("orderId") or req.transaction_id, "redirect", {"url": data["redirectUrl"]})

    def verify_webhook(self, cfg, body, headers) -> WebhookEvent:
        cfg.need("webhookUsername", "webhookPassword")
        expected = hashlib.sha256(
            f"{cfg.public['webhookUsername']}:{cfg.secrets['webhookPassword']}".encode()
        ).hexdigest()
        got = headers.get("authorization", "").removeprefix("SHA256 ").strip()
        if not got or not hmac.compare_digest(got.lower(), expected):
            raise InvalidSignature("PhonePe authorization mismatch")
        evt = json.loads(body)
        typ = evt.get("event") or evt.get("type") or ""
        p = evt.get("payload") or {}
        details = (p.get("paymentDetails") or [{}])[0]
        state = p.get("state", "")
        if typ.startswith("pg.refund") or "refund" in typ.lower():
            outcome = (
                "refunded" if state == "COMPLETED" else "refund_failed" if state == "FAILED" else "pending"
            )
            return WebhookEvent(
                event_id=f"{typ}:{p.get('refundId') or p.get('merchantRefundId')}",
                type=typ,
                outcome=outcome,
                transaction_id=p.get("originalMerchantOrderId", ""),
                refund_id=p.get("refundId", ""),
                refund_amount=p.get("amount"),
                raw_summary={"event": typ, "state": state},
            )
        outcome = {"COMPLETED": "captured", "FAILED": "failed"}.get(state, "pending")
        return WebhookEvent(
            event_id=f"{typ}:{p.get('orderId')}:{state}",
            type=typ,
            outcome=outcome,
            order_id=p.get("orderId", ""),
            transaction_id=p.get("merchantOrderId", ""),
            payment_id=details.get("transactionId", ""),
            amount=p.get("amount"),
            currency="INR",
            method=details.get("paymentMode", ""),
            raw_summary={"event": typ, "state": state},
        )

    def refund(self, cfg, *, payment_id, order_id, amount, refund_ref) -> RefundResult:
        token = self._token(cfg)
        _, pg = HOSTS[cfg.mode]
        with make_client() as c:
            r = provider_call(
                lambda: c.post(
                    f"{pg}/payments/v2/refund",
                    headers={"Authorization": f"O-Bearer {token}"},
                    json={
                        "merchantRefundId": refund_ref,
                        "originalMerchantOrderId": order_id,
                        "amount": amount,
                    },
                ),
                "PhonePe refund",
            )
        data = r.json()
        return RefundResult(
            data.get("refundId", refund_ref), "processed" if data.get("state") == "COMPLETED" else "pending"
        )
