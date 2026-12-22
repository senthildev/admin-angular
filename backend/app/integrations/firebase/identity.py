"""Identity gateway: every Firebase Authentication call goes through here, so services are
testable with a fake and the provider could be swapped later.

Password checks use the Identity Toolkit REST API with the project's *public* web API key
(the same key the browser uses); the Admin SDK then mints a custom token. This lets the
backend accept a username or an email, rate-limit attempts and record login history without
ever exposing account emails to the browser.
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from app.core.exceptions import AppError, Conflict, NotFound, ProviderError, Unauthorized


@dataclass
class IdentityUser:
    uid: str
    email: str
    display_name: str
    phone: str
    photo_url: str
    email_verified: bool
    disabled: bool
    providers: list[str]
    created_at_ms: int | None
    last_sign_in_ms: int | None
    custom_claims: dict


class Identity(Protocol):
    def verify_token(self, id_token: str) -> dict: ...
    def get_user(self, uid: str) -> IdentityUser: ...
    def get_user_by_email(self, email: str) -> IdentityUser | None: ...
    def list_users(self, page_token: str | None = None, max_results: int = 1000) -> tuple[list[IdentityUser], str | None]: ...
    def create_user(self, *, email: str, password: str, display_name: str = "", phone: str | None = None,
                    email_verified: bool = False) -> IdentityUser: ...
    def update_user(self, uid: str, **fields: Any) -> IdentityUser: ...
    def delete_user(self, uid: str) -> None: ...
    def set_claims(self, uid: str, claims: dict) -> None: ...
    def revoke_tokens(self, uid: str) -> None: ...
    def create_custom_token(self, uid: str, claims: dict | None = None) -> str: ...
    def check_password(self, api_key: str, email: str, password: str) -> str: ...
    def send_password_reset(self, api_key: str, email: str) -> None: ...
    def email_verification_link(self, email: str) -> str: ...
    def project_auth_config(self, api_key: str) -> dict: ...


def _to_user(u: Any) -> IdentityUser:
    meta = getattr(u, "user_metadata", None)
    return IdentityUser(
        uid=u.uid,
        email=u.email or "",
        display_name=u.display_name or "",
        phone=u.phone_number or "",
        photo_url=u.photo_url or "",
        email_verified=bool(u.email_verified),
        disabled=bool(u.disabled),
        providers=[p.provider_id for p in (u.provider_data or [])],
        created_at_ms=getattr(meta, "creation_timestamp", None),
        last_sign_in_ms=getattr(meta, "last_sign_in_timestamp", None),
        custom_claims=dict(u.custom_claims or {}),
    )


def _toolkit_base() -> str:
    emu = os.environ.get("FIREBASE_AUTH_EMULATOR_HOST")
    return f"http://{emu}/identitytoolkit.googleapis.com" if emu else "https://identitytoolkit.googleapis.com"


# How long a user's revocation state (tokensValidAfter, disabled) is reused before asking Firebase
# Auth again. `check_revoked=True` costs a network round trip on *every* request; the console's
# own session check and the users/{uid} status check still run against the database each time,
# so signing out or deactivating someone takes effect immediately regardless of this window.
REVOCATION_TTL_SECONDS = float(os.environ.get("AUTH_REVOCATION_TTL_SECONDS", "60"))


class FirebaseIdentity:
    def __init__(self) -> None:
        from app.integrations.firebase.client import auth_client

        self.auth = auth_client()
        self._revocation: dict[str, tuple[float, int, bool]] = {}  # uid -> (checkedAt, validAfterMs, disabled)
        self._lock = threading.Lock()

    def verify_token(self, id_token: str) -> dict:
        try:
            # Signature, expiry, audience and issuer are checked locally (public keys are cached).
            claims = self.auth.verify_id_token(id_token, check_revoked=False, clock_skew_seconds=10)
        except Exception as exc:  # expired, malformed, wrong project
            raise Unauthorized("Sign in again to continue.", code="invalid_token") from exc
        valid_after_ms, disabled = self._revocation_state(claims["uid"])
        if disabled:
            raise Unauthorized("This account is disabled.", code="account_disabled")
        if valid_after_ms and int(claims.get("iat", 0)) * 1000 < valid_after_ms:
            raise Unauthorized("Your session was signed out. Sign in again.", code="token_revoked")
        return claims

    def _revocation_state(self, uid: str) -> tuple[int, bool]:
        hit = self._revocation.get(uid)
        if hit and time.monotonic() - hit[0] < REVOCATION_TTL_SECONDS:
            return hit[1], hit[2]
        try:
            u = self.auth.get_user(uid)
        except self.auth.UserNotFoundError as exc:
            raise Unauthorized("Sign in again to continue.", code="invalid_token") from exc
        except Exception as exc:  # Firebase Auth unreachable: fail closed, as check_revoked did
            raise Unauthorized("Sign in again to continue.", code="invalid_token") from exc
        state = (time.monotonic(), int(u.tokens_valid_after_timestamp or 0), bool(u.disabled))
        with self._lock:
            self._revocation[uid] = state
            if len(self._revocation) > 10_000:  # bound memory on a long-lived instance
                self._revocation.clear()
        return state[1], state[2]

    def _forget(self, uid: str) -> None:
        self._revocation.pop(uid, None)

    def get_user(self, uid: str) -> IdentityUser:
        try:
            return _to_user(self.auth.get_user(uid))
        except self.auth.UserNotFoundError as exc:
            raise NotFound("User not found.") from exc

    def get_user_by_email(self, email: str) -> IdentityUser | None:
        try:
            return _to_user(self.auth.get_user_by_email(email))
        except self.auth.UserNotFoundError:
            return None

    def list_users(self, page_token=None, max_results=1000):
        page = self.auth.list_users(page_token=page_token, max_results=max_results)
        return [_to_user(u) for u in page.users], page.next_page_token or None

    def create_user(self, *, email, password, display_name="", phone=None, email_verified=False):
        try:
            u = self.auth.create_user(email=email, password=password, display_name=display_name or None,
                                      phone_number=phone or None, email_verified=email_verified)
        except self.auth.EmailAlreadyExistsError as exc:
            raise Conflict("An account with this email already exists.", code="email_exists") from exc
        except self.auth.PhoneNumberAlreadyExistsError as exc:
            raise Conflict("An account with this phone number already exists.", code="phone_exists") from exc
        except ValueError as exc:
            raise AppError(str(exc), code="invalid_identity") from exc
        return _to_user(u)

    def update_user(self, uid, **fields):
        self._forget(uid)
        try:
            return _to_user(self.auth.update_user(uid, **fields))
        except self.auth.UserNotFoundError as exc:
            raise NotFound("User not found.") from exc
        except self.auth.EmailAlreadyExistsError as exc:
            raise Conflict("An account with this email already exists.", code="email_exists") from exc
        except ValueError as exc:
            raise AppError(str(exc), code="invalid_identity") from exc

    def delete_user(self, uid):
        self._forget(uid)
        try:
            self.auth.delete_user(uid)
        except self.auth.UserNotFoundError:
            pass

    def set_claims(self, uid, claims):
        self.auth.set_custom_user_claims(uid, claims or None)

    def revoke_tokens(self, uid):
        self.auth.revoke_refresh_tokens(uid)
        self._forget(uid)

    def create_custom_token(self, uid, claims=None):
        token = self.auth.create_custom_token(uid, claims or None)
        return token.decode() if isinstance(token, bytes) else token

    def _toolkit(self, path: str, api_key: str, body: dict) -> dict:
        try:
            r = httpx.post(f"{_toolkit_base()}/v1/{path}?key={api_key}", json=body, timeout=10)
        except httpx.HTTPError as exc:
            raise ProviderError("Firebase Authentication is unreachable.") from exc
        data = r.json() if r.content else {}
        if r.status_code >= 400:
            message = (data.get("error") or {}).get("message", "")
            raise _ToolkitError(message, r.status_code)
        return data

    def check_password(self, api_key, email, password) -> str:
        try:
            data = self._toolkit("accounts:signInWithPassword", api_key,
                                 {"email": email, "password": password, "returnSecureToken": False})
        except _ToolkitError as exc:
            if exc.message.startswith(("INVALID_PASSWORD", "EMAIL_NOT_FOUND", "INVALID_LOGIN_CREDENTIALS")):
                raise Unauthorized("The username or password is incorrect.", code="invalid_credentials") from exc
            if exc.message.startswith("USER_DISABLED"):
                raise Unauthorized("This account is disabled.", code="account_disabled") from exc
            if exc.message.startswith("TOO_MANY_ATTEMPTS"):
                raise AppError("Too many attempts. Try again later.", code="rate_limited", status_code=429) from exc
            if "PASSWORD_LOGIN_DISABLED" in exc.message or "OPERATION_NOT_ALLOWED" in exc.message:
                raise ProviderError("Email/password sign-in is not enabled for this Firebase project.",
                                    code="password_provider_disabled") from exc
            raise ProviderError("Sign-in failed at Firebase Authentication.") from exc
        return data["localId"]

    def send_password_reset(self, api_key, email):
        try:
            self._toolkit("accounts:sendOobCode", api_key, {"requestType": "PASSWORD_RESET", "email": email})
        except _ToolkitError:
            # Never reveal whether an account exists.
            return

    def email_verification_link(self, email):
        return self.auth.generate_email_verification_link(email)

    def project_auth_config(self, api_key) -> dict:
        """Public auth config for a web API key (validates the key and the project)."""
        emu = os.environ.get("FIREBASE_AUTH_EMULATOR_HOST")
        url = (f"http://{emu}/www.googleapis.com/identitytoolkit/v3/relyingparty/getProjectConfig" if emu
               else "https://www.googleapis.com/identitytoolkit/v3/relyingparty/getProjectConfig")
        try:
            r = httpx.get(url, params={"key": api_key}, timeout=10)
        except httpx.HTTPError as exc:
            raise ProviderError("Firebase Authentication is unreachable.") from exc
        if r.status_code >= 400:
            raise AppError("Firebase rejected this API key.", code="invalid_api_key")
        return r.json()


class _ToolkitError(Exception):
    def __init__(self, message: str, status: int):
        super().__init__(message)
        self.message, self.status = message, status


_identity: Identity | None = None


def get_identity() -> Identity:
    global _identity
    if _identity is None:
        _identity = FirebaseIdentity()
    return _identity


def set_identity(identity: Identity | None) -> None:
    """Tests swap in a fake."""
    global _identity
    _identity = identity
