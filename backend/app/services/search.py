"""Global search across the console's records, filtered by what the caller may view."""

from __future__ import annotations

from app.core.security import Principal
from app.repositories.base import Database, Filter
from app.services.users import search_term

PER_GROUP = 5

SETTINGS_PAGES = [
    ("Dashboard", "Overview and charts", "/dashboard", "dashboard.view"),
    ("Users", "Manage users", "/users", "users.view"),
    ("Roles", "Roles and user counts", "/users/roles", "roles.view"),
    ("Permissions", "Permission matrix", "/users/permissions", "roles.view"),
    ("Feeds", "Blogs, events and news", "/feeds", "feeds.view"),
    ("Channel", "Email, SMS, WhatsApp and voice", "/channels", "channel.view"),
    ("Payment", "Payments overview", "/payments", "payment.view"),
    ("Payment settings", "Gateways and webhooks", "/payments/settings", "payment.manage_settings"),
    ("Transactions", "Payment transactions", "/payments/transactions", "payment.view"),
    ("Profile", "Your profile", "/settings/profile", "profile.view"),
    ("Security", "Password, 2FA and sessions", "/settings/security", "security.view"),
    ("Subscription", "Plan and billing", "/settings/subscription", "subscription.view"),
    ("Website Settings", "Branding, theme, analytics and footer", "/settings/website", "website_settings.view"),
    ("Theme", "Colours, light and dark mode", "/settings/website", "website_settings.view"),
    ("Backup Settings", "Backups and restore", "/settings/backup", "backup_settings.view"),
    ("AI Model", "Model config, observability and budgets", "/settings/ai", "ai.view"),
]


def _scan(db: Database, collection: str, term: str) -> list[dict]:
    try:
        return db.repo(collection).scan([Filter("searchTokens", "array_contains", term)], limit=PER_GROUP)
    except Exception:  # noqa: BLE001 - one unavailable collection must not break search
        return []


def search(db: Database, principal: Principal, q: str) -> dict:
    q = (q or "").strip()
    term = search_term(q)
    groups: list[dict] = []
    if len(q) < 2:
        return {"groups": groups}
    if term and principal.can("users.view"):
        items = [{"id": u["id"], "title": u.get("displayName") or u.get("email") or u["id"],
                  "subtitle": " · ".join(x for x in (u.get("email"), u.get("role") or "user") if x), "route": f"/users/{u['id']}"}
                 for u in _scan(db, "users", term) if u.get("status") != "deleted"]
        groups.append({"type": "users", "label": "Users", "items": items})
    if term and principal.can("feeds.view"):
        feeds = _scan(db, "feeds", term)
        groups.append({"type": "feeds", "label": "Feeds", "items": [
            {"id": f["id"], "title": f.get("title", "Untitled"), "subtitle": f"{f.get('type', 'article')} · {f.get('status', 'draft')}",
             "route": f"/feeds/{f['id']}"} for f in feeds if f.get("type") != "event"]})
        groups.append({"type": "events", "label": "Events", "items": [
            {"id": f["id"], "title": f.get("title", "Untitled"), "subtitle": f"event · {f.get('status', 'draft')}",
             "route": f"/feeds/{f['id']}"} for f in feeds if f.get("type") == "event"]})
    if term and principal.can("payment.view"):
        groups.append({"type": "transactions", "label": "Transactions", "items": [
            {"id": t["id"], "title": t.get("orderId") or t["id"],
             "subtitle": f"{t.get('gateway', '')} · {t.get('currency', '')} {t.get('amount', '')} · {t.get('status', '')}".strip(" ·"),
             "route": f"/payments/transactions/{t['id']}"} for t in _scan(db, "paymentTransactions", term)]})
    if principal.can("subscription.view"):
        ql = q.lower()
        try:
            plans = db.repo("subscriptionPlans").scan(limit=100)
        except Exception:  # noqa: BLE001
            plans = []
        groups.append({"type": "plans", "label": "Subscription plans", "items": [
            {"id": p["id"], "title": p.get("name", p["id"]), "subtitle": p.get("description", ""), "route": "/settings/subscription"}
            for p in plans if ql in (p.get("name", "") + " " + p.get("description", "")).lower()][:PER_GROUP]})
    ql = q.lower()
    pages = [{"id": route.strip("/").replace("/", "-") + "-" + str(i), "title": title, "subtitle": sub, "route": route}
             for i, (title, sub, route, perm) in enumerate(SETTINGS_PAGES)
             if principal.can(perm) and (ql in title.lower() or ql in sub.lower())]
    groups.append({"type": "pages", "label": "Pages & settings", "items": pages[:PER_GROUP]})
    return {"groups": [g for g in groups if g["items"]]}
