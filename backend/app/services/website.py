"""Website settings: full record in `systemSettings/website` (server-only), public projection
in `publicConfig/site` (world-readable per firestore.rules: branding, theme and footer only)."""

from __future__ import annotations

from datetime import UTC, datetime

from app.repositories.base import Database
from app.schemas.settings import WebsiteSettings
from app.services.themes import preset_theme

PRIVATE = ("systemSettings", "website")
PUBLIC = ("publicConfig", "site")


LOGO = "/admin/brand/logo.svg"


def defaults(name: str = "Admin Panel") -> dict:
    return {
        "branding": {"name": name, "tagline": "", "logoUrl": LOGO, "compactLogoUrl": LOGO, "faviconUrl": LOGO,
                     "supportEmail": "", "supportPhone": "", "publicUrl": "",
                     "defaultLanguage": "en", "timezone": "Asia/Kolkata"},
        "theme": preset_theme("default"),
        "footer": {"copyrightText": "All rights reserved.", "copyrightYear": datetime.now(UTC).year, "links": []},
        "analytics": {"measurementId": "", "ga4PropertyId": "", "consentRequired": True},
        "general": {"maintenanceMode": False, "allowNotifications": True, "dateFormat": "dd MMM yyyy", "currency": "INR"},
    }


def get(db: Database) -> dict:
    doc = db.repo(PRIVATE[0]).get(PRIVATE[1])
    if not doc:
        return defaults()
    merged = defaults()
    for key in merged:
        if isinstance(doc.get(key), dict):
            merged[key] = {**merged[key], **doc[key]}
    return {**merged, "updatedAt": doc.get("updatedAt")}


def public(db: Database) -> dict:
    doc = db.repo(PUBLIC[0]).get(PUBLIC[1])
    if doc:
        return {k: doc.get(k) for k in ("branding", "theme", "footer", "analytics", "updatedAt") if k in doc}
    d = defaults()
    return {"branding": d["branding"], "theme": d["theme"], "footer": d["footer"]}


def save(db: Database, data: WebsiteSettings | dict) -> dict:
    model = data if isinstance(data, WebsiteSettings) else WebsiteSettings.model_validate(data)
    payload = model.model_dump(mode="json")
    db.repo(PRIVATE[0]).upsert(PRIVATE[1], payload)
    db.repo(PUBLIC[0]).upsert(PUBLIC[1], {
        "branding": payload["branding"], "theme": payload["theme"], "footer": payload["footer"],
        # Only the public measurement ID (needed by the browser SDK); the GA4 property stays private.
        "analytics": {"measurementId": payload["analytics"]["measurementId"],
                      "consentRequired": payload["analytics"]["consentRequired"]},
    })
    return get(db)
