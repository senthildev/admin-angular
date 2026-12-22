"""Configuration backups: create, list, download (encrypted), restore and delete."""

from fastapi import APIRouter, Depends, Query, Response
from pydantic import Field

from app.core.deps import db_dep, identity_dep
from app.core.exceptions import ValidationFailed
from app.core.security import Principal, require
from app.integrations.firebase.identity import Identity
from app.repositories.base import Database
from app.schemas.common import ApiModel, page_response
from app.services import audit, backups
from app.services import security as sec

router = APIRouter(prefix="/backups", tags=["backups"])


class BackupIn(ApiModel):
    scope: str = Field("configuration", pattern="^(configuration|application)$")
    include: list[str] = Field(min_length=1, max_length=20)


class RestoreIn(ApiModel):
    password: str = Field(min_length=1, max_length=128)
    confirm: str = Field(max_length=20)


class SettingsIn(ApiModel):
    retentionCount: int = Field(ge=1, le=100)


@router.get("/catalog")
def catalog(principal: Principal = Depends(require("backup_settings.view")), db: Database = Depends(db_dep)) -> dict:
    return {"items": backups.catalog(), "settings": backups.settings(db)}


@router.put("/settings")
def save_settings(body: SettingsIn, principal: Principal = Depends(require("backup_settings.manage_settings")),
                  db: Database = Depends(db_dep)) -> dict:
    return backups.save_settings(db, principal, body.retentionCount)


@router.post("")
def create(body: BackupIn, principal: Principal = Depends(require("backup_settings.create")), db: Database = Depends(db_dep)) -> dict:
    return backups.request_backup(db, principal, scope=body.scope, include=body.include)


@router.get("")
def list_backups(page: int = Query(1, ge=1, le=1000), page_size: int = Query(20, ge=1, le=100),
                 principal: Principal = Depends(require("backup_settings.view")), db: Database = Depends(db_dep)) -> dict:
    return page_response(backups.list_page(db, page, page_size))


@router.get("/{backup_id}")
def get_backup(backup_id: str, principal: Principal = Depends(require("backup_settings.view")), db: Database = Depends(db_dep)) -> dict:
    return backups.get(db, backup_id)


@router.get("/{backup_id}/download")
def download(backup_id: str, principal: Principal = Depends(require("backup_settings.view")), db: Database = Depends(db_dep)) -> Response:
    meta, blob = backups.read_file(db, backup_id)
    audit.record(db, principal, "backup.downloaded", resource_type="backups", resource_id=backup_id,
                 summary="Encrypted backup downloaded")
    return Response(blob, media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{backups.filename(meta)}"',
                             "X-Backup-Sha256": meta["sha256"]})


@router.post("/{backup_id}/restore")
def restore(backup_id: str, body: RestoreIn, principal: Principal = Depends(require("backup_settings.manage_settings")),
            db: Database = Depends(db_dep), identity: Identity = Depends(identity_dep)) -> dict:
    if body.confirm.strip().upper() != "RESTORE":
        raise ValidationFailed("Type RESTORE to confirm.", code="confirmation_required")
    sec.reauthenticate(db, identity, principal, body.password)
    return backups.restore(db, principal, backup_id)


@router.delete("/{backup_id}")
def delete(backup_id: str, principal: Principal = Depends(require("backup_settings.delete")), db: Database = Depends(db_dep)) -> dict:
    backups.delete(db, principal, backup_id)
    return {"ok": True}
