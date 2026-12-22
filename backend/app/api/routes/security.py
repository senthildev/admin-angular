"""Password, email/phone verification, optional TOTP 2FA and sessions for the signed-in user."""

from fastapi import APIRouter, Depends
from pydantic import Field

from app.core.deps import db_dep, identity_dep
from app.core.security import Principal, require
from app.integrations.firebase.identity import Identity
from app.repositories.base import Database
from app.schemas.common import ApiModel
from app.services import security as sec
from app.services import website

router = APIRouter(prefix="/security", tags=["security"])
View = Depends(require("security.view"))
Edit = Depends(require("security.edit"))


class PasswordIn(ApiModel):
    currentPassword: str = Field(min_length=1, max_length=128)
    newPassword: str = Field(min_length=12, max_length=128)
    signOutOtherSessions: bool = True


class PhoneIn(ApiModel):
    phone: str = Field(min_length=7, max_length=24)


class CodeIn(ApiModel):
    code: str = Field(min_length=6, max_length=20)


class ReauthCodeIn(ApiModel):
    password: str = Field(min_length=1, max_length=128)
    code: str = Field(min_length=6, max_length=20)


class ReauthIn(ApiModel):
    password: str = Field(min_length=1, max_length=128)


class RevokeOthersIn(ApiModel):
    everywhere: bool = False


@router.get("")
def overview(principal: Principal = View, db: Database = Depends(db_dep), identity: Identity = Depends(identity_dep)) -> dict:
    return sec.overview(db, identity, principal)


@router.post("/password")
def change_password(body: PasswordIn, principal: Principal = Edit, db: Database = Depends(db_dep),
                    identity: Identity = Depends(identity_dep)) -> dict:
    return sec.change_password(db, identity, principal, current=body.currentPassword, new=body.newPassword,
                               sign_out_others=body.signOutOtherSessions)


@router.post("/password/reset-email")
def reset_email(principal: Principal = Edit, db: Database = Depends(db_dep), identity: Identity = Depends(identity_dep)) -> dict:
    sec.send_password_reset(db, identity, principal)
    return {"ok": True, "message": "We've sent a password reset link to your email."}


@router.post("/email/verification")
def send_verification(principal: Principal = Edit, db: Database = Depends(db_dep), identity: Identity = Depends(identity_dep)) -> dict:
    sec.send_email_verification(db, identity, principal)
    return {"ok": True, "message": "Verification email sent. Check your inbox."}


@router.post("/phone/send-otp")
def send_otp(body: PhoneIn, principal: Principal = Edit, db: Database = Depends(db_dep)) -> dict:
    return sec.send_phone_otp(db, principal, body.phone)


@router.post("/phone/verify-otp")
def verify_otp(body: CodeIn, principal: Principal = Edit, db: Database = Depends(db_dep),
               identity: Identity = Depends(identity_dep)) -> dict:
    return sec.verify_phone_otp(db, identity, principal, body.code)


@router.post("/2fa/setup")
def setup_2fa(principal: Principal = Edit, db: Database = Depends(db_dep)) -> dict:
    return sec.setup_2fa(db, principal, website.get(db)["branding"]["name"])


@router.post("/2fa/enable")
def enable_2fa(body: CodeIn, principal: Principal = Edit, db: Database = Depends(db_dep)) -> dict:
    return sec.enable_2fa(db, principal, body.code)


@router.post("/2fa/disable")
def disable_2fa(body: ReauthCodeIn, principal: Principal = Edit, db: Database = Depends(db_dep),
                identity: Identity = Depends(identity_dep)) -> dict:
    return sec.disable_2fa(db, identity, principal, password=body.password, code=body.code)


@router.post("/2fa/recovery-codes")
def recovery_codes(body: ReauthIn, principal: Principal = Edit, db: Database = Depends(db_dep),
                   identity: Identity = Depends(identity_dep)) -> dict:
    return sec.regenerate_recovery_codes(db, identity, principal, password=body.password)


@router.get("/sessions")
def sessions(principal: Principal = View, db: Database = Depends(db_dep)) -> dict:
    return {"items": sec.list_sessions(db, principal)}


@router.delete("/sessions/{session_id}")
def revoke(session_id: str, principal: Principal = Edit, db: Database = Depends(db_dep)) -> dict:
    sec.revoke_session(db, principal, session_id)
    return {"ok": True}


@router.post("/sessions/revoke-others")
def revoke_others(body: RevokeOthersIn, principal: Principal = Edit, db: Database = Depends(db_dep),
                  identity: Identity = Depends(identity_dep)) -> dict:
    return sec.revoke_other_sessions(db, identity, principal, everywhere=body.everywhere)
