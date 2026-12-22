"""Optional TOTP two-factor authentication. Secrets and hashed recovery codes live in the
server-only `userSecurity/{uid}` document (users/{uid} is readable by its owner)."""

from __future__ import annotations

import hashlib
import hmac

import pyotp

from app.repositories.base import Database
from app.services import secrets


def verify(db: Database, uid: str, code: str) -> bool:
    sec = db.repo("userSecurity").get(uid) or {}
    if not sec.get("totpEnabled"):
        return False
    code = code.replace(" ", "").strip()
    if code.isdigit() and len(code) == 6:
        secret = secrets.get(db, sec.get("totpSecretRef", ""))
        return pyotp.TOTP(secret).verify(code, valid_window=1)
    # Recovery code: single use.
    hashed = hashlib.sha256(code.upper().encode()).hexdigest()
    codes = list(sec.get("recoveryCodeHashes", []))
    for h in codes:
        if hmac.compare_digest(h, hashed):
            codes.remove(h)
            db.repo("userSecurity").update(uid, {"recoveryCodeHashes": codes})
            return True
    return False
