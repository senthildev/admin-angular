"""Stripe: Checkout Sessions; webhook Stripe-Signature `t=..,v1=..` = HMAC-SHA256("{t}.{body}")."""

from __future__ import annotations

import hashlib
import hmac
import json
import time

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

API = "https://api.stripe.com/v1"
TOLERANCE_S = 300


class Stripe:
    name = "stripe"

    def _headers(self, cfg: GatewayConfig) -> dict:
        cfg.need("secretKey")
        return {"Authorization": f"Bearer {cfg.secrets['secretKey']}"}

    def test(self, cfg):
        with make_client() as c:
            provider_call(lambda: c.get(f"{API}/balance", headers=self._headers(cfg)), "Stripe")
        return TestResult(True, True, "Connected to Stripe.")

    def create_checkout(self, cfg, req: CheckoutRequest) -> Checkout:
        form = {
            "mode": "payment",
            "success_url": req.return_url,
            "cancel_url": req.cancel_url or req.return_url,
            "client_reference_id": req.transaction_id,
            "metadata[transaction_id]": req.transaction_id,
            "payment_intent_data[metadata][transaction_id]": req.transaction_id,
            "line_items[0][quantity]": "1",
            "line_items[0][price_data][currency]": req.currency.lower(),
            "line_items[0][price_data][unit_amount]": str(req.amount),
            "line_items[0][price_data][product_data][name]": req.description[:120],
        }
        if req.customer_email:
            form["customer_email"] = req.customer_email
        with make_client() as c:
            r = provider_call(
                lambda: c.post(f"{API}/checkout/sessions", headers=self._headers(cfg), data=form),
                "Stripe checkout",
            )
        s = r.json()
        return Checkout(s["id"], "redirect", {"url": s["url"]})

    def verify_webhook(self, cfg, body, headers) -> WebhookEvent:
        cfg.need("webhookSecret")
        parts = dict(p.split("=", 1) for p in headers.get("stripe-signature", "").split(",") if "=" in p)
        ts, sigs = (
            parts.get("t", ""),
            [
                v
                for k, v in (
                    p.split("=", 1) for p in headers.get("stripe-signature", "").split(",") if "=" in p
                )
                if k == "v1"
            ],
        )
        if not ts.isdigit() or abs(time.time() - int(ts)) > TOLERANCE_S:
            raise InvalidSignature("Stripe timestamp outside tolerance")
        expected = hmac.new(
            cfg.secrets["webhookSecret"].encode(), f"{ts}.".encode() + body, hashlib.sha256
        ).hexdigest()
        if not any(hmac.compare_digest(s, expected) for s in sigs):
            raise InvalidSignature("Stripe signature mismatch")
        evt = json.loads(body)
        obj = (evt.get("data") or {}).get("object") or {}
        typ = evt.get("type", "")
        meta = obj.get("metadata") or {}
        base = dict(
            event_id=evt.get("id", ""),
            type=typ,
            raw_summary={"type": typ, "status": obj.get("status")},
            transaction_id=meta.get("transaction_id") or obj.get("client_reference_id") or "",
        )
        if typ in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
            paid = obj.get("payment_status") == "paid"
            return WebhookEvent(
                **base,
                outcome="captured" if paid else "pending",
                order_id=obj.get("id", ""),
                payment_id=obj.get("payment_intent") or "",
                amount=obj.get("amount_total"),
                currency=(obj.get("currency") or "").upper(),
                method="card",
            )
        if typ in ("checkout.session.async_payment_failed", "checkout.session.expired"):
            return WebhookEvent(**base, outcome="failed", order_id=obj.get("id", ""))
        if typ == "payment_intent.payment_failed":
            return WebhookEvent(**base, outcome="failed", payment_id=obj.get("id", ""))
        if typ == "charge.refunded":
            return WebhookEvent(
                **base,
                outcome="refunded",
                payment_id=obj.get("payment_intent") or "",
                refund_id=((obj.get("refunds") or {}).get("data") or [{}])[0].get("id", ""),
                refund_amount=obj.get("amount_refunded"),
            )
        return WebhookEvent(**base, outcome="ignored")

    def refund(self, cfg, *, payment_id, order_id, amount, refund_ref) -> RefundResult:
        with make_client() as c:
            r = provider_call(
                lambda: c.post(
                    f"{API}/refunds",
                    headers={**self._headers(cfg), "Idempotency-Key": refund_ref},
                    data={
                        "payment_intent": payment_id,
                        "amount": str(amount),
                        "metadata[refund_ref]": refund_ref,
                    },
                ),
                "Stripe refund",
            )
        data = r.json()
        return RefundResult(
            data.get("id", ""), "processed" if data.get("status") == "succeeded" else "pending"
        )
