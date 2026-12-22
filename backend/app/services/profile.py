"""The signed-in user's own profile (`users/{uid}`, merge-only on console fields).

Email change flow (chosen for safety): the new address is not applied until it is proven.
A random token (stored hashed in `userSecurity.pendingEmail*`, 24 h) is emailed to the *new*
address as a console link; confirming it — while signed in as the same user — updates
Firebase Authentication and the profile and marks the email verified. The old address keeps
working until then, so a typo can't lock anyone out.

Phone changes go through the OTP flow in services/security.py (`/security/phone/*`).
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets as pysecrets
from datetime import timedelta
from typing import TYPE_CHECKING
from zoneinfo import available_timezones

from app.core.exceptions import Conflict, NotFound, ValidationFailed
from app.integrations.firebase.identity import Identity
from app.repositories.base import Database, now
from app.schemas.users import username_problem
from app.services import audit, rate_limit, sessions
from app.services import security as security_service
from app.services.users import search_tokens

if TYPE_CHECKING:
    from app.core.security import Principal

EDITABLE = ("displayName", "address", "state", "postalCode", "country", "language", "timezone")
EMAIL_TTL = timedelta(hours=24)
_TZ: set[str] | None = None


def _timezones() -> set[str]:
    global _TZ
    if _TZ is None:
        _TZ = available_timezones()
    return _TZ


def get(db: Database, principal: Principal) -> dict:
    u = db.repo("users").get(principal.uid) or {}
    sec = db.repo("userSecurity").get(principal.uid) or {}
    return {
        "uid": principal.uid,
        "displayName": u.get("displayName", ""),
        "username": u.get("username", ""),
        "email": principal.email or u.get("email", ""),
        "emailVerified": bool(u.get("emailVerified")),
        "pendingEmail": sec.get("pendingEmail", "") if sec.get("pendingEmailExpiresAt") and sec["pendingEmailExpiresAt"] > now() else "",
        "phone": u.get("phone", ""),
        "phoneVerified": bool(u.get("phoneVerified")),
        "photoURL": u.get("photoURL", ""),
        "address": u.get("address", ""),
        "state": u.get("state", ""),
        "postalCode": u.get("postalCode", ""),
        "country": u.get("country", ""),
        "language": u.get("language", "en"),
        "timezone": u.get("timezone", ""),
        "role": u.get("role", principal.role),
        "status": u.get("status", "active"),
        "preferences": u.get("preferences", {}),
        "createdAt": u.get("createdAt"),
        "lastLoginAt": u.get("lastLoginAt"),
    }


def update(db: Database, identity: Identity, principal: Principal, data: dict) -> dict:
    users = db.repo("users")
    current = users.get(principal.uid) or {}
    patch = {k: v for k, v in data.items() if k in EDITABLE and v is not None}
    if "timezone" in patch and patch["timezone"] and patch["timezone"] not in _timezones():
        raise ValidationFailed("Choose a valid time zone.", details=[{"field": "timezone", "message": "Unknown time zone"}])
    if "postalCode" in patch and patch["postalCode"] and not re.fullmatch(r"[A-Za-z0-9 -]{3,12}", patch["postalCode"]):
        raise ValidationFailed("Enter a valid postal code.", details=[{"field": "postalCode", "message": "Invalid postal code"}])
    username = (data.get("username") or "").strip().lower()
    if username and username != current.get("username"):
        _rename(db, principal.uid, current.get("username", ""), username)
        patch["username"] = username
    if "phone" in data and (data.get("phone") or "") != current.get("phone", ""):
        raise ValidationFailed("Verify a new phone number with a one-time code (Security → Phone).",
                               code="phone_requires_verification")
    if not patch:
        return get(db, principal)
    name = patch.get("displayName", current.get("displayName", ""))
    patch["searchTokens"] = search_tokens(name, current.get("email", ""), patch.get("username", current.get("username", "")))
    users.upsert(principal.uid, patch)
    if "displayName" in patch:
        identity.update_user(principal.uid, display_name=patch["displayName"] or None)
    audit.record(db, principal, "profile.updated", resource_type="profile", resource_id=principal.uid,
                 summary="Profile updated", metadata={"fields": sorted(k for k in patch if k != "searchTokens")})
    return get(db, principal)


def _rename(db: Database, uid: str, old: str, new: str) -> None:
    if problem := username_problem(new):
        raise ValidationFailed(problem, details=[{"field": "username", "message": problem}])

    def tx(t):
        names = t.repo("usernames")
        taken = names.get(new)
        if taken and taken.get("uid") != uid:
            raise Conflict("That username is taken.", code="username_taken",
                           details=[{"field": "username", "message": "That username is taken"}])
        names.upsert(new, {"uid": uid})
        if old and old != new:
            names.delete(old)

    db.transaction(tx)


def set_preferences(db: Database, principal: Principal, theme: str | None) -> dict:
    users = db.repo("users")
    prefs = dict((users.get(principal.uid) or {}).get("preferences") or {})
    prefs["theme"] = theme
    users.upsert(principal.uid, {"preferences": prefs})
    return {"preferences": prefs}


def set_photo(db: Database, identity: Identity, principal: Principal, url: str) -> dict:
    db.repo("users").upsert(principal.uid, {"photoURL": url})
    try:
        identity.update_user(principal.uid, photo_url=url)
    except Exception:  # noqa: BLE001 - the profile photo is what the console shows
        pass
    audit.record(db, principal, "profile.photo_updated", resource_type="profile", resource_id=principal.uid,
                 summary="Profile photo updated")
    return get(db, principal)


def remove_photo(db: Database, identity: Identity, principal: Principal) -> dict:
    db.repo("users").upsert(principal.uid, {"photoURL": ""})
    try:
        identity.update_user(principal.uid, photo_url=None)
    except Exception:  # noqa: BLE001
        pass
    return get(db, principal)


def _h(v: str) -> str:
    return hashlib.sha256(v.encode()).hexdigest()


def request_email_change(db: Database, identity: Identity, principal: Principal, *, new_email: str, password: str,
                         console_url: str) -> dict:
    new_email = new_email.strip().lower()
    if new_email == (principal.email or "").lower():
        raise ValidationFailed("That's already your email.")
    security_service.reauthenticate(db, identity, principal, password)
    rate_limit.db_limit(db, f"email-change:{principal.uid}", limit=3, window=timedelta(hours=1))
    if identity.get_user_by_email(new_email):
        raise Conflict("Another account already uses this email.", code="email_exists")
    token = pysecrets.token_urlsafe(32)
    link = f"{console_url.rstrip('/')}/settings/profile?confirmEmail={token}"
    security_service.deliver_email(db, to=new_email, subject="Confirm your new email address",
                                   text=f"Hello,\n\nConfirm this address for your admin console account:\n{link}\n\n"
                                        "The link expires in 24 hours. If you didn't request this, ignore this email.")
    db.repo("userSecurity").upsert(principal.uid, {"pendingEmail": new_email, "pendingEmailHash": _h(token),
                                                   "pendingEmailExpiresAt": now() + EMAIL_TTL})
    audit.record(db, principal, "profile.email_change_requested", resource_type="profile", resource_id=principal.uid,
                 summary="Email change requested", metadata={"newEmail": new_email})
    return {"ok": True, "pendingEmail": new_email}


def confirm_email_change(db: Database, identity: Identity, principal: Principal, token: str) -> dict:
    sec_repo = db.repo("userSecurity")
    sec = sec_repo.get(principal.uid) or {}
    if not sec.get("pendingEmailHash") or not hmac.compare_digest(sec["pendingEmailHash"], _h(token)):
        raise ValidationFailed("This confirmation link is not valid for your account.", code="email_token_invalid")
    if not sec.get("pendingEmailExpiresAt") or sec["pendingEmailExpiresAt"] < now():
        raise ValidationFailed("This confirmation link has expired. Request a new one.", code="email_token_expired")
    new_email = sec["pendingEmail"]
    identity.update_user(principal.uid, email=new_email, email_verified=True)
    users = db.repo("users")
    u = users.get(principal.uid) or {}
    users.upsert(principal.uid, {"email": new_email, "emailVerified": True,
                                 "searchTokens": search_tokens(u.get("displayName", ""), new_email, u.get("username", ""))})
    sec_repo.upsert(principal.uid, {"pendingEmail": "", "pendingEmailHash": "", "pendingEmailExpiresAt": None})
    audit.record(db, principal, "profile.email_changed", resource_type="profile", resource_id=principal.uid,
                 summary="Email address changed", metadata={"newEmail": new_email})
    return get(db, principal) | {"email": new_email, "emailVerified": True}


def deactivate(db: Database, identity: Identity, principal: Principal, *, password: str, confirm: str) -> dict:
    if confirm.strip().upper() != "DEACTIVATE":
        raise ValidationFailed("Type DEACTIVATE to confirm.", code="confirmation_required")
    security_service.reauthenticate(db, identity, principal, password)
    users = db.repo("users")
    from app.repositories.base import Filter
    from app.services.permissions import SUPER_ADMIN
    if principal.role == SUPER_ADMIN:
        others = [u for u in users.scan([Filter("role", "==", SUPER_ADMIN)], limit=50)
                  if u["id"] != principal.uid and u.get("status", "active") == "active"]
        if not others:
            raise Conflict("You're the only active Super Admin. Make someone else a Super Admin first.",
                           code="last_super_admin")
    if not users.get(principal.uid):
        raise NotFound("Profile not found.")
    users.update(principal.uid, {"status": "inactive", "deactivatedAt": now()})
    identity.update_user(principal.uid, disabled=True)
    identity.revoke_tokens(principal.uid)
    sessions.revoke_others(db, principal.uid, None)
    audit.record(db, principal, "profile.deactivated", resource_type="profile", resource_id=principal.uid,
                 summary="Account deactivated by its owner", severity="warning")
    return {"ok": True}
