"""First-run installation.

State lives in `systemSettings/install`:
    state: "pending" (no doc) → "claimed" (an installer proved control, holds a short lock)
           → "installed"
A claim requires proof of control:
    - "google": a Google account that can administer the Firebase project (IAM check with the
      installer's own OAuth token), or
    - "setup_code": the ADMIN_SETUP_CODE configured on the server.
Until installed, every other endpoint of the console is unusable (no admin exists yet), and
once installed the install endpoints refuse to run again.
"""

from __future__ import annotations

import hmac
import re
import secrets
from datetime import timedelta

import httpx

from app.core.config import get_settings
from app.core.exceptions import AppError, Conflict, Forbidden, ProviderError, ValidationFailed
from app.integrations.firebase.identity import Identity
from app.repositories.base import Database, now
from app.schemas.users import username_problem
from app.services import roles as roles_service
from app.services import website as website_service
from app.services.permissions import SUPER_ADMIN

DOC = ("systemSettings", "install")
WEB_CONFIG_KEYS = ("apiKey", "authDomain", "projectId", "storageBucket", "messagingSenderId", "appId", "measurementId")
OWNER_PERMISSIONS = ["resourcemanager.projects.setIamPolicy", "firebase.projects.update"]


def _doc(db: Database) -> dict:
    return db.repo(DOC[0]).get(DOC[1]) or {"state": "pending"}


def is_installed(db: Database) -> bool:
    return _doc(db).get("state") == "installed"


def status(db: Database) -> dict:
    d = _doc(db)
    settings = get_settings()
    methods = ["google"] + (["setup_code"] if settings.admin_setup_code else [])
    out = {"installed": d.get("state") == "installed", "state": d.get("state", "pending"),
           "projectId": settings.firebase_project_id, "ownershipMethods": methods,
           "webConfig": d.get("webConfig")}
    if out["installed"]:
        out["site"] = website_service.public(db)
    return out


def normalise_web_config(raw: dict) -> dict:
    cfg = {k: str(raw.get(k, "")).strip() for k in WEB_CONFIG_KEYS if raw.get(k)}
    # appId is optional: sign-in works without it (Firebase Hosting's /__/firebase/init.json omits it
    # when the site isn't linked to a web app); only Analytics needs it.
    missing = [k for k in ("apiKey", "authDomain", "projectId") if not cfg.get(k)]
    if missing:
        raise ValidationFailed(f"This doesn't look like a Firebase web config: missing {', '.join(missing)}.",
                               details={"missing": missing})
    for k, v in cfg.items():
        if len(v) > 200 or not re.fullmatch(r"[A-Za-z0-9:._\-]+", v):
            raise ValidationFailed(f"{k} has unexpected characters.")
    return cfg


