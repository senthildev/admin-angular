"""This installation's subscription.

- Plans: `subscriptionPlans` (seeded by app/services/plans.py, editable).
- Current: `systemSettings/subscription`. Paid features activate only in
  `activate_from_transaction`, which runs from a *verified* payment webhook.
- History: `subscriptionHistory`; invoices: `invoices` (numbered INV-<year>-<seq>).

Effective status is computed on read (no scheduler needed): an active plan past its renewal
date becomes `past_due`, or `expired` if it was cancelled at period end.
"""

from __future__ import annotations

import html
import re
from datetime import UTC, datetime, timedelta

from app.core.exceptions import Conflict, NotFound, ValidationFailed
from app.repositories.base import Database, Filter, now
from app.services import audit, notifications, plans
from app.services.payments import gateways, transactions
from app.services.permissions import CONSOLE_PERMISSION

CURRENT = ("systemSettings", "subscription")
HISTORY = "subscriptionHistory"
INVOICES = "invoices"
INTERVALS = {"monthly": 30, "half_yearly": 182, "annual": 365}
INTERVAL_LABEL = {"monthly": "Monthly", "half_yearly": "Half-yearly", "annual": "Annual"}
PLAN_ID = re.compile(r"^[a-z][a-z0-9_]{1,39}$")


# -- plans ------------------------------------------------------------------------------------


def list_plans(db: Database, include_inactive: bool = False) -> list[dict]:
    items = db.repo(plans.COLLECTION).scan(limit=100)
    if not include_inactive:
        items = [p for p in items if p.get("active", True)]
    return sorted(items, key=lambda p: (p.get("sort", 99), p.get("name", "")))


def _validate_plan(data: dict) -> dict:
    prices = data.get("prices") or {}
    clean = {}
    for k, v in prices.items():
        if k not in INTERVALS:
            raise ValidationFailed(f"Unknown billing interval {k}.")
        if v is not None:
            if not isinstance(v, int | float) or v < 0 or v > 10_000_000:
                raise ValidationFailed("Prices must be between 0 and 10,000,000.")
            clean[k] = round(float(v), 2)
    if not clean:
        raise ValidationFailed("Set a price for at least one billing interval.")
    return {**data, "prices": clean, "currency": str(data.get("currency", "INR")).upper()[:3]}


def create_plan(db: Database, data: dict) -> dict:
    plan_id = data.pop("id")
    if not PLAN_ID.match(plan_id):
        raise ValidationFailed("Plan IDs use lowercase letters, digits and underscores.")
    if db.repo(plans.COLLECTION).get(plan_id):
        raise Conflict("A plan with this ID already exists.")
    return db.repo(plans.COLLECTION).create(_validate_plan(data), plan_id)


def update_plan(db: Database, plan_id: str, data: dict) -> dict:
    current = db.repo(plans.COLLECTION).get(plan_id)
    if not current:
        raise NotFound("Plan not found.")
    merged = {**{k: v for k, v in current.items() if k not in ("id", "createdAt", "updatedAt")}, **data}
    return db.repo(plans.COLLECTION).update(plan_id, _validate_plan(merged))


def delete_plan(db: Database, plan_id: str) -> None:
    sub = db.repo(CURRENT[0]).get(CURRENT[1]) or {}
    if sub.get("planId") == plan_id and sub.get("status") in ("active", "trialing", "past_due"):
        raise Conflict("This plan is in use. Deactivate it instead.", code="plan_in_use")
    db.repo(plans.COLLECTION).delete(plan_id)


# -- current subscription ------------------------------------------------------------------------


def _effective(sub: dict) -> dict:
    if not sub or not sub.get("planId"):
        return {"status": "none"}
    out = dict(sub)
    renews = sub.get("renewsAt")
    ts = now()
    if renews and renews < ts and sub.get("status") in ("active", "trialing"):
        out["status"] = (
            "expired" if sub.get("cancelAtPeriodEnd") or sub.get("status") == "trialing" else "past_due"
        )
    out["daysRemaining"] = max(0, (renews - ts).days) if renews else None
    return out


def usage(db: Database, plan: dict | None) -> list[dict]:
    console_roles = [
        r["id"] for r in db.repo("roles").scan(limit=100) if CONSOLE_PERMISSION in r.get("permissions", [])
    ]
    admins = 0
    for i in range(0, len(console_roles), 10):
        admins += db.repo("users").count([Filter("role", "in", console_roles[i : i + 10])])
    month_start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    messages = db.repo("messageDeliveries").count([Filter("createdAt", ">=", month_start)])
    limits = (plan or {}).get("limits") or {}
    return [
        {"key": "admins", "label": "Console users", "used": admins, "limit": limits.get("admins")},
        {
            "key": "messagesPerMonth",
            "label": "Messages this month",
            "used": messages,
            "limit": limits.get("messagesPerMonth"),
        },
    ]


