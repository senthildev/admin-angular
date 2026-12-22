"""Configuration (and optional application-data) backups.

A backup is JSON → gzip → AES-256-GCM (key derived with HKDF from SECRETS_ENCRYPTION_KEY,
the backup ID as associated data), written to Cloud Storage `backups/<id>.bin` (private),
with metadata and a SHA-256 of the encrypted file in `backups/{id}`.

Never exported: the `secrets` collection, OTP codes, sessions, `userSecurity`, tokens, and any
provider secret, secret reference or hint inside configuration documents. Restores merge the
saved documents back (so current secret references stay in place) after taking an automatic
safety backup.
"""

from __future__ import annotations

import gzip
import hashlib
import hmac
import json
import os
import re
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.exceptions import Conflict, NotFound, ValidationFailed
from app.repositories.base import Database, Filter, ListQuery, now
from app.services import audit, notifications, secrets, storage, tasks

if TYPE_CHECKING:
    from app.core.security import Principal

COLLECTION = "backups"
SETTINGS_DOC = ("systemSettings", "backup")
MAGIC = b"ADMB1"
FORMAT_VERSION = 1

#: What each item backs up. Collections listed by name; "website" items are sub-trees of
#: systemSettings/website (restored through the validating website service).
ITEMS: dict[str, dict[str, Any]] = {
    "website_settings": {"label": "All website settings", "scope": "configuration", "website": None},
    "theme": {"label": "Theme", "scope": "configuration", "website": "theme"},
    "branding": {"label": "Branding and footer", "scope": "configuration", "website": "branding"},
    "plans": {"label": "Subscription plans", "scope": "configuration", "collection": "subscriptionPlans"},
    "roles": {"label": "Roles and permissions", "scope": "configuration", "collection": "roles"},
    "channel_metadata": {"label": "Channel configuration (no secrets)", "scope": "configuration", "collection": "channelConfigurations"},
    "payment_metadata": {"label": "Payment gateway configuration (no secrets)", "scope": "configuration", "collection": "paymentGateways"},
    "ai_config": {"label": "AI model configuration (no keys)", "scope": "configuration", "collection": "aiConfigs"},
    "feeds": {"label": "Feeds and events", "scope": "application", "collection": "feeds"},
}
NEVER = {"secrets", "otpCodes", "sessions", "userSecurity", "rateLimits", "usernames", "backups"}
_SECRETISH = re.compile(r"(secret|password|token|apikey|api_key|privatekey|private_key|credential|ref|hint)$", re.I)
MAX_DOCS_PER_COLLECTION = 5000


def _database() -> Database:
    from app.repositories.factory import get_database

    return get_database()


def _key() -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=b"admin-backups", info=b"v1").derive(secrets._key())


def _strip(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _strip(v) for k, v in value.items() if not _SECRETISH.search(k)}
    if isinstance(value, list):
        return [_strip(v) for v in value]
    if isinstance(value, datetime):
        return {"$date": value.isoformat()}
    return value


