from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query

from app.core.deps import db_dep
from app.core.security import Principal, require
from app.repositories.base import Database
from app.services import dashboard as svc

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/summary")
def summary(db: Database = Depends(db_dep), _: Principal = Depends(require("dashboard.view"))) -> dict:
    return svc.summary(db)


@router.get("/charts")
def charts(range: Literal["7d", "30d", "90d", "custom"] = "30d", start: date | None = None, end: date | None = None,
           db: Database = Depends(db_dep), _: Principal = Depends(require("dashboard.view"))) -> dict:
    return svc.charts(db, range, start, end)


@router.get("/recent-users")
def recent_users(limit: int = Query(8, ge=1, le=20), db: Database = Depends(db_dep),
                 principal: Principal = Depends(require("dashboard.view"))) -> dict:
    # Personal data only for people allowed to see users.
    return {"items": svc.recent_users(db, limit) if principal.can("users.view") else []}


@router.get("/upcoming")
def upcoming(limit: int = Query(8, ge=1, le=20), db: Database = Depends(db_dep),
             _: Principal = Depends(require("dashboard.view"))) -> dict:
    return {"items": svc.upcoming(db, limit)}
