"""Feature settings: switch console modules on or off."""

from fastapi import APIRouter, Depends
from pydantic import Field

from app.core.deps import db_dep
from app.core.security import Principal, require
from app.repositories.base import Database
from app.schemas.common import ApiModel
from app.services import features

router = APIRouter(prefix="/settings/features", tags=["feature settings"])


class FeaturesIn(ApiModel):
    #: Module id → on/off. Unknown ids are ignored; omitted modules keep their state.
    enabled: dict[str, bool] = Field(max_length=50)


@router.get("")
def get_features(_: Principal = Depends(require("features.view")), db: Database = Depends(db_dep)) -> dict:
    """Every switchable module with its label, description and on/off state."""
    return features.listing(db)


@router.put("")
def save_features(body: FeaturesIn, principal: Principal = Depends(require("features.manage_settings")),
                  db: Database = Depends(db_dep)) -> dict:
    """Switch modules on or off. A switched-off module is hidden from every console user's side menu."""
    return features.save(db, principal, body.enabled)
