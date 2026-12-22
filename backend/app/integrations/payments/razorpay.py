"""Razorpay: Orders API + Checkout.js; webhook X-Razorpay-Signature = HMAC-SHA256(body, webhook secret)."""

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

API = "https://api.razorpay.com/v1"


class Razorpay:
    name = "razorpay"

    def _auth(self, cfg: GatewayConfig) -> tuple[str, str]:
        cfg.need("keyId", "keySecret")
        return cfg.public["keyId"], cfg.secrets["keySecret"]

    def test(self, cfg):
        with make_client() as c:
            provider_call(
                lambda: c.get(f"{API}/payments", params={"count": 1}, auth=self._auth(cfg)), "Razorpay"
            )
        return TestResult(True, True, "Connected to Razorpay.")

    def create_checkout(self, cfg, req: CheckoutRequest) -> Checkout:
        auth = self._auth(cfg)
        with make_client() as c:
            r = provider_call(
                lambda: c.post(
                    f"{API}/orders",
                    auth=auth,
                    json={
                        "amount": req.amount,
                        "currency": req.currency,
                        "receipt": req.transaction_id[:40],
                        "notes": {"transaction_id": req.transaction_id},
                    },
                ),
                "Razorpay order",
            )
        order = r.json()
        return Checkout(
            order["id"],
            "razorpay_js",
            {
                "key": cfg.public["keyId"],
                "order_id": order["id"],
                "amount": req.amount,
                "currency": req.currency,
                "name": req.description[:60],
                "description": req.description[:250],
                "prefill": {"email": req.customer_email, "name": req.customer_name},
                "notes": {"transaction_id": req.transaction_id},
            },
        )

    def verify_webhook(self, cfg, body, headers) -> WebhookEvent:
        cfg.need("webhookSecret")
        sig = headers.get("x-razorpay-signature", "")
        expected = hmac.new(cfg.secrets["webhookSecret"].encode(), body, hashlib.sha256).hexdigest()
        if not sig or not hmac.compare_digest(sig, expected):
            raise InvalidSignature("Razorpay signature mismatch")
        data = json.loads(body)
        event = data.get("event", "")
        payload = data.get("payload", {})
        pay = (payload.get("payment") or {}).get("entity") or {}
        refund = (payload.get("refund") or {}).get("entity") or {}
        event_id = headers.get("x-razorpay-event-id") or f"{event}:{pay.get('id') or refund.get('id')}"
        outcome = {
            "payment.captured": "captured",
            "order.paid": "captured",
            "payment.failed": "failed",
            "payment.authorized": "pending",
            "refund.processed": "refunded",
            "refund.failed": "refund_failed",
        }.get(event, "ignored")
        notes = pay.get("notes") or refund.get("notes") or {}
        return WebhookEvent(
            event_id=event_id,
            type=event,
            outcome=outcome,
            order_id=pay.get("order_id", "") or "",
            payment_id=pay.get("id") or refund.get("payment_id", ""),
            amount=pay.get("amount"),
            currency=pay.get("currency", ""),
            method=pay.get("method", ""),
            refund_id=refund.get("id", ""),
            refund_amount=refund.get("amount"),
            transaction_id=(notes.get("transaction_id") if isinstance(notes, dict) else "") or "",
            raw_summary={"event": event, "status": pay.get("status") or refund.get("status")},
        )

    def refund(self, cfg, *, payment_id, order_id, amount, refund_ref) -> RefundResult:
        auth = self._auth(cfg)
        with make_client() as c:
            r = provider_call(
                lambda: c.post(
                    f"{API}/payments/{payment_id}/refund",
                    auth=auth,
                    json={"amount": amount, "receipt": refund_ref[:40]},
                ),
                "Razorpay refund",
            )
        data = r.json()
        return RefundResult(
            data.get("id", ""), "processed" if data.get("status") == "processed" else "pending"
        )
