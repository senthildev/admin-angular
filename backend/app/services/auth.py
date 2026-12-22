"""Console sign-in: username or email + password, checked server-side so attempts are
rate-limited and recorded. Returns a Firebase custom token (the browser signs in with it) and
a console session."""

from __future__ import annotations

from datetime import timedelta

from app.core.exceptions import Forbidden, NotConfigured, Unauthorized
from app.integrations.firebase.identity import Identity
from app.repositories.base import Database, now
from app.services import audit, install, rate_limit, sessions
from app.services import roles as roles_service
from app.services.permissions import CONSOLE_PERMISSION


def _api_key(db: Database) -> str:
    cfg = (db.repo("systemSettings").get("install") or {}).get("webConfig") or {}
    if not cfg.get("apiKey"):
        raise NotConfigured("The console is not installed yet.", code="not_installed")
    return cfg["apiKey"]


def resolve_email(db: Database, identifier: str) -> tuple[str, str | None]:
    ident = identifier.strip().lower()
    if "@" in ident:
        return ident, None
    mapping = db.repo("usernames").get(ident)
    if not mapping:
        return "", None
    user = db.repo("users").get(mapping["uid"]) or {}
    return (user.get("email") or "").lower(), mapping["uid"]


def login(db: Database, identity: Identity, *, identifier: str, password: str, ip: str, user_agent: str) -> dict:
    if not install.is_installed(db):
        raise NotConfigured("The console is not installed yet.", code="not_installed")
    rate_limit.db_limit(db, f"login-ip:{ip}", limit=30, window=timedelta(minutes=10))
    rate_limit.db_limit(db, f"login-id:{identifier.strip().lower()}", limit=8, window=timedelta(minutes=15))
    email, _ = resolve_email(db, identifier)
    try:
        if not email:
            raise Unauthorized("The username or password is incorrect.", code="invalid_credentials")
        uid = identity.check_password(_api_key(db), email, password)
    except Unauthorized as exc:
        audit.record(db, None, "auth.login_failed", resource_type="auth", summary=f"Failed sign-in for {identifier[:60]}",
                     severity="warning", ip=ip, user_agent=user_agent, metadata={"reason": exc.code})
        raise
    user = db.repo("users").get(uid) or {}
    if user.get("status") in ("inactive", "suspended", "deleted"):
        raise Forbidden("This account is deactivated.", code="account_inactive")
    perms, _ = roles_service.role_permissions(db, user.get("role") or "user")
    if CONSOLE_PERMISSION not in perms:
        raise Forbidden("This account does not have access to the admin console.", code="no_console_access")
    sec = db.repo("userSecurity").get(uid) or {}
    mfa = bool(sec.get("totpEnabled"))
    session = sessions.create(db, uid, user_agent=user_agent, ip=ip, mfa_verified=not mfa, method="password")
    db.repo("users").update(uid, {"lastLoginAt": now()})
    audit.record(db, None, "auth.login", resource_type="auth", resource_id=uid, summary="Signed in",
                 ip=ip, user_agent=user_agent, metadata={"uid": uid, "mfa": mfa})
    out = {"sessionId": session["id"], "mfaRequired": mfa}
    try:
        out["customToken"] = identity.create_custom_token(uid, {"role": user.get("role", "user")})
    except Exception:  # noqa: BLE001 - signing unavailable (service account lacks iam.serviceAccounts.signBlob)
        # The password was verified above; the browser completes a normal email/password
        # sign-in with the same credentials. Only reached after a correct password.
        out["signInEmail"] = email
    return out


def request_password_reset(db: Database, identity: Identity, *, identifier: str, ip: str) -> None:
    rate_limit.db_limit(db, f"reset-ip:{ip}", limit=10, window=timedelta(hours=1))
    email, _ = resolve_email(db, identifier)
    if email:
        identity.send_password_reset(_api_key(db), email)
