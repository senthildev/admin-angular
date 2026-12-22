"""Website analytics reports (GA4 Data API via the backend)."""

from fastapi import APIRouter, Depends, Query

from app.core.deps import db_dep
from app.core.security import Principal, require_any
from app.repositories.base import Database
from app.services import analytics

router = APIRouter(prefix="/analytics", tags=["analytics"])
Viewer = Depends(require_any("website_settings.view", "dashboard.view"))


def _range(range: str = Query("30d", pattern="^(7d|30d|90d|custom)$"), start: str = Query("", max_length=10),
           end: str = Query("", max_length=10)):
    return analytics.parse_range("30d" if range == "custom" and not start else range,
                                 start if range == "custom" else "", end if range == "custom" else "")


@router.get("/status")
def status(principal: Principal = Viewer, db: Database = Depends(db_dep)) -> dict:
    return analytics.status(db)


@router.get("/overview")
def overview(dates=Depends(_range), refresh: bool = False, principal: Principal = Viewer, db: Database = Depends(db_dep)) -> dict:
    return analytics.report_overview(db, *dates, refresh=refresh)


@router.get("/pages")
def pages(dates=Depends(_range), refresh: bool = False, principal: Principal = Viewer, db: Database = Depends(db_dep)) -> dict:
    return analytics.report_pages(db, *dates, refresh=refresh)


@router.get("/traffic")
def traffic(dates=Depends(_range), refresh: bool = False, principal: Principal = Viewer, db: Database = Depends(db_dep)) -> dict:
    return analytics.report_traffic(db, *dates, refresh=refresh)


@router.get("/devices")
def devices(dates=Depends(_range), refresh: bool = False, principal: Principal = Viewer, db: Database = Depends(db_dep)) -> dict:
    return analytics.report_devices(db, *dates, refresh=refresh)


@router.get("/geo")
def geo(dates=Depends(_range), refresh: bool = False, principal: Principal = Viewer, db: Database = Depends(db_dep)) -> dict:
    return analytics.report_geo(db, *dates, refresh=refresh)