def current(db: Database) -> dict:
    sub = _effective(db.repo(CURRENT[0]).get(CURRENT[1]) or {})
    plan = db.repo(plans.COLLECTION).get(sub["planId"]) if sub.get("planId") else None
    enabled = gateways.enabled(db)
    return {
        "subscription": sub,
        "plan": plan,
        "usage": usage(db, plan),
        "gateways": [
            {
                "id": g["id"],
                "label": gateways.FIELDS[g["id"]]["label"],
                "currencies": g.get("currencies") or [],
                "mode": g.get("mode", "test"),
            }
            for g in enabled
        ],
        "paymentsEnabled": bool(enabled),
    }


def _price(plan: dict, interval: str) -> float:
    value = (plan.get("prices") or {}).get(interval)
    if value is None:
        raise ValidationFailed(
            f"{plan.get('name')} isn't available {INTERVAL_LABEL.get(interval, interval).lower()}."
        )
    return float(value)


def checkout(db: Database, principal, *, plan_id: str, interval: str, gateway: str, return_url: str) -> dict:
    if interval not in INTERVALS:
        raise ValidationFailed("Unknown billing interval.")
    plan = db.repo(plans.COLLECTION).get(plan_id)
    if not plan or not plan.get("active", True):
        raise NotFound("This plan is not available.")
    price = _price(plan, interval)
    if price <= 0:
        raise ValidationFailed("Free plans don't need checkout.")
    sub = _effective(db.repo(CURRENT[0]).get(CURRENT[1]) or {})
    action = (
        "renew"
        if sub.get("planId") == plan_id and sub.get("interval") == interval
        else ("change" if sub.get("planId") else "subscribe")
    )
    out = transactions.create_checkout(
        db,
        gateway=gateway,
        amount=int(round(price * 100)),
        currency=plan.get("currency", "INR"),
        purpose="subscription",
        description=f"{plan['name']} · {INTERVAL_LABEL[interval]}",
        user={"uid": principal.uid, "name": principal.name, "email": principal.email},
        metadata={"planId": plan_id, "interval": interval, "action": action},
        return_url=f"{return_url}?checkout=return",
        cancel_url=f"{return_url}?checkout=cancelled",
        callback_url=f"{return_url}?checkout=return",
    )
    audit.record(
        db,
        principal,
        "subscription.checkout",
        resource_type="subscription",
        resource_id=out["transactionId"],
        summary=f"Checkout for {plan['name']} ({interval}) via {gateway}",
    )
    return out


def activate_from_transaction(db: Database, tx: dict) -> dict:
    """Called only for a verified, captured payment (see transactions.apply_event)."""
    meta = tx.get("metadata") or {}
    plan = db.repo(plans.COLLECTION).get(meta.get("planId", ""))
    if not plan or meta.get("interval") not in INTERVALS:
        return {}
    if db.repo(HISTORY).get(f"tx-{tx['id']}"):
        return {}  # already applied (idempotent)
    current_doc = db.repo(CURRENT[0]).get(CURRENT[1]) or {}
    ts = now()
    start = ts
    if (
        current_doc.get("planId") == plan["id"]
        and current_doc.get("interval") == meta["interval"]
        and current_doc.get("renewsAt")
        and current_doc["renewsAt"] > ts
    ):
        start = current_doc["renewsAt"]  # renewal extends the current period
    renews = start + timedelta(days=INTERVALS[meta["interval"]])
    sub = {
        "planId": plan["id"],
        "planName": plan["name"],
        "interval": meta["interval"],
        "status": "active",
        "startAt": current_doc.get("startAt") if start != ts else ts,
        "currentPeriodStart": start,
        "renewsAt": renews,
        "cancelAtPeriodEnd": False,
        "price": int(tx.get("capturedAmount") or tx["amount"]),
        "currency": tx["currency"],
        "lastTransactionId": tx["id"],
        "gateway": tx["gateway"],
    }
    db.repo(CURRENT[0]).upsert(CURRENT[1], sub)
    invoice = _invoice(db, tx, plan, meta["interval"], start, renews)
    db.repo(HISTORY).create(
        {
            "action": meta.get("action", "subscribe"),
            "planId": plan["id"],
            "planName": plan["name"],
            "interval": meta["interval"],
            "amount": sub["price"],
            "currency": tx["currency"],
            "transactionId": tx["id"],
            "invoiceId": invoice["id"],
            "periodStart": start,
            "periodEnd": renews,
            "by": (tx.get("user") or {}).get("email", ""),
        },
        f"tx-{tx['id']}",
    )
    notifications.notify(
        db,
        title="Subscription active",
        type="subscription",
        permission="subscription.view",
        body=f"{plan['name']} until {renews:%d %b %Y}",
        route="/settings/subscription",
    )
    return sub


