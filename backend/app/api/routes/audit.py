from datetime import date

from fastapi import APIRouter, Depends, Query

from app.core.deps import db_dep
from app.core.security import Principal, require
from app.repositories.base import Database
from app.schemas.common import page_response
from app.services import audit_query as svc

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("")
def list_audit(action: str = Query("", max_length=60), actorUid: str = Query("", max_length=128),
               resourceType: str = Query("", max_length=60), resourceId: str = Query("", max_length=200),
               severity: str = Query("", pattern="^(|info|warning|critical)$"), start: date | None = None,
               end: date | None = None, page: int = Query(1, ge=1, le=10000), page_size: int = Query(25, ge=1, le=100),
               db: Database = Depends(db_dep), _: Principal = Depends(require("audit.view"))) -> dict:
    return page_response(svc.list_logs(db, action=action, actor_uid=actorUid, resource_type=resourceType,
                                       resource_id=resourceId, severity=severity, start=start, end=end, page=page,
                                       page_size=page_size))
