"""Payment transactions (`paymentTransactions`) and verified webhook processing.

A transaction's status only moves forward on *verified* provider webhooks (never on a browser
redirect). Webhook events are stored once in `paymentWebhookEvents/{gateway}:{eventId}`, so
retries and replays are no-ops.

Statuses: created → pending → captured → partially_refunded / refunded, or failed.
"""

from __future__ import annotations

import csv
import io
import secrets as pysecrets
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta

from app.core.exceptions import Conflict, NotFound, ValidationFailed
from app.integrations.payments import ADAPTERS
from app.integrations.payments.base import CheckoutRequest, WebhookEvent
from app.repositories.base import Database, Filter, ListQuery, now
from app.services import audit, notifications
from app.services.payments import gateways
from app.services.users import search_tokens

COLLECTION = "paymentTransactions"
EVENTS = "paymentWebhookEvents"
STATUSES = ("created", "pending", "captured", "failed", "refunded", "partially_refunded")
SORTS = {"createdAt", "amount", "status"}
MAX_TIMELINE = 100


def _entry(kind: str, message: str, **extra) -> dict:
    return {
        "at": now(),
        "kind": kind,
        "message": message,
        **{k: v for k, v in extra.items() if v not in (None, "")},
    }


def _tokens(tx: dict) -> list[str]:
    user = tx.get("user") or {}
    return search_tokens(
        tx.get("id", ""),
        tx.get("orderId", ""),
        tx.get("providerPaymentId", ""),
        user.get("email", ""),
        user.get("name", ""),
    )


def create_checkout(
    db: Database,
    *,
    gateway: str,
    amount: int,
    currency: str,
    purpose: str,
    description: str,
    user: dict,
    metadata: dict | None = None,
    return_url: str = "",
    cancel_url: str = "",
    callback_url: str = "",
) -> dict:
    if amount <= 0:
        raise ValidationFailed("The amount must be greater than zero.")
    doc = db.repo(gateways.COLLECTION).get(gateway) or {}
    if not doc.get("enabled"):
        raise ValidationFailed(
            f"{gateways.FIELDS.get(gateway, {}).get('label', gateway)} is not enabled.",
            code="gateway_disabled",
        )
    if currency not in (doc.get("currencies") or [doc.get("defaultCurrency")]):
        raise ValidationFailed(f"{currency} is not enabled for this gateway.", code="currency_not_enabled")
    tx_id = f"txn_{pysecrets.token_hex(10)}"
    tx = {
        "gateway": gateway,
        "mode": doc.get("mode", "test"),
        "amount": int(amount),
        "currency": currency,
        "purpose": purpose,
        "description": description[:200],
        "status": "created",
        "user": {k: user.get(k, "") for k in ("uid", "name", "email")},
        "uid": user.get("uid", ""),
        "metadata": metadata or {},
        "orderId": "",
        "providerPaymentId": "",
        "method": "",
        "capturedAmount": 0,
        "refundedAmount": 0,
        "refundStatus": "none",
        "refunds": [],
        "flags": [],
        "timeline": [_entry("created", f"Checkout started with {gateways.FIELDS[gateway]['label']}")],
    }
    repo = db.repo(COLLECTION)
    repo.create({**tx, "searchTokens": _tokens({**tx, "id": tx_id})}, tx_id)
    try:
        checkout = ADAPTERS[gateway].create_checkout(
            gateways.config(db, gateway),
            CheckoutRequest(
                transaction_id=tx_id,
                amount=int(amount),
                currency=currency,
                description=description,
                customer_email=user.get("email", ""),
                customer_name=user.get("name", ""),
                customer_id=user.get("uid", ""),
                return_url=return_url,
                cancel_url=cancel_url,
                callback_url=callback_url,
            ),
        )
    except Exception as exc:
        repo.update(
            tx_id,
            {
                "status": "failed",
                "timeline": tx["timeline"] + [_entry("error", "The gateway rejected the order")],
            },
        )
        raise exc
    timeline = tx["timeline"] + [_entry("order", "Order created at the gateway", orderId=checkout.order_id)]
    repo.update(
        tx_id,
        {
            "status": "pending",
            "orderId": checkout.order_id,
            "timeline": timeline,
            "searchTokens": _tokens({**tx, "id": tx_id, "orderId": checkout.order_id}),
        },
    )
    return {
        "transactionId": tx_id,
        "gateway": gateway,
        "orderId": checkout.order_id,
        "kind": checkout.kind,
        "params": checkout.params,
    }