def _invoice(db: Database, tx: dict, plan: dict, interval: str, start, end) -> dict:
    year = datetime.now(UTC).year
    counter = f"invoiceCounter-{year}"

    def nxt(t):
        repo = t.repo(CURRENT[0])
        doc = repo.get(counter) or {"seq": 0}
        seq = int(doc.get("seq", 0)) + 1
        repo.upsert(counter, {"seq": seq})
        return seq

    seq = db.transaction(nxt)
    number = f"INV-{year}-{seq:05d}"
    from app.services import website

    b = website.get(db)["branding"]
    return db.repo(INVOICES).create(
        {
            "number": number,
            "transactionId": tx["id"],
            "planId": plan["id"],
            "description": f"{plan['name']} subscription · {INTERVAL_LABEL[interval]}",
            "amount": int(tx.get("capturedAmount") or tx["amount"]),
            "currency": tx["currency"],
            "status": "paid",
            "periodStart": start,
            "periodEnd": end,
            "billedTo": tx.get("user") or {},
            "issuer": {
                "name": b.get("name", ""),
                "email": b.get("supportEmail", ""),
                "phone": b.get("supportPhone", ""),
            },
            "gateway": tx["gateway"],
            "paymentId": tx.get("providerPaymentId", ""),
        },
        number,
    )


def set_cancel(db: Database, principal, cancel: bool) -> dict:
    sub = _effective(db.repo(CURRENT[0]).get(CURRENT[1]) or {})
    if sub.get("status") not in ("active", "trialing"):
        raise Conflict("There's no active subscription to change.", code="no_active_subscription")
    db.repo(CURRENT[0]).update(CURRENT[1], {"cancelAtPeriodEnd": cancel})
    db.repo(HISTORY).create(
        {
            "action": "cancel" if cancel else "resume",
            "planId": sub["planId"],
            "planName": sub.get("planName", ""),
            "interval": sub.get("interval"),
            "by": principal.email,
            "periodEnd": sub.get("renewsAt"),
        }
    )
    audit.record(
        db,
        principal,
        "subscription.cancel" if cancel else "subscription.resume",
        resource_type="subscription",
        resource_id=sub["planId"],
        summary="Cancelled at period end" if cancel else "Cancellation withdrawn",
    )
    return current(db)


def history(db: Database, limit: int = 50) -> list[dict]:
    return db.repo(HISTORY).scan(order_by="createdAt", descending=True, limit=limit)


def invoices(db: Database, limit: int = 50) -> list[dict]:
    return db.repo(INVOICES).scan(order_by="createdAt", descending=True, limit=limit)


def payment_history(db: Database, limit: int = 20) -> list[dict]:
    rows = db.repo(transactions.COLLECTION).scan(
        [Filter("purpose", "==", "subscription")], order_by="createdAt", descending=True, limit=limit
    )
    return [transactions._row(t) for t in rows]


def invoice_html(db: Database, invoice_id: str) -> str:
    inv = db.repo(INVOICES).get(invoice_id)
    if not inv:
        raise NotFound("Invoice not found.")
    e = html.escape
    issuer, billed = inv.get("issuer") or {}, inv.get("billedTo") or {}
    amount = f"{inv['currency']} {int(inv['amount']) / 100:,.2f}"
    fmt = lambda d: d.strftime("%d %b %Y") if hasattr(d, "strftime") else e(str(d or ""))[:10]  # noqa: E731
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{e(inv["number"])}</title>
<style>body{{font:14px/1.5 system-ui,sans-serif;color:#1d2939;max-width:760px;margin:40px auto;padding:0 24px}}
h1{{font-size:22px;margin:0}}table{{width:100%;border-collapse:collapse;margin-top:24px}}td,th{{padding:10px;border-bottom:1px solid #e5e7eb;text-align:left}}
.r{{text-align:right}}.muted{{color:#667085}}.head{{display:flex;justify-content:space-between;gap:24px}}.paid{{color:#16a34a;font-weight:700}}
@media print{{button{{display:none}}}}</style></head><body>
<div class="head"><div><h1>{e(issuer.get("name") or "Invoice")}</h1><div class="muted">{e(issuer.get("email", ""))} {e(issuer.get("phone", ""))}</div></div>
<div class="r"><strong>Invoice {e(inv["number"])}</strong><div class="muted">Issued {fmt(inv.get("createdAt"))}</div><div class="paid">PAID</div></div></div>
<p><strong>Billed to</strong><br>{e(billed.get("name", ""))}<br>{e(billed.get("email", ""))}</p>
<table><thead><tr><th>Description</th><th>Period</th><th class="r">Amount</th></tr></thead>
<tbody><tr><td>{e(inv["description"])}</td><td>{fmt(inv.get("periodStart"))} – {fmt(inv.get("periodEnd"))}</td><td class="r">{e(amount)}</td></tr></tbody>
<tfoot><tr><th colspan="2" class="r">Total</th><th class="r">{e(amount)}</th></tr></tfoot></table>
<p class="muted">Paid via {e(gateways.FIELDS.get(inv.get("gateway", ""), {}).get("label", inv.get("gateway", "")))} · payment {e(inv.get("paymentId", ""))} · transaction {e(inv["transactionId"])}</p></body></html>"""
