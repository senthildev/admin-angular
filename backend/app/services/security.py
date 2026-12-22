"""Account security: password changes, re-authentication, email verification, phone OTP,
optional TOTP two-factor authentication and console sessions.

Secrets never leave the server: TOTP secrets are stored through the secrets service (only a
reference sits in the server-only `userSecurity/{uid}` document), recovery codes and OTPs are
stored as SHA-256 hashes, and nothing here is logged.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets as pysecrets
from datetime import timedelta
from typing import TYPE_CHECKING

import pyotp

from app.core.exceptions import AppError, Forbidden, NotConfigured, RateLimited, Unauthorized, ValidationFailed
from app.integrations.firebase.identity import Identity
from app.repositories.base import Database, now
from app.services import audit, rate_limit, secrets, sessions
from app.services import auth as auth_service
from app.services.install import validate_password

if TYPE_CHECKING:
    from app.core.security import Principal

SECURITY = "userSecurity"
OTP = "otpCodes"
OTP_TTL = timedelta(minutes=10)
OTP_COOLDOWN = timedelta(seconds=60)
OTP_MAX_ATTEMPTS = 5
PHONE = re.compile(r"^\+[1-9][0-9]{6,14}$")


def _h(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


# -- delivery (channels are built by the Channel module; imported lazily) -------------------
def deliver_email(db: Database, *, to: str, subject: str, text: str) -> None:
    import html as html_lib

    try:
        from app.services.channels import sender
    except ImportError as exc:
        raise NotConfigured("Set up the Email channel (Channel → Email) to send this message.",
                            code="email_not_configured") from exc
    body = "<br>".join(html_lib.escape(line) for line in text.splitlines())
    try:
        sender.send_email(db, to, subject, f"<p style=\"font-family:sans-serif\">{body}</p>", text)
    except NotConfigured as exc:
        raise NotConfigured("Set up the Email channel (Channel → Email) to send this message.",
                            code="email_not_configured") from exc


def deliver_sms(db: Database, *, to: str, text: str) -> None:
    try:
        from app.services.channels import sender
    except ImportError as exc:
        raise NotConfigured("Set up the SMS channel (Channel → SMS) to send verification codes.",
                            code="sms_not_configured") from exc
    try:
        sender.send_sms(db, to, text)
    except NotConfigured as exc:
        raise NotConfigured("Set up the SMS channel (Channel → SMS) to send verification codes.",
                            code="sms_not_configured") from exc


# -- re-authentication -------------------------------------------------------------------
def reauthenticate(db: Database, identity: Identity, principal: Principal, password: str) -> None:
    """Confirms the caller's current password (for sensitive actions)."""
    rate_limit.db_limit(db, f"reauth:{principal.uid}", limit=8, window=timedelta(minutes=15))
    if not password:
        raise Unauthorized("Enter your current password.", code="reauth_required")
    email = principal.email or (db.repo("users").get(principal.uid) or {}).get("email", "")
    try:
        uid = identity.check_password(auth_service._api_key(db), email, password)
    except Unauthorized as exc:
        audit.record(db, principal, "security.reauth_failed", resource_type="security", resource_id=principal.uid,
                     severity="warning", summary="Wrong password during re-authentication")
        raise Unauthorized("Your current password is incorrect.", code="reauth_failed") from exc
    if uid != principal.uid:
        raise Forbidden("Re-authentication failed.", code="reauth_failed")


# -- overview ------------------------------------------------------------------------------
def overview(db: Database, identity: Identity, principal: Principal) -> dict:
    user = db.repo("users").get(principal.uid) or {}
    sec = db.repo(SECURITY).get(principal.uid) or {}
    try:
        ident = identity.get_user(principal.uid)
        email_verified = ident.email_verified
    except AppError:
        email_verified = bool(user.get("emailVerified"))
    if email_verified != bool(user.get("emailVerified")):
        db.repo("users").upsert(principal.uid, {"emailVerified": email_verified})
    return {
        "email": principal.email or user.get("email", ""),
        "emailVerified": email_verified,
        "phone": user.get("phone", ""),
        "phoneVerified": bool(user.get("phoneVerified")),
        "passwordChangedAt": sec.get("passwordChangedAt"),
        "twoFactorEnabled": bool(sec.get("totpEnabled")),
        "twoFactorEnabledAt": sec.get("totpEnabledAt"),
        "recoveryCodesRemaining": len(sec.get("recoveryCodeHashes", [])) if sec.get("totpEnabled") else 0,
    }