def _find(db: Database, gateway: str, event: WebhookEvent) -> dict | None:
    repo = db.repo(COLLECTION)
    if event.transaction_id:
        tx = repo.get(event.transaction_id)
        if tx and tx.get("gateway") == gateway:
            return tx
    for field, value in (("orderId", event.order_id), ("providerPaymentId", event.payment_id)):
        if value:
            found = repo.scan([Filter(field, "==", value)], limit=2)
            found = [t for t in found if t.get("gateway") == gateway]
            if found:
                return found[0]
    return None


def apply_event(db: Database, gateway: str, event: WebhookEvent) -> dict:
    """Records a verified webhook event once and applies it to its transaction."""
    event_doc = f"{gateway}:{event.event_id}"[:200]
    if not db.repo(EVENTS).create_if_absent(
        event_doc,
        {
            "gateway": gateway,
            "eventId": event.event_id,
            "type": event.type,
            "outcome": event.outcome,
            "orderId": event.order_id,
            "paymentId": event.payment_id,
            "refundId": event.refund_id,
            "amount": event.amount,
            "refundAmount": event.refund_amount,
            "summary": event.raw_summary,
            "transactionId": "",
            "processed": False,
        },
    ):
        return {"duplicate": True}
    tx = _find(db, gateway, event)
    if tx is None:
        db.repo(EVENTS).update(event_doc, {"processed": True, "note": "no matching transaction"})
        return {"duplicate": False, "matched": False}
    updates = _transition(tx, event)
    db.repo(COLLECTION).update(tx["id"], updates)
    db.repo(EVENTS).update(event_doc, {"processed": True, "transactionId": tx["id"]})
    merged = {**tx, **updates}
    if event.outcome == "captured" and tx.get("status") != "captured":
        notifications.notify(
            db,
            title="Payment received",
            type="payment",
            permission="payment.view",
            body=f"{_money(merged['capturedAmount'], merged['currency'])} via {gateways.FIELDS[gateway]['label']}",
            route=f"/payments/transactions/{tx['id']}",
        )
        if merged.get("purpose") == "subscription" and not merged.get("flags"):
            from app.services.subscriptions import service as subscriptions

            subscriptions.activate_from_transaction(db, merged)
    elif event.outcome == "failed" and tx.get("status") not in ("captured", "failed"):
        notifications.notify(
            db,
            title="Payment failed",
            type="payment",
            permission="payment.view",
            body=f"{_money(tx['amount'], tx['currency'])} via {gateways.FIELDS[gateway]['label']}",
            route=f"/payments/transactions/{tx['id']}",
        )
    return {"duplicate": False, "matched": True, "transactionId": tx["id"], "status": merged.get("status")}


def _transition(tx: dict, e: WebhookEvent) -> dict:
    timeline = list(tx.get("timeline") or [])
    u: dict = {}
    status = tx.get("status")
    if e.outcome == "captured":
        if status not in ("captured", "partially_refunded", "refunded"):
            amount = e.amount if e.amount is not None else tx["amount"]
            flags = list(tx.get("flags") or [])
            if amount != tx["amount"]:
                flags.append("amount_mismatch")
            if e.currency and e.currency.upper() != tx["currency"]:
                flags.append("currency_mismatch")
            u.update(
                status="captured",
                capturedAmount=amount,
                capturedAt=now(),
                flags=flags,
                providerPaymentId=e.payment_id or tx.get("providerPaymentId", ""),
                method=e.method or tx.get("method", ""),
            )
            timeline.append(_entry("captured", "Payment captured (verified webhook)", paymentId=e.payment_id))
            if flags:
                timeline.append(
                    _entry("review", "Amount or currency differs from the order. Review before fulfilling.")
                )
    elif e.outcome == "failed":
        if status not in ("captured", "partially_refunded", "refunded"):
            u["status"] = "failed"
            timeline.append(_entry("failed", "Payment failed (verified webhook)"))
    elif e.outcome == "pending":
        if status == "created":
            u["status"] = "pending"
        timeline.append(_entry("pending", f"Gateway reported {e.type or 'pending'}"))
    elif e.outcome in ("refunded", "refund_failed"):
        refunds = [dict(r) for r in tx.get("refunds") or []]
        match = next((r for r in refunds if e.refund_id and r.get("providerRefundId") == e.refund_id), None)
        match = match or next((r for r in refunds if r.get("status") == "pending"), None)
        if e.outcome == "refunded":
            amount = e.refund_amount if e.refund_amount is not None else (match or {}).get("amount", 0)
            if match:
                match.update(
                    status="processed",
                    providerRefundId=e.refund_id or match.get("providerRefundId", ""),
                    processedAt=now(),
                )
            else:
                refunds.append(
                    {
                        "id": e.refund_id,
                        "amount": amount,
                        "status": "processed",
                        "providerRefundId": e.refund_id,
                        "requestedAt": now(),
                        "processedAt": now(),
                        "reason": "Refunded at the gateway",
                    }
                )
            refunded = sum(int(r.get("amount") or 0) for r in refunds if r.get("status") == "processed")
            captured = int(tx.get("capturedAmount") or tx["amount"])
            u.update(
                refundedAmount=refunded,
                refunds=refunds,
                status="refunded" if refunded >= captured else "partially_refunded",
                refundStatus="refunded" if refunded >= captured else "partial",
            )
            timeline.append(
                _entry(
                    "refund", f"Refund of {_money(amount, tx['currency'])} processed", refundId=e.refund_id
                )
            )
        else:
            if match:
                match["status"] = "failed"
            u.update(
                refunds=refunds,
                refundStatus="failed" if not tx.get("refundedAmount") else tx.get("refundStatus"),
            )
            timeline.append(_entry("refund_failed", "The gateway rejected a refund"))
    else:
        timeline.append(_entry("event", f"Ignored event {e.type}"))
    u["timeline"] = timeline[-MAX_TIMELINE:]
    return u


