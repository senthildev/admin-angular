"""Console sessions (`sessions/{id}`): one per sign-in, used for login history, "sign out
other sessions" and to carry the second-factor (TOTP) check. Device details come only from
the User-Agent header; locations are never guessed."""

from __future__ import annotations

import re
import secrets
from datetime import timedelta

from app.repositories.base import Database, Filter, now

COLLECTION = "sessions"
SESSION_TTL = timedelta(days=14)
TOUCH_EVERY = timedelta(minutes=2)


def describe_user_agent(ua: str) -> dict:
    ua = ua or ""
    browser = next((name for pat, name in [
        (r"Edg/", "Edge"), (r"OPR/|Opera", "Opera"), (r"Firefox/", "Firefox"), (r"Chrome/", "Chrome"),
        (r"Safari/", "Safari")] if re.search(pat, ua)), "Unknown browser")
    os_name = next((name for pat, name in [
        (r"Windows", "Windows"), (r"iPhone|iPad", "iOS"), (r"Android", "Android"), (r"Mac OS X", "macOS"),
        (r"Linux", "Linux")] if re.search(pat, ua)), "Unknown OS")
    device = "Mobile" if re.search(r"Mobi|iPhone|Android", ua) else "Desktop"
    return {"browser": browser, "os": os_name, "device": device}


def create(db: Database, uid: str, *, user_agent: str, ip: str, mfa_verified: bool, method: str) -> dict:
    session_id = secrets.token_urlsafe(24)
    ts = now()
    return db.repo(COLLECTION).create({
        "uid": uid,
        "method": method,
        "mfaVerified": mfa_verified,
        "userAgent": user_agent[:300],
        **describe_user_agent(user_agent),
        "ip": ip,
        "lastSeenAt": ts,
        "expiresAt": ts + SESSION_TTL,
        "revokedAt": None,
    }, session_id)


def get_valid(db: Database, session_id: str, uid: str) -> dict | None:
    doc = db.repo(COLLECTION).get(session_id)
    if not doc or doc.get("uid") != uid or doc.get("revokedAt"):
        return None
    expires = doc.get("expiresAt")
    if expires and expires < now():
        return None
    last = doc.get("lastSeenAt")
    if not last or now() - last > TOUCH_EVERY:
        db.repo(COLLECTION).update(session_id, {"lastSeenAt": now()})
    return doc


def list_for(db: Database, uid: str, limit: int = 30) -> list[dict]:
    return db.repo(COLLECTION).scan([Filter("uid", "==", uid)], order_by="createdAt", descending=True, limit=limit)


def revoke(db: Database, session_id: str) -> None:
    db.repo(COLLECTION).update(session_id, {"revokedAt": now()})


def revoke_others(db: Database, uid: str, keep: str | None) -> int:
    n = 0
    for s in list_for(db, uid, limit=200):
        if s["id"] != keep and not s.get("revokedAt"):
            revoke(db, s["id"])
            n += 1
    return n