# -- password ----------------------------------------------------------------------------
def change_password(db: Database, identity: Identity, principal: Principal, *, current: str, new: str,
                    sign_out_others: bool) -> dict:
    reauthenticate(db, identity, principal, current)
    if new == current:
        raise ValidationFailed("Choose a password you haven't used here.", code="password_reused")
    validate_password(new)
    identity.update_user(principal.uid, password=new)
    db.repo(SECURITY).upsert(principal.uid, {"passwordChangedAt": now()})
    revoked = sessions.revoke_others(db, principal.uid, principal.session_id) if sign_out_others else 0
    audit.record(db, principal, "security.password_changed", resource_type="security", resource_id=principal.uid,
                 summary="Password changed", metadata={"signedOutSessions": revoked})
    return {"ok": True, "signedOutSessions": revoked}


def send_password_reset(db: Database, identity: Identity, principal: Principal) -> None:
    rate_limit.db_limit(db, f"reset-self:{principal.uid}", limit=3, window=timedelta(hours=1))
    identity.send_password_reset(auth_service._api_key(db), principal.email)
    audit.record(db, principal, "security.password_reset_requested", resource_type="security",
                 resource_id=principal.uid, summary="Password reset email requested")


# -- email verification --------------------------------------------------------------------
def send_email_verification(db: Database, identity: Identity, principal: Principal) -> None:
    rate_limit.db_limit(db, f"verify-email:{principal.uid}", limit=3, window=timedelta(hours=1),
                        message="You've requested several emails. Try again in an hour.")
    ident = identity.get_user(principal.uid)
    if ident.email_verified:
        raise ValidationFailed("Your email is already verified.", code="already_verified")
    link = identity.email_verification_link(ident.email)
    deliver_email(db, to=ident.email, subject="Verify your email address",
                  text=f"Hello,\n\nConfirm your email address for the admin console:\n{link}\n\n"
                       "If you didn't request this, ignore this message.")
    audit.record(db, principal, "security.email_verification_sent", resource_type="security",
                 resource_id=principal.uid, summary="Verification email sent")


# -- phone OTP ---------------------------------------------------------------------------------
def normalise_phone(raw: str) -> str:
    phone = re.sub(r"[\s()-]", "", raw or "")
    if not PHONE.match(phone):
        raise ValidationFailed("Enter the phone number with its country code, e.g. +919876543210.",
                               code="invalid_phone")
    return phone


def send_phone_otp(db: Database, principal: Principal, raw_phone: str) -> dict:
    phone = normalise_phone(raw_phone)
    rate_limit.db_limit(db, f"otp-user:{principal.uid}", limit=5, window=timedelta(hours=1),
                        message="Too many codes requested. Try again in an hour.")
    rate_limit.db_limit(db, f"otp-phone:{phone}", limit=5, window=timedelta(hours=1),
                        message="Too many codes sent to this number. Try again later.")
    repo = db.repo(OTP)
    current = repo.get(principal.uid)
    ts = now()
    if current and current.get("sentAt") and ts - current["sentAt"] < OTP_COOLDOWN:
        wait = int((OTP_COOLDOWN - (ts - current["sentAt"])).total_seconds()) + 1
        raise RateLimited(f"Wait {wait} seconds before requesting another code.", details={"retryAfter": wait})
    code = f"{pysecrets.randbelow(1_000_000):06d}"
    deliver_sms(db, to=phone, text=f"Your verification code is {code}. It expires in 10 minutes.")
    repo.upsert(principal.uid, {"phone": phone, "codeHash": _h(f"{principal.uid}:{phone}:{code}"), "sentAt": ts,
                                "expiresAt": ts + OTP_TTL, "attempts": 0})
    return {"ok": True, "phone": phone, "expiresInSeconds": int(OTP_TTL.total_seconds()),
            "resendInSeconds": int(OTP_COOLDOWN.total_seconds())}


