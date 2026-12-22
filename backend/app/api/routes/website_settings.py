"""Website settings: branding, theme (system default), analytics, general and footer."""

from typing import Literal

from fastapi import APIRouter, Depends, File, Form, UploadFile

from app.core.deps import db_dep
from app.core.exceptions import Forbidden
from app.core.security import Principal, require
from app.repositories.base import Database
from app.schemas.settings import WebsiteSettings
from app.services import audit, storage, website
from app.services.themes import PRESETS, preset_theme

router = APIRouter(prefix="/settings/website", tags=["website settings"])


@router.get("")
def get_settings(principal: Principal = Depends(require("website_settings.view")), db: Database = Depends(db_dep)) -> dict:
    return website.get(db)


@router.put("")
def save_settings(body: WebsiteSettings, principal: Principal = Depends(require("website_settings.edit")),
                  db: Database = Depends(db_dep)) -> dict:
    current = website.get(db)
    incoming = body.model_dump(mode="json")
    # The system-wide theme and analytics wiring affect every user: they need Manage Settings.
    for section in ("theme", "analytics"):
        if incoming[section] != current.get(section) and not principal.can("website_settings.manage_settings"):
            raise Forbidden(f"Changing the {section} needs the Manage Settings permission.",
                            details={"missing": ["website_settings.manage_settings"]})
    changed = [k for k in incoming if incoming[k] != current.get(k)]
    out = website.save(db, body)
    audit.record(db, principal, "settings.website_updated", resource_type="settings", resource_id="website",
                 summary="Website settings updated", metadata={"sections": changed})
    return out


@router.get("/presets")
def presets(principal: Principal = Depends(require("website_settings.view"))) -> dict:
    return {"presets": {name: preset_theme(name) for name in PRESETS}}


@router.post("/assets")
async def upload_asset(slot: Literal["logo", "compactLogo", "favicon"] = Form(...), file: UploadFile = File(...),
                       principal: Principal = Depends(require("website_settings.edit")),
                       db: Database = Depends(db_dep)) -> dict:
    asset = await storage.save_upload(db, file, kind="branding", uploaded_by=principal.uid, public=True,
                                      related=f"branding/{slot}")
    audit.record(db, principal, "settings.branding_asset_uploaded", resource_type="settings", resource_id=asset["id"],
                 summary=f"Uploaded {slot}")
    return {"slot": slot, "url": asset["url"], "assetId": asset["id"]}