def _unstrip(value: Any) -> Any:
    if isinstance(value, dict):
        if set(value) == {"$date"}:
            return datetime.fromisoformat(value["$date"])
        return {k: _unstrip(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_unstrip(v) for v in value]
    return value


def settings(db: Database) -> dict:
    doc = db.repo(SETTINGS_DOC[0]).get(SETTINGS_DOC[1]) or {}
    return {"retentionCount": int(doc.get("retentionCount", 10))}


def save_settings(db: Database, principal: Principal, retention: int) -> dict:
    if not 1 <= retention <= 100:
        raise ValidationFailed("Keep between 1 and 100 backups.")
    db.repo(SETTINGS_DOC[0]).upsert(SETTINGS_DOC[1], {"retentionCount": retention})
    audit.record(db, principal, "backup.settings_updated", resource_type="backups", summary=f"Retention set to {retention}")
    return settings(db)


def validate_include(scope: str, include: list[str]) -> list[str]:
    if scope not in ("configuration", "application"):
        raise ValidationFailed("Scope must be configuration or application.")
    unknown = sorted(set(include) - set(ITEMS))
    if unknown:
        raise ValidationFailed("Unknown backup items.", details={"unknown": unknown})
    allowed = [k for k in include if scope == "application" or ITEMS[k]["scope"] == "configuration"]
    if not allowed:
        raise ValidationFailed("Choose at least one item to back up.")
    return sorted(set(allowed), key=list(ITEMS).index)


def request_backup(db: Database, principal: Principal | None, *, scope: str, include: list[str], kind: str = "manual") -> dict:
    include = validate_include(scope, include)
    doc = db.repo(COLLECTION).create({
        "type": kind, "scope": scope, "include": include, "status": "pending", "size": 0, "sha256": "",
        "createdBy": principal.email if principal else "system", "createdByUid": principal.uid if principal else "",
        "completedAt": None, "error": "",
    })
    audit.record(db, principal, "backup.requested", resource_type="backups", resource_id=doc["id"],
                 summary=f"{scope.capitalize()} backup requested", metadata={"include": include})
    tasks.enqueue("backups.create", {"backupId": doc["id"]})
    return db.repo(COLLECTION).get(doc["id"]) or doc


def _snapshot(db: Database, include: list[str]) -> dict:
    from app.services import website as website_service

    data: dict[str, Any] = {"format": FORMAT_VERSION, "createdAt": now().isoformat(), "items": {}}
    for item in include:
        spec = ITEMS[item]
        if "website" in spec:
            site = website_service.get(db)
            site.pop("updatedAt", None)
            sub = spec["website"]
            data["items"][item] = _strip(site if sub is None else ({sub: site.get(sub), "footer": site.get("footer")} if sub == "branding" else {sub: site.get(sub)}))
            continue
        coll = spec["collection"]
        if coll in NEVER:
            continue
        docs = db.repo(coll).scan(limit=MAX_DOCS_PER_COLLECTION)
        data["items"][item] = {d["id"]: _strip({k: v for k, v in d.items() if k not in ("id", "createdAt", "updatedAt")}) for d in docs}
    return data


def _encrypt(backup_id: str, payload: dict) -> bytes:
    raw = gzip.compress(json.dumps(payload, separators=(",", ":"), default=str).encode())
    nonce = os.urandom(12)
    return MAGIC + nonce + AESGCM(_key()).encrypt(nonce, raw, backup_id.encode())


def _decrypt(backup_id: str, blob: bytes) -> dict:
    if not blob.startswith(MAGIC):
        raise ValidationFailed("This isn't a backup file from this console.", code="backup_invalid")
    body = blob[len(MAGIC):]
    try:
        raw = AESGCM(_key()).decrypt(body[:12], body[12:], backup_id.encode())
    except Exception as exc:  # InvalidTag: wrong key, wrong backup, or tampered file
        raise ValidationFailed("The backup can't be decrypted with this server's key.", code="backup_integrity") from exc
    return json.loads(gzip.decompress(raw))


@tasks.task("backups.create")
def run_backup_task(payload: dict) -> dict:
    return run_backup(_database(), payload["backupId"])


def run_backup(db: Database, backup_id: str) -> dict:
    repo = db.repo(COLLECTION)
    meta = repo.get(backup_id)
    if not meta:
        raise NotFound("Backup not found.")
    if meta.get("status") == "completed":
        return meta  # idempotent: retries don't create a second file
    repo.update(backup_id, {"status": "processing"})
    try:
        blob = _encrypt(backup_id, _snapshot(db, meta["include"]))
        path = f"backups/{backup_id}.bin"
        storage.uploader.put(path, blob, "application/octet-stream", "")
        out = repo.update(backup_id, {"status": "completed", "path": path, "size": len(blob),
                                      "sha256": hashlib.sha256(blob).hexdigest(), "completedAt": now()})
        _prune(db)
        if meta.get("createdByUid"):
            notifications.notify(db, title="Backup completed", body=f"{meta['scope'].capitalize()} backup is ready.",
                                 type="backup", route="/settings/backup", uid=meta["createdByUid"])
        return out
    except Exception as exc:
        repo.update(backup_id, {"status": "failed", "error": type(exc).__name__, "completedAt": now()})
        notifications.notify(db, title="Backup failed", body="A backup could not be completed.", type="backup",
                             route="/settings/backup", permission="backup_settings.view")
        raise


def _successful(db: Database) -> list[dict]:
    return db.repo(COLLECTION).scan([Filter("status", "==", "completed")], order_by="createdAt", descending=True, limit=500)


def _prune(db: Database) -> None:
    keep = settings(db)["retentionCount"]
    for old in _successful(db)[keep:]:
        _delete_files(old)
        db.repo(COLLECTION).delete(old["id"])


def _delete_files(meta: dict) -> None:
    if meta.get("path"):
        try:
            storage.uploader.delete(meta["path"])
        except Exception:  # noqa: BLE001 - metadata removal still proceeds
            pass


def list_page(db: Database, page: int, size: int):
    return db.repo(COLLECTION).list(ListQuery(order_by="createdAt", descending=True, page=page, page_size=size))


def get(db: Database, backup_id: str) -> dict:
    meta = db.repo(COLLECTION).get(backup_id)
    if not meta:
        raise NotFound("Backup not found.")
    return meta


def read_file(db: Database, backup_id: str) -> tuple[dict, bytes]:
    meta = get(db, backup_id)
    if meta.get("status") != "completed" or not meta.get("path"):
        raise Conflict("This backup isn't complete.", code="backup_not_ready")
    blob = storage.uploader.read(meta["path"])
    if not hmac.compare_digest(hashlib.sha256(blob).hexdigest(), meta.get("sha256", "")):
        raise ValidationFailed("The backup file failed its integrity check.", code="backup_integrity")
    return meta, blob


def restore(db: Database, principal: Principal, backup_id: str) -> dict:
    from app.services import roles as roles_service
    from app.services import website as website_service

    meta, blob = read_file(db, backup_id)
    data = _decrypt(backup_id, blob)
    if data.get("format") != FORMAT_VERSION:
        raise ValidationFailed("This backup was made by an incompatible version.", code="backup_version")
    safety = request_backup(db, principal, scope=meta["scope"], include=meta["include"], kind="pre_restore")
    restored: dict[str, int] = {}
    for item, content in (data.get("items") or {}).items():
        spec = ITEMS.get(item)
        if not spec or item not in meta["include"]:
            continue
        content = _unstrip(content)
        if "website" in spec:
            current = website_service.get(db)
            current.pop("updatedAt", None)
            merged = {**current, **{k: v for k, v in content.items() if v is not None}}
            website_service.save(db, merged)
            restored[item] = 1
            continue
        coll = spec["collection"]
        if coll in NEVER:
            continue
        repo = db.repo(coll)
        for doc_id, doc in content.items():
            repo.upsert(doc_id, doc)
        restored[item] = len(content)
        if coll == "roles":
            roles_service.invalidate()
    audit.record(db, principal, "backup.restored", resource_type="backups", resource_id=backup_id, severity="warning",
                 summary=f"Restored backup from {meta.get('createdAt')}", metadata={"restored": restored, "safetyBackup": safety["id"]})
    notifications.notify(db, title="Backup restored", body=f"{principal.email} restored a {meta['scope']} backup.",
                         type="backup", route="/settings/backup", permission="backup_settings.view")
    return {"ok": True, "restored": restored, "safetyBackupId": safety["id"]}


def delete(db: Database, principal: Principal, backup_id: str) -> None:
    meta = get(db, backup_id)
    ok = _successful(db)
    if meta.get("status") == "completed" and ok and ok[0]["id"] == backup_id:
        raise Conflict("The latest successful backup is always kept.", code="backup_retained")
    _delete_files(meta)
    db.repo(COLLECTION).delete(backup_id)
    audit.record(db, principal, "backup.deleted", resource_type="backups", resource_id=backup_id, summary="Backup deleted")


def catalog() -> list[dict]:
    return [{"id": k, "label": v["label"], "scope": v["scope"]} for k, v in ITEMS.items()]


def filename(meta: dict) -> str:
    created = meta.get("createdAt")
    stamp = created.astimezone(UTC).strftime("%Y%m%d-%H%M") if isinstance(created, datetime) else "backup"
    return f"backup-{meta['scope']}-{stamp}-{meta['id'][:8]}.bin"