def verify_phone_otp(db: Database, identity: Identity, principal: Principal, code: str) -> dict:
    repo = db.repo(OTP)
    doc = repo.get(principal.uid)
    if not doc or not doc.get("codeHash"):
        raise ValidationFailed("Request a new code first.", code="otp_missing")
    if doc.get("expiresAt") and doc["expiresAt"] < now():
        repo.delete(principal.uid)
        raise ValidationFailed("That code has expired. Request a new one.", code="otp_expired")
    attempts = int(doc.get("attempts", 0)) + 1
    if attempts > OTP_MAX_ATTEMPTS:
        repo.delete(principal.uid)
        raise RateLimited("Too many wrong codes. Request a new one.", code="otp_locked")
    phone = doc["phone"]
    if not hmac.compare_digest(doc["codeHash"], _h(f"{principal.uid}:{phone}:{code.strip()}")):
        repo.update(principal.uid, {"attempts": attempts})
        raise ValidationFailed("That code is not correct.", code="otp_invalid",
                               details={"attemptsLeft": OTP_MAX_ATTEMPTS - attempts})
    repo.delete(principal.uid)
    db.repo("users").upsert(principal.uid, {"phone": phone, "phoneVerified": True})
    identity_note = ""
    try:
        identity.update_user(principal.uid, phone_number=phone)
    except AppError as exc:  # e.g. the number is linked to another account
        identity_note = exc.message
    audit.record(db, principal, "security.phone_verified", resource_type="security", resource_id=principal.uid,
                 summary="Phone number verified")
    return {"ok": True, "phone": phone, "phoneVerified": True, "note": identity_note}


# -- TOTP two-factor ---------------------------------------------------------------------------
def _recovery_codes(n: int = 10) -> list[str]:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return ["-".join("".join(pysecrets.choice(alphabet) for _ in range(4)) for _ in range(3)) for _ in range(n)]


def setup_2fa(db: Database, principal: Principal, issuer: str) -> dict:
    sec_repo = db.repo(SECURITY)
    sec = sec_repo.get(principal.uid) or {}
    if sec.get("totpEnabled"):
        raise ValidationFailed("Two-factor authentication is already on.", code="2fa_enabled")
    secret = pyotp.random_base32()
    ref = sec.get("pendingTotpRef") or secrets.new_ref(f"totp-{principal.uid}")
    secrets.put(db, ref, secret)
    sec_repo.upsert(principal.uid, {"pendingTotpRef": ref, "pendingTotpAt": now()})
    uri = pyotp.TOTP(secret).provisioning_uri(name=principal.email or principal.uid, issuer_name=issuer or "Admin Panel")
    return {"otpauthUri": uri, "secret": secret}


def enable_2fa(db: Database, principal: Principal, code: str) -> dict:
    sec_repo = db.repo(SECURITY)
    sec = sec_repo.get(principal.uid) or {}
    ref = sec.get("pendingTotpRef")
    if not ref:
        raise ValidationFailed("Start the setup again.", code="2fa_not_started")
    if not pyotp.TOTP(secrets.get(db, ref)).verify(code.replace(" ", ""), valid_window=1):
        raise ValidationFailed("That code is not correct. Check your authenticator app's time.", code="invalid_mfa_code")
    codes = _recovery_codes()
    old = sec.get("totpSecretRef")
    sec_repo.upsert(principal.uid, {"totpEnabled": True, "totpSecretRef": ref, "pendingTotpRef": "",
                                    "totpEnabledAt": now(), "recoveryCodeHashes": [_h(c) for c in codes]})
    if old and old != ref:
        secrets.delete(db, old)
    if principal.session_id:  # this session just proved the second factor
        db.repo("sessions").update(principal.session_id, {"mfaVerified": True})
    audit.record(db, principal, "security.2fa_enabled", resource_type="security", resource_id=principal.uid,
                 summary="Two-factor authentication turned on")
    return {"ok": True, "recoveryCodes": codes}


