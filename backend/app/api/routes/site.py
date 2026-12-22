"""Public, non-sensitive site configuration: branding, theme and footer (for the login page,
the console shell and the product website)."""

from fastapi import APIRouter, Depends, Response

from app.core.deps import db_dep
from app.repositories.base import Database
from app.services import website

router = APIRouter(prefix="/site", tags=["site"])


@router.get("/public")
def public(response: Response, db: Database = Depends(db_dep)) -> dict:
    response.headers["Cache-Control"] = "no-cache"  # revalidate: settings must show right after saving
    return website.public(db)