def _money(minor: int, currency: str) -> str:
    return f"{currency} {minor / 100:,.2f}"


def _filters(params: dict) -> tuple[list[Filter], str | None]:
    f: list[Filter] = []
    for key in ("gateway", "status", "currency", "uid", "purpose"):
        v = params.get(key)
        if v:
            if key == "status" and v not in STATUSES:
                raise ValidationFailed("Unknown status.")
            f.append(Filter(key, "==", v.upper() if key == "currency" else v))
    if params.get("from"):
        f.append(Filter("createdAt", ">=", params["from"]))
    if params.get("to"):
        f.append(Filter("createdAt", "<", params["to"] + timedelta(days=1)))
    amount_sort = None
    if params.get("minAmount") is not None:
        f.append(Filter("amount", ">=", int(params["minAmount"])))
        amount_sort = "amount"
    if params.get("maxAmount") is not None:
        f.append(Filter("amount", "<=", int(params["maxAmount"])))
        amount_sort = "amount"
    q = (params.get("q") or "").strip().lower()
    if q:
        f.append(Filter("searchTokens", "array_contains", q[:20]))
    return f, amount_sort


def list_page(
    db: Database, params: dict, page: int, page_size: int, sort: str = "createdAt", desc: bool = True
):
    if sort not in SORTS:
        raise ValidationFailed("Unsupported sort field.")
    filters, amount_sort = _filters(params)
    if amount_sort and sort != "amount" and params.get("from") is None:
        sort = "amount"  # Firestore orders by the range field first
    res = db.repo(COLLECTION).list(
        ListQuery(filters=filters, order_by=sort, descending=desc, page=page, page_size=page_size)
    )
    res.items = [_row(t) for t in res.items]
    return res


def _row(t: dict) -> dict:
    return {
        k: t.get(k)
        for k in (
            "id",
            "orderId",
            "providerPaymentId",
            "user",
            "gateway",
            "mode",
            "amount",
            "currency",
            "method",
            "status",
            "refundStatus",
            "refundedAmount",
            "capturedAmount",
            "purpose",
            "description",
            "createdAt",
            "flags",
        )
    }


def detail(db: Database, tx_id: str) -> dict:
    tx = db.repo(COLLECTION).get(tx_id)
    if not tx:
        raise NotFound("Transaction not found.")
    events = db.repo(EVENTS).scan([Filter("transactionId", "==", tx_id)], limit=50)
    audits = db.repo("auditLogs").scan([Filter("resourceId", "==", tx_id)], limit=50)
    tx.pop("searchTokens", None)
    return {
        **tx,
        "webhookEvents": sorted(events, key=lambda e: e.get("createdAt") or now()),
        "audit": [{k: a.get(k) for k in ("action", "summary", "actorEmail", "createdAt")} for a in audits],
    }