def verify_config(db: Database, identity: Identity, raw: dict) -> dict:
    """Checks a pasted web config against this server's Firebase project. Each check is
    reported, so the wizard can show exactly what to fix."""
    settings = get_settings()
    checks: list[dict] = []

    def check(key: str, label: str, fn) -> bool:
        try:
            detail = fn()
            checks.append({"id": key, "label": label, "ok": True, "detail": detail or ""})
            return True
        except AppError as exc:
            checks.append({"id": key, "label": label, "ok": False, "detail": exc.message})
        except Exception as exc:  # noqa: BLE001 - reported to the installer, not raised
            checks.append({"id": key, "label": label, "ok": False, "detail": type(exc).__name__})
        return False

    cfg: dict = {}

    def parse():
        nonlocal cfg
        cfg = normalise_web_config(raw)
        return cfg["projectId"]

    if not check("format", "Config format", parse):
        return {"ok": False, "checks": checks}

    def same_project():
        if cfg["projectId"] != settings.firebase_project_id:
            raise AppError(f"This server runs in project '{settings.firebase_project_id}', "
                           f"but the config is for '{cfg['projectId']}'. Deploy the admin API to that project, "
                           "or paste this project's config.", code="project_mismatch")
        return "matches the server's project"

    auth_cfg: dict = {}

    def api_key():
        nonlocal auth_cfg
        auth_cfg = identity.project_auth_config(cfg["apiKey"])
        # getProjectConfig reports the project *number*, which the web config carries as
        # messagingSenderId; a named ID is compared directly.
        reported = str(auth_cfg.get("projectId", ""))
        expected = cfg.get("messagingSenderId", "") if reported.isdigit() else cfg["projectId"]
        if reported and expected and reported != expected and not _emulated():
            raise AppError("The API key belongs to a different project.", code="project_mismatch")
        return "accepted by Firebase Authentication"

    def password_provider():
        if auth_cfg and auth_cfg.get("allowPasswordUser") is False:
            raise AppError("Enable Email/Password in Firebase Console → Authentication → Sign-in method.",
                           code="password_provider_disabled")
        return "email/password sign-in available"

    def database():
        db.health()
        return f"{settings.database_provider} reachable"

    def admin_sdk():
        identity.list_users(max_results=1)
        return "Firebase Admin SDK authorised"

    check("project", "Project", same_project)
    check("apiKey", "Web API key", api_key)
    check("passwordProvider", "Email/password sign-in", password_provider)
    check("database", "Database", database)
    check("adminSdk", "Admin access", admin_sdk)
    ok = all(c["ok"] for c in checks)
    if ok:
        repo = db.repo(DOC[0])
        current = _doc(db)
        if current.get("state") != "installed":
            repo.upsert(DOC[1], {"state": current.get("state", "pending"), "webConfig": cfg})
    return {"ok": ok, "checks": checks, "webConfig": cfg if ok else None}


def _emulated() -> bool:
    import os
    return bool(os.environ.get("FIREBASE_AUTH_EMULATOR_HOST"))


def _google_owner(project_id: str, access_token: str, expected_email: str) -> None:
    try:
        info = httpx.get("https://oauth2.googleapis.com/tokeninfo", params={"access_token": access_token}, timeout=10)
        r = httpx.post(f"https://cloudresourcemanager.googleapis.com/v1/projects/{project_id}:testIamPermissions",
                       headers={"Authorization": f"Bearer {access_token}"},
                       json={"permissions": OWNER_PERMISSIONS}, timeout=10)
    except httpx.HTTPError as exc:
        raise ProviderError("Google could not be reached to verify ownership.") from exc
    if info.status_code != 200 or info.json().get("email", "").lower() != expected_email.lower():
        raise Forbidden("The Google token does not belong to the signed-in account.", code="ownership_failed")
    granted = set((r.json() if r.status_code == 200 else {}).get("permissions", []))
    if not granted:
        raise Forbidden("This Google account can't administer the Firebase project. Sign in as a project owner.",
                        code="ownership_failed")


def claim(db: Database, identity: Identity, *, method: str, code: str = "", id_token: str = "",
          access_token: str = "") -> dict:
    settings = get_settings()
    current = _doc(db)
    if current.get("state") == "installed":
        raise Conflict("This console is already installed.", code="already_installed")
    if not current.get("webConfig"):
        raise ValidationFailed("Verify the Firebase configuration first.", code="config_not_verified")
    claimant = ""
    if method == "setup_code":
        if not settings.admin_setup_code or len(settings.admin_setup_code) < 12:
            raise Forbidden("Setup codes are not enabled on this server.", code="setup_code_disabled")
        if not hmac.compare_digest(code.strip(), settings.admin_setup_code):
            raise Forbidden("That setup code is not correct.", code="ownership_failed")
        claimant = "setup_code"
    elif method == "google":
        claims = identity.verify_token(id_token)
        _google_owner(settings.firebase_project_id, access_token, claims.get("email", ""))
        claimant = claims.get("email", "")
    else:
        raise ValidationFailed("Unknown verification method.")

    token = secrets.token_urlsafe(32)
    expires = now() + timedelta(minutes=settings.install_lock_minutes)

    def tx(t):
        repo = t.repo(DOC[0])
        doc = repo.get(DOC[1]) or {"state": "pending"}
        if doc.get("state") == "installed":
            raise Conflict("This console is already installed.", code="already_installed")
        lock = doc.get("lockExpiresAt")
        if doc.get("state") == "claimed" and lock and lock > now() and doc.get("claimedBy") != claimant:
            raise Conflict("Another installation is in progress. Try again in a few minutes.", code="install_locked")
        repo.upsert(DOC[1], {"state": "claimed", "claimedBy": claimant, "installTokenHash": _h(token),
                             "lockExpiresAt": expires})

    db.transaction(tx)
    return {"installToken": token, "expiresAt": expires}


