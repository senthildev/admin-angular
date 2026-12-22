from fastapi import APIRouter, Depends, Query

from app.core.deps import db_dep
from app.core.security import Principal, current_principal
from app.repositories.base import Database
from app.services import notifications_query as svc

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("")
def list_notifications(page: int = Query(1, ge=1, le=100), page_size: int = Query(20, ge=1, le=50),
                       unread: bool = False, db: Database = Depends(db_dep),
                       principal: Principal = Depends(current_principal)) -> dict:
    return svc.page(db, principal, page, page_size, unread_only=unread)


@router.get("/unread-count")
def unread_count(db: Database = Depends(db_dep), principal: Principal = Depends(current_principal)) -> dict:
    return {"count": svc.unread_count(db, principal)}


@router.post("/read-all")
def read_all(db: Database = Depends(db_dep), principal: Principal = Depends(current_principal)) -> dict:
    return {"ok": True, "updated": svc.mark_all_read(db, principal)}


@router.post("/{notification_id}/read")
def read(notification_id: str, db: Database = Depends(db_dep), principal: Principal = Depends(current_principal)) -> dict:
    svc.mark_read(db, principal, notification_id)
    return {"ok": True}
