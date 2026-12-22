"""First-run installation endpoints (public until the console is installed, then inert)."""

from fastapi import APIRouter, Depends, File, Form, Header, Request, UploadFile
from pydantic import EmailStr, Field

from app.core.deps import db_dep, identity_dep
from app.core.security import client_ip
from app.integrations.firebase.identity import Identity
from app.repositories.base import Database
from app.schemas.common import ApiModel
from app.services import audit, install, rate_limit, storage

router = APIRouter(prefix="/install", tags=["install"])


class VerifyConfigIn(ApiModel):
    config: dict


class ClaimIn(ApiModel):
    method: str = Field(pattern="^(google|setup_code)$")
    code: str = Field("", max_length=200)
    googleAccessToken: str = Field("", max_length=4000)


class AdminIn(ApiModel):
    installToken: str = Field(max_length=200)
    email: EmailStr
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=12, max_length=128)
    displayName: str = Field(min_length=1, max_length=100)


class BrandingIn(ApiModel):
    installToken: str = Field(max_length=200)
    name: str = Field(min_length=1, max_length=80)
    logoUrl: str = Field("", max_length=1000)
    supportEmail: EmailStr | str = Field("", max_length=200)
    supportPhone: str = Field("", max_length=40)


class TokenIn(ApiModel):
    installToken: str = Field(max_length=200)


def _limit(db: Database, request: Request, what: str, n: int = 30) -> None:
    from datetime import timedelta
    rate_limit.db_limit(db, f"install-{what}:{client_ip(request)}", limit=n, window=timedelta(minutes=10))


@router.get("/status")
def status(db: Database = Depends(db_dep)) -> dict:
    return install.status(db)


@router.post("/verify-config")
def verify_config(body: VerifyConfigIn, request: Request, db: Database = Depends(db_dep),
                  identity: Identity = Depends(identity_dep)) -> dict:
    _limit(db, request, "verify")
    return install.verify_config(db, identity, body.config)


@router.post("/claim")
def claim(body: ClaimIn, request: Request, authorization: str | None = Header(default=None),
          db: Database = Depends(db_dep), identity: Identity = Depends(identity_dep)) -> dict:
    _limit(db, request, "claim", 10)
    token = authorization[7:] if authorization and authorization.lower().startswith("bearer ") else ""
    out = install.claim(db, identity, method=body.method, code=body.code, id_token=token,
                        access_token=body.googleAccessToken)
    audit.record(db, None, "install.claim", resource_type="install", summary=f"Installation claimed ({body.method})",
                 ip=client_ip(request), user_agent=request.headers.get("user-agent", ""))
    return out


@router.post("/admin")
def create_admin(body: AdminIn, request: Request, db: Database = Depends(db_dep),
                 identity: Identity = Depends(identity_dep)) -> dict:
    out = install.create_admin(db, identity, token=body.installToken, email=str(body.email), username=body.username,
                               password=body.password, display_name=body.displayName)
    audit.record(db, None, "install.admin_created", resource_type="users", resource_id=out["uid"],
                 summary="Default super admin created", ip=client_ip(request))
    return out


@router.post("/logo")
async def upload_logo(request: Request, installToken: str = Form(max_length=200), file: UploadFile = File(...),
                      db: Database = Depends(db_dep)) -> dict:
    install._require_token(db, installToken)
    asset = await storage.save_upload(db, file, kind="branding", uploaded_by="installer", public=True)
    return {"url": asset["url"], "assetId": asset["id"]}


@router.post("/branding")
def branding(body: BrandingIn, db: Database = Depends(db_dep)) -> dict:
    return install.save_branding(db, token=body.installToken, name=body.name, logo_url=body.logoUrl,
                                 support_email=str(body.supportEmail), support_phone=body.supportPhone)


@router.post("/complete")
def complete(body: TokenIn, request: Request, db: Database = Depends(db_dep)) -> dict:
    out = install.complete(db, token=body.installToken)
    audit.record(db, None, "install.complete", resource_type="install", summary="Installation completed",
                 ip=client_ip(request))
    return out
