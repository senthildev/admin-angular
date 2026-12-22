"""AI summaries of website, payment, feeds and user-behaviour data.

The model only ever sees compact, PII-free aggregates (counts, rates, trends, content titles),
never user names, emails, phones, IPs or raw records. Results are stored in `aiInsights`.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import UTC, date, datetime, timedelta

from app.core.exceptions import ValidationFailed
from app.repositories.base import Database, Filter
from app.services import analytics
from app.services.ai import gateway
from app.services.ai.util import aware

COLLECTION = "aiInsights"
KINDS = {
    "website": ("website_summary", "website traffic and engagement"),
    "payments": ("payment_summary", "payments and revenue"),
    "feeds": ("feeds_summary", "content (feeds) publishing and performance"),
    "users": ("user_behaviour_summary", "user sign-ups, activity and sign-in behaviour"),
}
#: Each kind also needs read access to the underlying module.
KIND_PERMISSION = {"website": "dashboard.view", "payments": "payment.view", "feeds": "feeds.view", "users": "users.view"}
SCAN = 5000
WINDOW = 30


def _since(days: int) -> datetime:
    return datetime.now(UTC) - timedelta(days=days)


def _split(items: list[dict], field: str, mid: datetime) -> tuple[list[dict], list[dict]]:
    cur = [i for i in items if aware(i.get(field)) and aware(i.get(field)) >= mid]
    prev = [i for i in items if aware(i.get(field)) and aware(i.get(field)) < mid]
    return cur, prev


def _change(cur: float, prev: float) -> float | None:
    return round((cur - prev) / prev * 100, 1) if prev else None


def aggregate(db: Database, kind: str) -> dict:
    lo, mid = _since(WINDOW * 2), _since(WINDOW)
    if kind == "website":
        overview = analytics.overview(db, date.today() - timedelta(days=WINDOW), date.today())
        published = db.repo("feeds").count([Filter("status", "==", "published"), Filter("publishedAt", ">=", mid)])
        sessions = db.repo("sessions").count([Filter("createdAt", ">=", mid)])
        return {"periodDays": WINDOW, "analyticsConfigured": overview is not None,
                "analytics": {k: v for k, v in (overview or {}).items() if k != "series"},
                "consoleSignIns": sessions, "feedsPublished": published}
    if kind == "payments":
        txs = db.repo("paymentTransactions").scan([Filter("createdAt", ">=", lo)], limit=SCAN)
        cur, prev = _split(txs, "createdAt", mid)

        def block(rows: list[dict]) -> dict:
            status = Counter(r.get("status", "") for r in rows)
            revenue: Counter = Counter()
            refunded: Counter = Counter()
            for r in rows:
                if r.get("status") in ("captured", "partially_refunded", "refunded"):
                    revenue[r.get("currency", "")] += int(r.get("capturedAmount") or r.get("amount") or 0)
                refunded[r.get("currency", "")] += int(r.get("refundedAmount") or 0)
            done = status["captured"] + status["failed"]
            return {"transactions": len(rows), "byStatus": dict(status),
                    "byGateway": dict(Counter(r.get("gateway", "") for r in rows)),
                    "capturedMinorUnitsByCurrency": dict(revenue), "refundedMinorUnitsByCurrency": dict(refunded),
                    "failureRatePct": round(status["failed"] / done * 100, 1) if done else None}

        c, p = block(cur), block(prev)
        return {"periodDays": WINDOW, "current": c, "previous": p,
                "transactionsChangePct": _change(c["transactions"], p["transactions"]),
                "note": "Amounts are in the currency's minor unit (e.g. paise)."}
    if kind == "feeds":
        feeds = db.repo("feeds").scan(limit=SCAN)
        cur, prev = _split([f for f in feeds if f.get("status") == "published"], "publishedAt", mid)
        top = sorted((f for f in feeds if f.get("views")), key=lambda f: -int(f.get("views") or 0))[:5]
        return {"periodDays": WINDOW, "total": len(feeds), "byStatus": dict(Counter(f.get("status", "") for f in feeds)),
                "byType": dict(Counter(f.get("type", "") for f in feeds)), "publishedThisPeriod": len(cur),
                "publishedPreviousPeriod": len(prev), "publishedChangePct": _change(len(cur), len(prev)),
                "scheduled": sum(1 for f in feeds if f.get("status") == "scheduled"),
                "viewsTracked": any(f.get("views") for f in feeds),
                "topByViews": [{"title": f.get("title", "")[:120], "type": f.get("type"), "views": f.get("views")} for f in top]}
    if kind == "users":
        users = db.repo("users").scan([Filter("createdAt", ">=", lo)], limit=SCAN)
        cur, prev = _split(users, "createdAt", mid)
        total = db.repo("users").count()
        active = db.repo("users").count([Filter("lastLoginAt", ">=", mid)])
        sessions = db.repo("sessions").scan([Filter("createdAt", ">=", mid)], limit=SCAN)
        failed = db.repo("auditLogs").count([Filter("action", "==", "auth.login_failed"), Filter("createdAt", ">=", mid)])
        return {"periodDays": WINDOW, "totalUsers": total, "newUsers": len(cur), "newUsersPrevious": len(prev),
                "newUsersChangePct": _change(len(cur), len(prev)), "activeConsoleUsers": active,
                "byStatus": dict(Counter(u.get("status", "active") for u in cur)),
                "byRole": dict(Counter(u.get("role", "user") for u in cur)),
                "signInsByDevice": dict(Counter(s.get("device", "") for s in sessions)),
                "signInsByBrowser": dict(Counter(s.get("browser", "") for s in sessions)),
                "failedSignIns": failed}
    raise ValidationFailed("Unknown insight type.")


SYSTEM = (
    "You are an analyst writing for the administrators of a web product. You get aggregate metrics as JSON. "
    "Only state what the numbers support; say when data is missing or not configured instead of guessing. "
    "Reply with JSON only, no code fences: {\"summary\": string (2-4 sentences), \"findings\": [string, up to 5], "
    "\"recommendations\": [string, up to 5]}."
)


def parse(text: str) -> dict:
    match = re.search(r"\{.*\}", text, re.S)
    if match:
        try:
            data = json.loads(match.group(0))
            return {"summary": str(data.get("summary", ""))[:2000],
                    "findings": [str(x)[:400] for x in data.get("findings", [])][:8],
                    "recommendations": [str(x)[:400] for x in data.get("recommendations", [])][:8]}
        except (ValueError, AttributeError):
            pass
    return {"summary": text.strip()[:2000], "findings": [], "recommendations": []}


def generate(db: Database, *, uid: str, kind: str) -> dict:
    if kind not in KINDS:
        raise ValidationFailed("Unknown insight type.")
    feature, topic = KINDS[kind]
    metrics = aggregate(db, kind)
    prompt = f"Summarise {topic} for the last {WINDOW} days compared with the {WINDOW} days before.\n\nMetrics:\n" \
             + json.dumps(metrics, default=str, sort_keys=True)
    result, call = gateway.run_text(db, uid=uid, feature=feature, system=SYSTEM, prompt=prompt, max_tokens=1200)
    out = {"kind": kind, **parse(result.text), "metrics": metrics, "provider": call["provider"], "model": call["model"],
           "createdBy": uid}
    return db.repo(COLLECTION).create(out)


def latest(db: Database) -> dict:
    out = {}
    for kind in KINDS:
        rows = db.repo(COLLECTION).scan([Filter("kind", "==", kind)], order_by="createdAt", descending=True, limit=1)
        out[kind] = rows[0] if rows else None
    return out
