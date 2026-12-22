"""User administration endpoints."""

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse

from app.core.deps import db_dep, identity_dep
from app.core.security import Principal, require
from app.integrations.firebase.identity import Identity
from app.repositories.base import Database
from app.schemas.common import page_response
from app.schemas.users import BulkIn, NotifyIn, RoleAssignIn, StatusIn, UserCreate, UserUpdate
from app.services import audit
from app.services import users_admin as svc
from app.services.notifications import notify

router = APIRouter(prefix="/users", tags=["users"])

GenderQ = Literal["male", "female", "non_binary", "other", "prefer_not_to_say"] | None
StatusQ = Literal["active", "inactive", "suspended", "deleted"] | None


def _filters(q: str = Query("", max_length=100), role: str = Query("", max_length=40), status: StatusQ = None,
             email_verified: bool | None = Query(None, alias="emailVerified"),
             phone_verified: bool | None = Query(None, alias="phoneVerified"), gender: GenderQ = None,
             registered_from: date | None = Query(None, alias="registeredFrom"),
             registered_to: date | None = Query(None, alias="registeredTo")):
    return svc.build_filters(q=q, role=role, status=status or "", email_verified=email_verified,
                             phone_verified=phone_verified, gender=gender or "", registered_from=registered_from,
                             registered_to=registered_to)


@router.get("")
def list_users(filters=Depends(_filters), sort: str = Query("registeredAt", max_length=30),
               direction: Literal["asc", "desc"] = "desc", page: int = Query(1, ge=1, le=10000),
               page_size: int = Query(20, ge=1, le=100), db: Database = Depends(db_dep),
               _: Principal = Depends(require("users.view"))) -> dict:
    return page_response(svc.list_users(db, filters, sort=sort, descending=direction == "desc", page=page,
                                        page_size=page_size))


@router.get("/summary")
def summary(db: Database = Depends(db_dep), _: Principal = Depends(require("users.view"))) -> dict:
    return svc.summary(db)


@router.get("/export")
def export(filters=Depends(_filters), db: Database = Depends(db_dep),
           principal: Principal = Depends(require("users.export"))) -> StreamingResponse:
    audit.record(db, principal, "users.export", resource_type="users", summary="Exported users (CSV)", severity="warning")
    return StreamingResponse(svc.export_csv(db, filters), media_type="text/csv",
                             headers={"Content-Disposition": 'attachment; filename="users.csv"'})


@router.post("/sync")
def sync(page_token: str | None = Query(None, alias="pageToken", max_length=500), db: Database = Depends(db_dep),
         identity: Identity = Depends(identity_dep), principal: Principal = Depends(require("users.edit"))) -> dict:
    return svc.sync_from_auth(db, identity, principal, page_token=page_token)


@router.post("", status_code=201)
def create(body: UserCreate, db: Database = Depends(db_dep), identity: Identity = Depends(identity_dep),
           principal: Principal = Depends(require("users.create"))) -> dict:
    return svc.create_user(db, identity, principal, body)


@router.post("/bulk")
def bulk(body: BulkIn, db: Database = Depends(db_dep), identity: Identity = Depends(identity_dep),
         principal: Principal = Depends(require("users.edit"))) -> dict:
    if body.action == "delete" and not principal.can("users.delete"):
        from app.core.exceptions import Forbidden
        raise Forbidden("You don't have permission to delete users.")
    return svc.bulk(db, identity, principal, body.action, body.ids, body.role)


@router.get("/{uid}")
def get_user(uid: str, db: Database = Depends(db_dep), identity: Identity = Depends(identity_dep),
             _: Principal = Depends(require("users.view"))) -> dict:
    return svc.detail(db, identity, uid)


@router.patch("/{uid}")
def update(uid: str, body: UserUpdate, db: Database = Depends(db_dep), identity: Identity = Depends(identity_dep),
           principal: Principal = Depends(require("users.edit"))) -> dict:
    return svc.update_user(db, identity, principal, uid, body)


@router.post("/{uid}/status")
def set_status(uid: str, body: StatusIn, db: Database = Depends(db_dep), identity: Identity = Depends(identity_dep),
               principal: Principal = Depends(require("users.edit"))) -> dict:
    return svc.set_status(db, identity, principal, uid, body.status)


@router.post("/{uid}/role")
def assign_role(uid: str, body: RoleAssignIn, db: Database = Depends(db_dep), identity: Identity = Depends(identity_dep),
                principal: Principal = Depends(require("users.edit", "roles.view"))) -> dict:
    return svc.assign_role(db, identity, principal, uid, body.role)


@router.post("/{uid}/notify")
def send_notification(uid: str, body: NotifyIn, db: Database = Depends(db_dep),
                      principal: Principal = Depends(require("users.edit"))) -> dict:
    svc.get_user(db, uid)
    n = notify(db, title=body.title, body=body.body, type="system", uid=uid)
    audit.record(db, principal, "users.notify", resource_type="users", resource_id=uid, summary=f"Sent notification: {body.title}")
    return {"ok": True, "id": n["id"]}


@router.delete("/{uid}")
def delete(uid: str, db: Database = Depends(db_dep), identity: Identity = Depends(identity_dep),
           principal: Principal = Depends(require("users.delete"))) -> dict:
    svc.delete_user(db, identity, principal, uid)
    return {"ok": True}
