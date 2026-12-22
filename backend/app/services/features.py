"""Feature settings: which console modules are switched on.

A switched-off module disappears from the console's side menu and its pages redirect to the
dashboard. Dashboard, Profile, Security and Feature Settings itself can't be switched off, so an
administrator can never lock themselves out. Stored in `systemSettings/features`.
"""

from __future__ import annotations

from app.core.security import Principal
from app.repositories.base import Database, now
from app.services import audit

DOC = ("systemSettings", "features")

#: Switchable modules, in side-menu order.
FEATURES: list[dict] = [
    {"id": "users", "label": "Users", "icon": "group",
     "description": "User accounts, roles and permissions."},
    {"id": "feeds", "label": "Feeds", "icon": "dynamic_feed",
     "description": "Blogs, events, news and other published content."},
    {"id": "channel", "label": "Channel", "icon": "forum",
     "description": "Email, SMS, WhatsApp and voice messaging and campaigns."},
    {"id": "payment", "label": "Payment", "icon": "payments",
     "description": "Transactions, refunds and payment gateway settings."},
    {"id": "subscription", "label": "Subscription", "icon": "workspace_premium",
     "description": "Plans, billing, invoices and subscription history."},
    {"id": "website", "label": "Website Settings", "icon": "web",
     "description": "Branding, theme, analytics and footer."},
    {"id": "backup", "label": "Backup Settings", "icon": "backup",
     "description": "Data backups and restores."},
    {"id": "ai", "label": "AI Model", "icon": "neurology",
     "description": "AI providers, usage, budgets and threat detection."},
    {"id": "api", "label": "API & Integrations", "icon": "api",
     "description": "API reference and client credentials for mobile and partner apps."},
]
IDS = [f["id"] for f in FEATURES]


def enabled(db: Database) -> dict[str, bool]:
    """Every switchable module mapped to on/off (modules default to on)."""
    stored = (db.repo(DOC[0]).get(DOC[1]) or {}).get("enabled") or {}
    return {fid: bool(stored.get(fid, True)) for fid in IDS}


def listing(db: Database) -> dict:
    state = enabled(db)
    doc = db.repo(DOC[0]).get(DOC[1]) or {}
    return {"features": [{**f, "enabled": state[f["id"]]} for f in FEATURES], "updatedAt": doc.get("updatedAt")}


def save(db: Database, actor: Principal, changes: dict[str, bool]) -> dict:
    current = enabled(db)
    new = {**current, **{k: bool(v) for k, v in changes.items() if k in current}}
    db.repo(DOC[0]).upsert(DOC[1], {"enabled": new, "updatedAt": now(), "updatedBy": actor.uid})
    diff = {k: v for k, v in new.items() if current[k] != v}
    if diff:
        summary = ", ".join(f"{k} {'on' if v else 'off'}" for k, v in diff.items())
        audit.record(db, actor, "settings.features_updated", resource_type="settings", resource_id="features",
                     summary=f"Features switched: {summary}", metadata={"changes": diff})
    return listing(db)