def request_refund(db: Database, principal, tx_id: str, amount: int | None, reason: str) -> dict:
    tx = db.repo(COLLECTION).get(tx_id)
    if not tx:
        raise NotFound("Transaction not found.")
    if tx.get("status") not in ("captured", "partially_refunded"):
        raise Conflict("Only captured payments can be refunded.", code="not_refundable")
    pending = sum(int(r.get("amount") or 0) for r in tx.get("refunds") or [] if r.get("status") == "pending")
    available = int(tx.get("capturedAmount") or 0) - int(tx.get("refundedAmount") or 0) - pending
    amount = available if amount is None else int(amount)
    if amount <= 0 or amount > available:
        raise ValidationFailed(
            f"You can refund up to {_money(available, tx['currency'])}.", code="refund_too_large"
        )
    ref = f"rf_{pysecrets.token_hex(8)}"
    result = ADAPTERS[tx["gateway"]].refund(
        gateways.config(db, tx["gateway"]),
        payment_id=tx.get("providerPaymentId", ""),
        order_id=tx.get("orderId") or tx_id,
        amount=amount,
        refund_ref=ref,
    )
    refunds = list(tx.get("refunds") or []) + [
        {
            "id": ref,
            "amount": amount,
            "status": "pending",
            "providerRefundId": result.refund_id,
            "reason": reason[:200],
            "requestedAt": now(),
            "requestedBy": principal.email,
        }
    ]
    timeline = list(tx.get("timeline") or []) + [
        _entry(
            "refund_requested", f"Refund of {_money(amount, tx['currency'])} requested", by=principal.email
        )
    ]
    # The final refund state is set by the gateway's verified webhook.
    db.repo(COLLECTION).update(
        tx_id, {"refunds": refunds, "refundStatus": "pending", "timeline": timeline[-MAX_TIMELINE:]}
    )
    audit.record(
        db,
        principal,
        "payment.refund_requested",
        resource_type="payments",
        resource_id=tx_id,
        summary=f"Refund {_money(amount, tx['currency'])} requested",
        metadata={"amount": amount, "reason": reason[:200]},
    )
    return {"refundId": ref, "status": "pending", "amount": amount}


EXPORT_COLUMNS = [
    "id",
    "orderId",
    "providerPaymentId",
    "createdAt",
    "gateway",
    "mode",
    "status",
    "amount",
    "currency",
    "capturedAmount",
    "refundedAmount",
    "method",
    "purpose",
    "userName",
    "userEmail",
    "description",
]


def export_csv(db: Database, params: dict, limit: int = 5000) -> str:
    filters, _ = _filters(params)
    rows = db.repo(COLLECTION).scan(filters, order_by="createdAt", descending=True, limit=limit)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(EXPORT_COLUMNS)
    for t in rows:
        user = t.get("user") or {}
        values = {
            **t,
            "userName": user.get("name", ""),
            "userEmail": user.get("email", ""),
            "amount": f"{int(t.get('amount') or 0) / 100:.2f}",
            "capturedAmount": f"{int(t.get('capturedAmount') or 0) / 100:.2f}",
            "refundedAmount": f"{int(t.get('refundedAmount') or 0) / 100:.2f}",
        }
        w.writerow([_csv_safe(values.get(c, "")) for c in EXPORT_COLUMNS])
    return out.getvalue()


def _csv_safe(v) -> str:
    s = v.isoformat() if isinstance(v, datetime) else str(v if v is not None else "")
    return "'" + s if s[:1] in ("=", "+", "-", "@") else s  # no formula injection in spreadsheets


def summary(db: Database, days: int = 30) -> dict:
    since = datetime.now(UTC) - timedelta(days=days)
    rows = db.repo(COLLECTION).scan([Filter("createdAt", ">=", since)], order_by="createdAt", limit=5000)
    by_status = Counter(t.get("status") for t in rows)
    captured = [t for t in rows if t.get("status") in ("captured", "partially_refunded", "refunded")]
    revenue: dict[str, int] = defaultdict(int)
    refunded: dict[str, int] = defaultdict(int)
    by_gateway: dict[str, int] = defaultdict(int)
    for t in captured:
        revenue[t["currency"]] += int(t.get("capturedAmount") or 0)
        refunded[t["currency"]] += int(t.get("refundedAmount") or 0)
        by_gateway[t["gateway"]] += 1
    currency = max(revenue, key=revenue.get) if revenue else "INR"
    days_list = [(since + timedelta(days=i + 1)).date() for i in range(days)]
    series = defaultdict(int)
    for t in captured:
        if t["currency"] == currency and t.get("createdAt"):
            series[t["createdAt"].date()] += int(t.get("capturedAmount") or 0)
    recent = db.repo(COLLECTION).scan(order_by="createdAt", descending=True, limit=8)
    return {
        "days": days,
        "currency": currency,
        "transactions": len(rows),
        "byStatus": dict(by_status),
        "revenue": dict(revenue),
        "refunded": dict(refunded),
        "byGateway": dict(by_gateway),
        "successRate": round(100 * len(captured) / len(rows), 1) if rows else None,
        "series": {
            "labels": [d.isoformat() for d in days_list],
            "values": [series.get(d, 0) for d in days_list],
        },
        "recent": [_row(t) for t in recent],
        "gatewaysEnabled": [g["id"] for g in gateways.enabled(db)],
    }
