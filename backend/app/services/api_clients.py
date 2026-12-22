"""API clients: credentials for mobile and partner apps (OAuth 2.0 client-credentials style).

An administrator creates a client and picks the permissions it holds. The client secret is shown
once and only its SHA-256 hash is stored (secrets are 256-bit random, so a plain hash is safe).
Apps exchange `client_id` + `client_secret` at `POST /oauth/token` for a short-lived access token,
then call the admin API with `Authorization: Bearer <access_token>`; every endpoint's own
permission check applies, limited to the client's permissions.

Rotating a secret or deactivating/deleting a client invalidates its tokens immediately
(tokens carry the client's `tokenVersion`).
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import timedelta

from app.core.exceptions import NotFound, Unauthorized, ValidationFailed
from app.repositories.base import Database, Filter, now
from app.services import audit
from app.services.permissions import ALL_PERMISSIONS, MODULES
from app.services.rate_limit import db_limit

COLLECTION = "apiClients"
TOKENS = "apiTokens"
CLIENT_PREFIX = "asc_"
SECRET_PREFIX = "ass_"
TOKEN_PREFIX = "asat_"
TOKEN_TTL = timedelta(hours=1)
#: Clients rank just above end users: with users.* they can manage plain users, never staff.
CLIENT_RANK = 1
CLIENT_ROLE = "api_client"

#: Account, access-control and credential permissions are never delegated to an app.
NOT_ASSIGNABLE = ("profile.", "security.", "roles.", "api.", "features.")


def assignable_permissions() -> list[str]:
    return [p for p in ALL_PERMISSIONS if not p.startswith(NOT_ASSIGNABLE)]


def scopes() -> list[dict]:
    """Assignable permissions grouped by module, for the client form."""
    allowed = set(assignable_permissions())
    out = []
    for module, spec in MODULES.items():
        perms = [f"{module}.{a}" for a in spec["actions"] if f"{module}.{a}" in allowed]
        if perms:
            out.append({"module": module, "label": spec["label"], "permissions": perms})
    return out


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _validate(perms: list[str]) -> list[str]:
    allowed = assignable_permissions()
    bad = sorted(set(perms) - set(allowed))
    if bad:
        raise ValidationFailed("These permissions can't be given to an API client.", details={"invalid": bad})
    return sorted(set(perms), key=allowed.index)


def view(doc: dict) -> dict:
    return {k: doc.get(k) for k in ("id", "name", "description", "permissions", "active", "secretHint", "createdAt",
                                    "createdBy", "updatedAt", "lastUsedAt", "secretRotatedAt")} | {
        "clientId": doc["id"], "permissions": doc.get("permissions") or [], "active": bool(doc.get("active", True))}


def get(db: Database, client_id: str) -> dict:
    doc = db.repo(COLLECTION).get(client_id)
    if not doc:
        raise NotFound("API client not found.")
    return doc


def list_clients(db: Database) -> list[dict]:
    docs = db.repo(COLLECTION).scan(limit=500)
    return sorted((view(d) for d in docs), key=lambda d: str(d.get("createdAt") or ""), reverse=True)


def _new_secret() -> tuple[str, dict]:
    secret = SECRET_PREFIX + secrets.token_urlsafe(32)
    return secret, {"secretHash": _hash(secret), "secretHint": secret[:8] + "…" + secret[-4:]}


def create(db: Database, actor, *, name: str, description: str, permissions: list[str]) -> dict:
    client_id = CLIENT_PREFIX + secrets.token_hex(12)
    secret, secret_fields = _new_secret()
    doc = db.repo(COLLECTION).create({
        "name": name.strip(), "description": description.strip(), "permissions": _validate(permissions),
        "active": True, "tokenVersion": 1, "createdBy": actor.email or actor.uid, "lastUsedAt": None,
        **secret_fields,
    }, client_id)
    audit.record(db, actor, "api.client_created", resource_type="apiClients", resource_id=client_id, severity="warning",
                 summary=f"Created API client {name}", metadata={"permissions": doc["permissions"]})
    return {"client": view(doc), "clientSecret": secret}


def update(db: Database, actor, client_id: str, data: dict) -> dict:
    current = get(db, client_id)
    patch: dict = {}
    for key in ("name", "description"):
        if data.get(key) is not None:
            patch[key] = data[key].strip()
    if data.get("permissions") is not None:
        patch["permissions"] = _validate(data["permissions"])
    if data.get("active") is not None and bool(data["active"]) != bool(current.get("active", True)):
        patch["active"] = bool(data["active"])
        patch["tokenVersion"] = int(current.get("tokenVersion", 1)) + 1  # deactivating ends live tokens
    if "permissions" in patch and set(patch["permissions"]) - set(current.get("permissions") or []):
        patch["tokenVersion"] = int(current.get("tokenVersion", 1)) + 1
    saved = db.repo(COLLECTION).update(client_id, patch) if patch else current
    if patch:
        audit.record(db, actor, "api.client_updated", resource_type="apiClients", resource_id=client_id,
                     severity="warning", summary=f"Updated API client {saved.get('name')}",
                     metadata={"fields": sorted(k for k in patch if k != "tokenVersion")})
    return view(saved)


def rotate(db: Database, actor, client_id: str) -> dict:
    current = get(db, client_id)
    secret, secret_fields = _new_secret()
    saved = db.repo(COLLECTION).update(client_id, {**secret_fields, "secretRotatedAt": now(),
                                                   "tokenVersion": int(current.get("tokenVersion", 1)) + 1})
    audit.record(db, actor, "api.client_secret_rotated", resource_type="apiClients", resource_id=client_id,
                 severity="warning", summary=f"Rotated the secret of API client {current.get('name')}")
    return {"client": view(saved), "clientSecret": secret}


def delete(db: Database, actor, client_id: str) -> None:
    current = get(db, client_id)
    db.repo(COLLECTION).delete(client_id)
    audit.record(db, actor, "api.client_deleted", resource_type="apiClients", resource_id=client_id, severity="warning",
                 summary=f"Deleted API client {current.get('name')}")


# -- token exchange and resolution -------------------------------------------------------------
def issue_token(db: Database, client_id: str, client_secret: str) -> dict:
    client_id = (client_id or "").strip()
    db_limit(db, f"oauth:{client_id[:80]}", limit=30, window=timedelta(minutes=10),
             message="Too many token requests for this client. Try again later.")
    doc = db.repo(COLLECTION).get(client_id) if client_id.startswith(CLIENT_PREFIX) else None
    if not doc or not hmac.compare_digest(_hash(client_secret or ""), doc.get("secretHash", "")):
        raise Unauthorized("Invalid client ID or secret.", code="invalid_client")
    if not doc.get("active", True):
        raise Unauthorized("This API client is deactivated.", code="invalid_client")
    token = TOKEN_PREFIX + secrets.token_urlsafe(32)
    ts = now()
    db.repo(TOKENS).create({"clientId": client_id, "tokenVersion": int(doc.get("tokenVersion", 1)),
                            "createdAt": ts, "expiresAt": ts + TOKEN_TTL}, _hash(token))
    db.repo(COLLECTION).update(client_id, {"lastUsedAt": ts})
    return {"access_token": token, "token_type": "Bearer", "expires_in": int(TOKEN_TTL.total_seconds()),
            "scope": " ".join(doc.get("permissions") or [])}


def resolve(db: Database, token: str) -> dict:
    """The active client behind an access token (raises Unauthorized otherwise)."""
    record = db.repo(TOKENS).get(_hash(token))
    if not record or (record.get("expiresAt") and record["expiresAt"] < now()):
        raise Unauthorized("The access token is invalid or has expired. Request a new one.", code="invalid_token")
    client = db.repo(COLLECTION).get(record.get("clientId", ""))
    if not client or not client.get("active", True) or int(client.get("tokenVersion", 1)) != int(record.get("tokenVersion", 0)):
        raise Unauthorized("The access token has been revoked. Request a new one.", code="invalid_token")
    return client


def active_count(db: Database) -> int:
    return db.repo(COLLECTION).count([Filter("active", "==", True)])