def _verify_code(db: Database, principal: Principal, code: str) -> None:
    from app.services import mfa

    if not mfa.verify(db, principal.uid, code):
        raise Unauthorized("That code is not correct.", code="invalid_mfa_code")


def disable_2fa(db: Database, identity: Identity, principal: Principal, *, password: str, code: str) -> dict:
    sec_repo = db.repo(SECURITY)
    sec = sec_repo.get(principal.uid) or {}
    if not sec.get("totpEnabled"):
        raise ValidationFailed("Two-factor authentication is already off.", code="2fa_disabled")
    reauthenticate(db, identity, principal, password)
    _verify_code(db, principal, code)
    secrets.delete(db, sec.get("totpSecretRef", ""))
    sec_repo.upsert(principal.uid, {"totpEnabled": False, "totpSecretRef": "", "recoveryCodeHashes": [],
                                    "totpEnabledAt": None})
    audit.record(db, principal, "security.2fa_disabled", resource_type="security", resource_id=principal.uid,
                 summary="Two-factor authentication turned off", severity="warning")
    return {"ok": True}


def regenerate_recovery_codes(db: Database, identity: Identity, principal: Principal, *, password: str) -> dict:
    sec = db.repo(SECURITY).get(principal.uid) or {}
    if not sec.get("totpEnabled"):
        raise ValidationFailed("Turn on two-factor authentication first.", code="2fa_disabled")
    reauthenticate(db, identity, principal, password)
    codes = _recovery_codes()
    db.repo(SECURITY).update(principal.uid, {"recoveryCodeHashes": [_h(c) for c in codes]})
    audit.record(db, principal, "security.recovery_codes_regenerated", resource_type="security",
                 resource_id=principal.uid, summary="Recovery codes regenerated")
    return {"recoveryCodes": codes}


# -- sessions -----------------------------------------------------------------------------------
def list_sessions(db: Database, principal: Principal) -> list[dict]:
    out = []
    for s in sessions.list_for(db, principal.uid, limit=30):
        expired = s.get("expiresAt") and s["expiresAt"] < now()
        out.append({
            "id": s["id"], "browser": s.get("browser", ""), "os": s.get("os", ""), "device": s.get("device", ""),
            "method": s.get("method", ""), "createdAt": s.get("createdAt"), "lastSeenAt": s.get("lastSeenAt"),
            "current": s["id"] == principal.session_id,
            "status": "revoked" if s.get("revokedAt") else "expired" if expired else "active",
        })
    return out


def revoke_session(db: Database, principal: Principal, session_id: str) -> None:
    doc = db.repo("sessions").get(session_id)
    if not doc or doc.get("uid") != principal.uid:
        from app.core.exceptions import NotFound
        raise NotFound("Session not found.")
    sessions.revoke(db, session_id)
    audit.record(db, principal, "security.session_revoked", resource_type="security", resource_id=session_id,
                 summary="Session signed out")


def revoke_other_sessions(db: Database, identity: Identity, principal: Principal, *, everywhere: bool) -> dict:
    n = sessions.revoke_others(db, principal.uid, principal.session_id)
    if everywhere:
        # Invalidates refresh tokens on every device; this browser re-signs in automatically
        # only through a new login, so the console asks the user to sign in again.
        identity.revoke_tokens(principal.uid)
    audit.record(db, principal, "security.sessions_revoked", resource_type="security", resource_id=principal.uid,
                 summary=f"Signed out {n} other session(s)", metadata={"everywhere": everywhere})
    return {"ok": True, "revoked": n, "reauthRequired": everywhere}
