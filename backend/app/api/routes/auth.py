from fastapi import APIRouter, Depends, Request
from pydantic import Field

from app.core.deps import db_dep, identity_dep
from app.core.exceptions import Unauthorized
from app.core.security import Principal, client_ip, current_principal, principal_pre_mfa
from app.integrations.firebase.identity import Identity
from app.repositories.base import Database
from app.schemas.common import ApiModel
from app.services import audit, features, mfa, sessions
from app.services import auth as auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginIn(ApiModel):
    identifier: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=1, max_length=128)


class ResetIn(ApiModel):
    identifier: str = Field(min_length=3, max_length=200)


class MfaIn(ApiModel):
    code: str = Field(min_length=6, max_length=20)


@router.post("/login")
def login(body: LoginIn, request: Request, db: Database = Depends(db_dep), identity: Identity = Depends(identity_dep)) -> dict:
    return auth_service.login(db, identity, identifier=body.identifier, password=body.password,
                              ip=client_ip(request), user_agent=request.headers.get("user-agent", ""))


@router.post("/password-reset")
def password_reset(body: ResetIn, request: Request, db: Database = Depends(db_dep),
                   identity: Identity = Depends(identity_dep)) -> dict:
    auth_service.request_password_reset(db, identity, identifier=body.identifier, ip=client_ip(request))
    return {"ok": True, "message": "If that account exists, we've sent a password reset email."}


@router.post("/mfa/verify")
def verify_mfa(body: MfaIn, request: Request, principal: Principal = Depends(principal_pre_mfa),
               db: Database = Depends(db_dep)) -> dict:
    sid = request.headers.get("x-session-id")
    if not sid or not principal.session_id:
        raise Unauthorized("Sign in again to continue.", code="session_ended")
    from datetime import timedelta

    from app.services import rate_limit
    rate_limit.db_limit(db, f"mfa:{principal.uid}", limit=8, window=timedelta(minutes=10))
    if not mfa.verify(db, principal.uid, body.code):
        audit.record(db, principal, "auth.mfa_failed", resource_type="auth", resource_id=principal.uid,
                     severity="warning", summary="Wrong two-factor code")
        raise Unauthorized("That code is not correct.", code="invalid_mfa_code")
    db.repo("sessions").update(sid, {"mfaVerified": True})
    return {"ok": True}


@router.post("/logout")
def logout(principal: Principal = Depends(principal_pre_mfa), db: Database = Depends(db_dep)) -> dict:
    if principal.session_id:
        sessions.revoke(db, principal.session_id)
    audit.record(db, principal, "auth.logout", resource_type="auth", resource_id=principal.uid, summary="Signed out")
    return {"ok": True}


@router.get("/me")
def me(principal: Principal = Depends(current_principal), db: Database = Depends(db_dep)) -> dict:
    user = db.repo("users").get(principal.uid) or {}
    return {
        "uid": principal.uid, "email": principal.email, "displayName": user.get("displayName", ""),
        "username": user.get("username", ""), "photoURL": user.get("photoURL", ""), "role": principal.role,
        "permissions": sorted(principal.permissions), "mfaEnabled": principal.mfa_enabled,
        "sessionId": principal.session_id, "preferences": user.get("preferences", {}),
        # Console modules switched on in Feature Settings (side menu and route guards).
        "features": features.enabled(db),
    }