def _h(token: str) -> str:
    import hashlib
    return hashlib.sha256(token.encode()).hexdigest()


def _require_token(db: Database, token: str) -> dict:
    doc = _doc(db)
    if doc.get("state") == "installed":
        raise Conflict("This console is already installed.", code="already_installed")
    if doc.get("state") != "claimed" or not token or not hmac.compare_digest(doc.get("installTokenHash", ""), _h(token)):
        raise Forbidden("Your installation session is not valid. Verify ownership again.", code="install_token_invalid")
    if doc.get("lockExpiresAt") and doc["lockExpiresAt"] < now():
        raise Forbidden("Your installation session expired. Verify ownership again.", code="install_token_expired")
    return doc


def validate_password(password: str) -> None:
    problems = []
    if len(password) < 12:
        problems.append("at least 12 characters")
    if not re.search(r"[A-Z]", password) or not re.search(r"[a-z]", password):
        problems.append("upper- and lower-case letters")
    if not re.search(r"\d", password):
        problems.append("a number")
    if not re.search(r"[^A-Za-z0-9]", password):
        problems.append("a symbol")
    if problems:
        raise ValidationFailed("The password needs " + ", ".join(problems) + ".", code="weak_password")


def create_admin(db: Database, identity: Identity, *, token: str, email: str, username: str, password: str,
                 display_name: str) -> dict:
    doc = _require_token(db, token)
    username = username.strip().lower()
    if problem := username_problem(username):
        raise ValidationFailed(problem, details=[{"field": "username", "message": problem}])
    validate_password(password)
    if doc.get("adminUid"):
        raise Conflict("The administrator account was already created.", code="admin_exists")
    if identity.get_user_by_email(email):
        raise Conflict("An account with this email already exists. Use a different email for the administrator.",
                       code="email_exists")
    user = identity.create_user(email=email, password=password, display_name=display_name)
    identity.set_claims(user.uid, {"role": SUPER_ADMIN})
    roles_service.seed(db)
    from app.services.users import search_tokens

    db.repo("users").upsert(user.uid, {
        "displayName": display_name, "email": email, "username": username, "role": SUPER_ADMIN,
        "status": "active", "emailVerified": False, "phoneVerified": False, "source": "admin_install", "registeredAt": now(),
        "searchTokens": search_tokens(display_name, email, username),
    })
    db.repo("usernames").create({"uid": user.uid}, username)
    db.repo(DOC[0]).update(DOC[1], {"adminUid": user.uid})
    return {"uid": user.uid, "email": email, "username": username}


def save_branding(db: Database, *, token: str, name: str, logo_url: str, support_email: str,
                  support_phone: str) -> dict:
    _require_token(db, token)
    settings = website_service.get(db)
    # Without an uploaded logo, keep the default logo.
    logo_url = logo_url or settings["branding"].get("logoUrl", "")
    settings["branding"].update(name=name, logoUrl=logo_url, compactLogoUrl=logo_url, faviconUrl=logo_url,
                                supportEmail=support_email, supportPhone=support_phone)
    settings.pop("updatedAt", None)
    return website_service.save(db, settings)


def complete(db: Database, *, token: str) -> dict:
    doc = _require_token(db, token)
    if not doc.get("adminUid"):
        raise ValidationFailed("Create the administrator account first.", code="admin_missing")
    from app.services import plans as plans_service

    plans_service.seed(db)
    db.repo(DOC[0]).update(DOC[1], {"state": "installed", "installedAt": now(), "installTokenHash": "",
                                    "lockExpiresAt": None})
    return status(db)
