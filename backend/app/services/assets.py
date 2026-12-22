"""Asset management on top of app/services/storage.py.

Permissions depend on the kind of file. Feed images, branding, avatars and AI images are
uploaded with a public download-token URL (they are meant to be displayed, e.g. in
published feeds); attachments are private and only served through GET /assets/{id}/content.
"""

from __future__ import annotations

from datetime import UTC, timedelta

from app.core.exceptions import Forbidden, NotFound, ValidationFailed
from app.core.security import Principal
from app.repositories.base import Database, Filter, now
from app.services import storage

UPLOAD_PERMS: dict[str, tuple[str, ...]] = {
    "feed": ("feeds.create", "feeds.edit"),
    "attachment": ("feeds.create", "feeds.edit"),
    "avatar": ("profile.edit",),
    "branding": ("website_settings.edit",),
    "ai": ("ai.create",),
}
VIEW_PERMS: dict[str, tuple[str, ...]] = {
    "feed": ("feeds.view",),
    "attachment": ("feeds.view",),
    "avatar": ("users.view", "profile.view"),
    "branding": ("website_settings.view",),
    "ai": ("ai.view",),
}
PUBLIC_KINDS = {"feed", "branding", "avatar", "ai"}
ORPHAN_AGE = timedelta(hours=24)


def _any(p: Principal, perms: tuple[str, ...]) -> bool:
    return any(p.can(x) for x in perms)


def check_upload(p: Principal, kind: str) -> None:
    if kind not in UPLOAD_PERMS:
        raise ValidationFailed("Unknown upload kind.")
    if not _any(p, UPLOAD_PERMS[kind]):
        raise Forbidden("You don't have permission to upload this kind of file.")


def _can_view(p: Principal, asset: dict) -> bool:
    return asset.get("uploadedBy") == p.uid or _any(p, VIEW_PERMS.get(asset.get("kind", ""), ()))


def _can_delete(p: Principal, asset: dict) -> bool:
    return asset.get("uploadedBy") == p.uid or _any(p, UPLOAD_PERMS.get(asset.get("kind", ""), ()))


def public_view(asset: dict) -> dict:
    keys = (
        "id",
        "kind",
        "mimeType",
        "size",
        "originalName",
        "public",
        "url",
        "related",
        "uploadedBy",
        "createdAt",
    )
    return {k: asset.get(k) for k in keys}


def get(db: Database, p: Principal, asset_id: str) -> dict:
    asset = db.repo(storage.COLLECTION).get(asset_id)
    if not asset or not _can_view(p, asset):
        raise NotFound("File not found.")
    return asset


def list_for(db: Database, p: Principal, related: str) -> list[dict]:
    if related:
        items = db.repo(storage.COLLECTION).scan([Filter("related", "==", related)], limit=200)
    else:
        items = db.repo(storage.COLLECTION).scan([Filter("uploadedBy", "==", p.uid)], limit=200)
    return [public_view(a) for a in items if _can_view(p, a)]


def delete(db: Database, p: Principal, asset_id: str) -> dict:
    asset = db.repo(storage.COLLECTION).get(asset_id)
    if not asset or not _can_view(p, asset):
        raise NotFound("File not found.")
    if not _can_delete(p, asset):
        raise Forbidden("You can't delete this file.")
    storage.delete_asset(db, asset_id)
    return asset


def attach(db: Database, asset_ids: list[str], related: str) -> None:
    """Marks assets as belonging to a record (so cleanup keeps them)."""
    repo = db.repo(storage.COLLECTION)
    for asset in repo.get_many(asset_ids):
        if asset.get("related") != related:
            repo.update(asset["id"], {"related": related})


def delete_related(db: Database, related: str) -> int:
    n = 0
    for asset in db.repo(storage.COLLECTION).scan([Filter("related", "==", related)], limit=500):
        storage.delete_asset(db, asset["id"])
        n += 1
    return n


def cleanup_orphans(db: Database) -> int:
    cutoff = now() - ORPHAN_AGE
    n = 0
    for asset in db.repo(storage.COLLECTION).scan([Filter("related", "==", "")], limit=500):
        created = asset.get("createdAt")
        if created and created.tzinfo is None:  # SQLite returns naive UTC timestamps
            created = created.replace(tzinfo=UTC)
        if created and created < cutoff:
            storage.delete_asset(db, asset["id"])
            n += 1
    return n
