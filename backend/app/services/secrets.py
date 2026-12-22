"""Provider secrets (SMTP passwords, API keys, payment secrets, AI keys).

Stored encrypted (AES-256-GCM) in the server-only `secrets/{ref}` collection, or in Google
Secret Manager when SECRET_STORE=secret_manager. Configuration documents hold only a
reference plus a masked hint ("••••1234"). Secrets are never returned to the browser.
"""

from __future__ import annotations

import base64
import os
import secrets as pysecrets

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings
from app.core.exceptions import NotConfigured
from app.repositories.base import Database

COLLECTION = "secrets"


def mask(value: str) -> str:
    if not value:
        return ""
    return "••••" + value[-4:] if len(value) > 6 else "••••"


def _key() -> bytes:
    raw = get_settings().secrets_encryption_key
    if not raw:
        if get_settings().environment in ("development", "test"):
            return b"\x00" * 32  # deterministic dev key; production refuses to start without one
        raise NotConfigured("SECRETS_ENCRYPTION_KEY is not configured on the server.")
    key = base64.b64decode(raw)
    if len(key) != 32:
        raise NotConfigured("SECRETS_ENCRYPTION_KEY must be 32 bytes, base64-encoded.")
    return key


def put(db: Database, ref: str, value: str) -> dict:
    """Stores a secret under `ref` and returns {ref, hint} for the config document."""
    if get_settings().secret_store == "secret_manager":
        _sm_put(ref, value)
    else:
        nonce = os.urandom(12)
        ct = AESGCM(_key()).encrypt(nonce, value.encode(), ref.encode())
        db.repo(COLLECTION).upsert(ref, {"ciphertext": base64.b64encode(nonce + ct).decode(), "v": 1})
    return {"ref": ref, "hint": mask(value)}


def get(db: Database, ref: str) -> str:
    if not ref:
        raise NotConfigured("This credential has not been set.")
    if get_settings().secret_store == "secret_manager":
        return _sm_get(ref)
    doc = db.repo(COLLECTION).get(ref)
    if not doc:
        raise NotConfigured("This credential has not been set.")
    blob = base64.b64decode(doc["ciphertext"])
    return AESGCM(_key()).decrypt(blob[:12], blob[12:], ref.encode()).decode()


def delete(db: Database, ref: str) -> None:
    if ref and get_settings().secret_store != "secret_manager":
        db.repo(COLLECTION).delete(ref)


def new_ref(prefix: str) -> str:
    return f"{prefix}-{pysecrets.token_hex(6)}"


def _sm_name(ref: str) -> str:
    return f"projects/{get_settings().firebase_project_id}/secrets/admin-{ref}"


def _sm_put(ref: str, value: str) -> None:
    from google.cloud import secretmanager  # optional dependency group "secrets"

    client = secretmanager.SecretManagerServiceClient()
    parent = f"projects/{get_settings().firebase_project_id}"
    try:
        client.create_secret(request={"parent": parent, "secret_id": f"admin-{ref}",
                                      "secret": {"replication": {"automatic": {}}}})
    except Exception:  # already exists
        pass
    client.add_secret_version(request={"parent": _sm_name(ref), "payload": {"data": value.encode()}})


def _sm_get(ref: str) -> str:
    from google.cloud import secretmanager

    client = secretmanager.SecretManagerServiceClient()
    return client.access_secret_version(request={"name": f"{_sm_name(ref)}/versions/latest"}).payload.data.decode()


def random_token(n: int = 32) -> str:
    return pysecrets.token_urlsafe(n)
