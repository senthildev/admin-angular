"""File uploads (Cloud Storage) with metadata in `assets`."""

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import Response

from app.core.deps import db_dep
from app.core.security import Principal, current_principal, require
from app.repositories.base import Database
from app.services import assets, audit, storage

router = APIRouter(prefix="/assets", tags=["assets"])


@router.post("")
async def upload(
    file: UploadFile = File(...),
    kind: str = Form(max_length=20),
    related: str = Form("", max_length=200),
    principal: Principal = Depends(current_principal),
    db: Database = Depends(db_dep),
) -> dict:
    assets.check_upload(principal, kind)
    asset = await storage.save_upload(
        db, file, kind=kind, uploaded_by=principal.uid, public=kind in assets.PUBLIC_KINDS, related=related
    )
    audit.record(
        db,
        principal,
        "asset.upload",
        resource_type="assets",
        resource_id=asset["id"],
        summary=f"Uploaded {kind} file",
        metadata={"kind": kind, "size": asset["size"], "mime": asset["mimeType"]},
    )
    return assets.public_view(asset)


@router.get("")
def list_assets(
    related: str = "", principal: Principal = Depends(current_principal), db: Database = Depends(db_dep)
) -> dict:
    return {"items": assets.list_for(db, principal, related[:200])}


@router.post("/cleanup")
def cleanup(
    principal: Principal = Depends(require("website_settings.manage_settings")),
    db: Database = Depends(db_dep),
) -> dict:
    removed = assets.cleanup_orphans(db)
    audit.record(
        db, principal, "asset.cleanup", resource_type="assets", summary=f"Removed {removed} orphaned files"
    )
    return {"removed": removed}


@router.get("/{asset_id}")
def get_asset(
    asset_id: str, principal: Principal = Depends(current_principal), db: Database = Depends(db_dep)
) -> dict:
    return assets.public_view(assets.get(db, principal, asset_id))


@router.get("/{asset_id}/content")
def content(
    asset_id: str, principal: Principal = Depends(current_principal), db: Database = Depends(db_dep)
) -> Response:
    asset = assets.get(db, principal, asset_id)
    data = storage.uploader.read(asset["path"])
    name = (asset.get("originalName") or f"file.{asset['path'].rsplit('.', 1)[-1]}").replace('"', "")
    return Response(
        data,
        media_type=asset["mimeType"],
        headers={
            "Content-Disposition": f'inline; filename="{name}"',
            "Cache-Control": "private, max-age=0",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/{asset_id}")
def delete_asset(
    asset_id: str, principal: Principal = Depends(current_principal), db: Database = Depends(db_dep)
) -> dict:
    asset = assets.delete(db, principal, asset_id)
    audit.record(
        db,
        principal,
        "asset.delete",
        resource_type="assets",
        resource_id=asset_id,
        summary=f"Deleted {asset.get('kind')} file",
    )
    return {"ok": True}
