"""In-memory fakes for Firebase Authentication and Cloud Storage."""

from __future__ import annotations

import itertools

from app.core.exceptions import Conflict, NotFound, Unauthorized
from app.integrations.firebase.identity import IdentityUser


class FakeIdentity:
    def __init__(self) -> None:
        self.users: dict[str, IdentityUser] = {}
        self.passwords: dict[str, str] = {}
        self.claims: dict[str, dict] = {}
        self.revoked: set[str] = set()
        self.resets: list[str] = []
        self._ids = itertools.count(1)

    # tokens are "token:<uid>"
    def verify_token(self, id_token: str) -> dict:
        if not id_token.startswith("token:"):
            raise Unauthorized("Sign in again to continue.", code="invalid_token")
        uid = id_token.split(":", 1)[1]
        if uid not in self.users or uid in self.revoked:
            raise Unauthorized("Sign in again to continue.", code="invalid_token")
        u = self.users[uid]
        return {"uid": uid, "email": u.email, **self.claims.get(uid, {})}

    def get_user(self, uid):
        if uid not in self.users:
            raise NotFound("User not found.")
        return self.users[uid]

    def get_user_by_email(self, email):
        return next((u for u in self.users.values() if u.email == email.lower()), None)

    def list_users(self, page_token=None, max_results=1000):
        return list(self.users.values())[:max_results], None

    def create_user(self, *, email, password, display_name="", phone=None, email_verified=False):
        if self.get_user_by_email(email):
            raise Conflict("An account with this email already exists.", code="email_exists")
        uid = f"u{next(self._ids)}"
        self.users[uid] = IdentityUser(uid, email.lower(), display_name, phone or "", "", email_verified, False,
                                       ["password"], 1_700_000_000_000, None, {})
        self.passwords[uid] = password
        return self.users[uid]

    def update_user(self, uid, **fields):
        u = self.get_user(uid)
        mapping = {"display_name": "display_name", "email": "email", "phone_number": "phone", "disabled": "disabled",
                   "email_verified": "email_verified", "photo_url": "photo_url"}
        for k, v in fields.items():
            if k == "password":
                self.passwords[uid] = v
            elif k in mapping:
                setattr(u, mapping[k], v)
        return u

    def delete_user(self, uid):
        self.users.pop(uid, None)

    def set_claims(self, uid, claims):
        self.claims[uid] = claims

    def revoke_tokens(self, uid):
        self.revoked.add(uid)

    def create_custom_token(self, uid, claims=None):
        return f"custom:{uid}"

    def check_password(self, api_key, email, password):
        u = self.get_user_by_email(email)
        if not u or self.passwords.get(u.uid) != password:
            raise Unauthorized("The username or password is incorrect.", code="invalid_credentials")
        return u.uid

    def send_password_reset(self, api_key, email):
        self.resets.append(email)

    def email_verification_link(self, email):
        return f"https://example.test/verify?e={email}"

    def project_auth_config(self, api_key):
        return {"projectId": "demo-admin", "allowPasswordUser": True}


class FakeUploader:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def put(self, path, data, mime, token):
        self.objects[path] = data

    def delete(self, path):
        self.objects.pop(path, None)

    def read(self, path):
        return self.objects[path]
