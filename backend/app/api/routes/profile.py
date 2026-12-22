"""The signed-in user's own profile (any console user; self-service permissions)."""

from typing import Literal

from fastapi import APIRouter, Depends, File, Request, UploadFile
from pydantic import EmailStr, Field

from app.core.deps import db_dep, identity_dep
from app.core.security import Principal, require
from app.integrations.firebase.identity import Identity
from app.repositories.base import Database
from app.schemas.common import ApiModel
from app.services import profile as profile_service
from app.services import storage

router = APIRouter(prefix="/profile", tags=["profile"])


class ProfileIn(ApiModel):
    displayName: str | None = Field(None, min_length=1, max_length=100)
    username: str | None = Field(None, min_length=1, max_length=50)
    phone: str | None = Field(None, max_length=24)
    address: str | None = Field(None, max_length=300)
    state: str | None = Field(None, max_length=100)
    postalCode: str | None = Field(None, max_length=12)
    country: str | None = Field(None, max_length=100)
    language: str | None = Field(None, max_length=10)
    timezone: str | None = Field(None, max_length=60)


class PreferencesIn(ApiModel):
    theme: Literal["light", "dark", "system"] | None = None


class EmailChangeIn(ApiModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class EmailConfirmIn(ApiModel):
    token: str = Field(min_length=20, max_length=200)


class DeactivateIn(ApiModel):
    password: str = Field(min_length=1, max_length=128)
    confirm: str = Field(max_length=20)


@router.get("")
def get_profile(principal: Principal = Depends(require("profile.view")), db: Database = Depends(db_dep)) -> dict:
    return profile_service.get(db, principal)


@router.patch("")
def update_profile(body: ProfileIn, principal: Principal = Depends(require("profile.edit")),
                   db: Database = Depends(db_dep), identity: Identity = Depends(identity_dep)) -> dict:
    return profile_service.update(db, identity, principal, body.model_dump(exclude_unset=True))


@router.patch("/preferences")
def update_preferences(body: PreferencesIn, principal: Principal = Depends(require("profile.view")),
                       db: Database = Depends(db_dep)) -> dict:
    # A personal override only: the site-wide default theme lives in Website Settings.
    return profile_service.set_preferences(db, principal, body.theme)


@router.post("/photo")
async def upload_photo(file: UploadFile = File(...), principal: Principal = Depends(require("profile.edit")),
                       db: Database = Depends(db_dep), identity: Identity = Depends(identity_dep)) -> dict:
    asset = await storage.save_upload(db, file, kind="avatar", uploaded_by=principal.uid, public=True,
                                      related=f"users/{principal.uid}")
    return profile_service.set_photo(db, identity, principal, asset["url"])


@router.delete("/photo")
def delete_photo(principal: Principal = Depends(require("profile.edit")), db: Database = Depends(db_dep),
                 identity: Identity = Depends(identity_dep)) -> dict:
    return profile_service.remove_photo(db, identity, principal)


@router.post("/email")
def change_email(body: EmailChangeIn, request: Request, principal: Principal = Depends(require("profile.edit")),
                 db: Database = Depends(db_dep), identity: Identity = Depends(identity_dep)) -> dict:
    origin = request.headers.get("origin") or str(request.base_url).rstrip("/")
    return profile_service.request_email_change(db, identity, principal, new_email=str(body.email),
                                                password=body.password, console_url=f"{origin}/admin")


@router.post("/email/confirm")
def confirm_email(body: EmailConfirmIn, principal: Principal = Depends(require("profile.view")),
                  db: Database = Depends(db_dep), identity: Identity = Depends(identity_dep)) -> dict:
    return profile_service.confirm_email_change(db, identity, principal, body.token)


@router.post("/deactivate")
def deactivate(body: DeactivateIn, principal: Principal = Depends(require("profile.edit")),
               db: Database = Depends(db_dep), identity: Identity = Depends(identity_dep)) -> dict:
    return profile_service.deactivate(db, identity, principal, password=body.password, confirm=body.confirm)
