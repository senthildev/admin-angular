"""Roles and the permission catalog."""

from fastapi import APIRouter, Depends

from app.core.deps import db_dep
from app.core.exceptions import NotFound
from app.core.security import Principal, require
from app.repositories.base import Database
from app.schemas.users import RoleCreate, RoleUpdate
from app.services import audit
from app.services import roles as svc
from app.services.permissions import ALL_PERMISSIONS, MODULES

router = APIRouter(tags=["roles"])


@router.get("/permissions")
def permissions(_: Principal = Depends(require("roles.view"))) -> dict:
    return {"modules": [{"id": k, "label": v["label"], "actions": v["actions"]} for k, v in MODULES.items()],
            "all": ALL_PERMISSIONS}


@router.get("/roles")
def list_roles(db: Database = Depends(db_dep), principal: Principal = Depends(require("roles.view"))) -> dict:
    roles = svc.list_roles(db)
    for r in roles:
        # Can the caller edit this role (protected, ranked at/above them, or holding permissions they lack)?
        r["editable"] = (r["id"] != "super_admin" and (principal.role == "super_admin" or (
            int(r.get("rank", 0)) < principal.rank and set(r.get("permissions", [])) <= principal.permissions)))
    return {"items": roles, "yourRank": principal.rank}


@router.get("/roles/{role_id}")
def get_role(role_id: str, db: Database = Depends(db_dep), _: Principal = Depends(require("roles.view"))) -> dict:
    role = db.repo("roles").get(role_id)
    if not role:
        raise NotFound("Role not found.")
    return role


@router.post("/roles", status_code=201)
def create_role(body: RoleCreate, db: Database = Depends(db_dep), principal: Principal = Depends(require("roles.create"))) -> dict:
    out = svc.create_role(db, principal, body.model_dump())
    audit.record(db, principal, "roles.create", resource_type="roles", resource_id=out["id"], summary=f"Created role {body.name}",
                 metadata={"permissions": len(out.get("permissions", []))})
    return out


@router.patch("/roles/{role_id}")
def update_role(role_id: str, body: RoleUpdate, db: Database = Depends(db_dep),
                principal: Principal = Depends(require("roles.edit"))) -> dict:
    out = svc.update_role(db, principal, role_id, body.model_dump(exclude_none=True))
    audit.record(db, principal, "roles.update", resource_type="roles", resource_id=role_id, severity="warning",
                 summary=f"Updated role {role_id}", metadata={"fields": sorted(body.model_dump(exclude_none=True))})
    return out


@router.delete("/roles/{role_id}")
def delete_role(role_id: str, db: Database = Depends(db_dep), principal: Principal = Depends(require("roles.delete"))) -> dict:
    svc.delete_role(db, principal, role_id)
    audit.record(db, principal, "roles.delete", resource_type="roles", resource_id=role_id, severity="warning",
                 summary=f"Deleted role {role_id}")
    return {"ok": True}
