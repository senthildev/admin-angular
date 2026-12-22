"""Authentication and authorization dependencies.

Every request: verify the Firebase ID token (Admin SDK, revocation checked) → load the user's
`users/{uid}` record → reject inactive accounts → resolve effective permissions from the
role stored in the database (custom claims are a hint for the UI only) → if the user has
two-factor authentication on, require a console session whose second factor was verified.

API clients (mobile and partner apps) instead send an access token from `POST /oauth/token`
(prefix `asat_`); they act with exactly the permissions their client was given.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from fastapi import Depends, Header, Request

from app.core.concurrency import gather
from app.core.deps import db_dep, identity_dep
from app.core.exceptions import Forbidden, Unauthorized
from app.integrations.firebase.identity import Identity
from app.repositories.base import Database
from app.services import roles as roles_service
from app.services import sessions as sessions_service


@dataclass
class Principal:
    uid: str
    email: str
    name: str
    role: str
    rank: int
    permissions: frozenset[str]
    session_id: str | None = None
    mfa_enabled: bool = False
    ip: str = ""
    user_agent: str = ""
    claims: dict = field(default_factory=dict)

    def can(self, permission: str) -> bool:
        return permission in self.permissions


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    return (fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else ""))[:64]


def _bearer(authorization: str | None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise Unauthorized("Sign in to continue.")
    return authorization[7:].strip()


def resolve_principal(db: Database, identity: Identity, token: str, *, session_id: str | None,
                      ip: str = "", user_agent: str = "", require_session_mfa: bool = True) -> Principal:
    claims = identity.verify_token(token)
    uid = claims["uid"]
    # Independent reads, fetched together instead of one after another.
    user, security, session = gather(
        lambda: db.repo("users").get(uid) or {},
        lambda: db.repo("userSecurity").get(uid) or {},
        lambda: sessions_service.get_valid(db, session_id, uid) if session_id else None,
    )
    status = user.get("status", "active")
    if status in ("inactive", "suspended", "deleted"):
        raise Forbidden("This account is deactivated.", code="account_inactive")
    role = user.get("role") or "user"
    perms, rank = roles_service.role_permissions(db, role)
    mfa_enabled = bool(security.get("totpEnabled"))
    if session_id and session is None:
        raise Unauthorized("This session has ended. Sign in again.", code="session_ended")
    if mfa_enabled and require_session_mfa and not (session and session.get("mfaVerified")):
        raise Unauthorized("Two-factor verification is required.", code="mfa_required")
    return Principal(uid=uid, email=claims.get("email") or user.get("email", ""), name=user.get("displayName", ""),
                     role=role, rank=rank, permissions=perms, session_id=session_id if session else None,
                     mfa_enabled=mfa_enabled, ip=ip, user_agent=user_agent, claims=claims)


def client_principal(db: Database, token: str, *, ip: str = "", user_agent: str = "") -> Principal:
    """An API client acting through an access token: only its own permissions, no console session."""
    from app.services import api_clients

    client = api_clients.resolve(db, token)
    return Principal(uid=f"client:{client['id']}", email="", name=client.get("name", "API client"),
                     role=api_clients.CLIENT_ROLE, rank=api_clients.CLIENT_RANK,
                     permissions=frozenset(client.get("permissions") or []), ip=ip, user_agent=user_agent,
                     claims={"clientId": client["id"]})


def current_principal(request: Request, authorization: str | None = Header(default=None),
                      x_session_id: str | None = Header(default=None), db: Database = Depends(db_dep),
                      identity: Identity = Depends(identity_dep)) -> Principal:
    token = _bearer(authorization)
    if token.startswith("asat_"):
        principal = client_principal(db, token, ip=client_ip(request), user_agent=request.headers.get("user-agent", ""))
    else:
        principal = resolve_principal(db, identity, token, session_id=x_session_id,
                                      ip=client_ip(request), user_agent=request.headers.get("user-agent", ""))
    request.state.uid = principal.uid
    return principal


def principal_pre_mfa(request: Request, authorization: str | None = Header(default=None),
                      x_session_id: str | None = Header(default=None), db: Database = Depends(db_dep),
                      identity: Identity = Depends(identity_dep)) -> Principal:
    """For the endpoints that complete the second factor itself."""
    return resolve_principal(db, identity, _bearer(authorization), session_id=x_session_id,
                             ip=client_ip(request), user_agent=request.headers.get("user-agent", ""),
                             require_session_mfa=False)


def require(*permissions: str):
    """Dependency factory: the caller must hold every listed permission."""

    def check(principal: Principal = Depends(current_principal)) -> Principal:
        missing = [p for p in permissions if not principal.can(p)]
        if missing:
            raise Forbidden("You don't have permission to do that.", details={"missing": missing})
        return principal

    check.required_permissions = permissions  # read by the API reference (x-permissions)
    return check


def require_any(*permissions: str):
    def check(principal: Principal = Depends(current_principal)) -> Principal:
        if not any(principal.can(p) for p in permissions):
            raise Forbidden("You don't have permission to do that.", details={"anyOf": list(permissions)})
        return principal

    check.any_permissions = permissions  # read by the API reference (x-permissions)
    return check
