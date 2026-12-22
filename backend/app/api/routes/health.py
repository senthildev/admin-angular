from fastapi import APIRouter, Depends

from app.core.config import get_settings
from app.core.deps import db_dep
from app.repositories.base import Database

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict:
    return {"status": "ok"}


@router.get("/health/ready")
def ready(db: Database = Depends(db_dep)) -> dict:
    s = get_settings()
    db.health()
    return {"status": "ready", "database": s.database_provider, "environment": s.environment}
