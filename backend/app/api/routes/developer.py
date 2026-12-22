"""API & Integrations: the API reference and API client credentials."""

from __future__ import annotations

import copy

from fastapi import APIRouter, Depends, Request
from fastapi.routing import APIRoute
from pydantic import Field

from app.core.config import get_settings
from app.core.deps import db_dep
from app.core.security import Principal, current_principal, principal_pre_mfa, require
from app.repositories.base import Database
from app.schemas.common import ApiModel
from app.services import api_clients

router = APIRouter(prefix="/developer", tags=["api & integrations"])


class ClientIn(ApiModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field("", max_length=300)
    permissions: list[str] = Field(default_factory=list, max_length=200)


class ClientUpdate(ApiModel):
    name: str | None = Field(None, min_length=1, max_length=80)
    description: str | None = Field(None, max_length=300)
    permissions: list[str] | None = Field(None, max_length=200)
    active: bool | None = None


# -- API reference ------------------------------------------------------------------------------
def _operations(routes):
    """(path_format, methods, dependant) for every schema-visible route. FastAPI keeps included routers
    nested; their flattened effective route contexts carry the full path and dependency tree."""
    for r in routes:
        if isinstance(r, APIRoute):
            if r.include_in_schema:
                yield r.path_format, r.methods or set(), r.dependant
        elif hasattr(r, "effective_route_contexts"):
            ctxs = r.effective_route_contexts
            for c in (ctxs() if callable(ctxs) else ctxs):
                if getattr(c, "include_in_schema", True) and getattr(c, "dependant", None) is not None:
                    yield c.path_format, c.methods or set(), c.dependant


def _auth_info(dependant) -> dict:
    """Walks the route's dependency tree for its sign-in and permission requirements."""
    perms: list[str] = []
    any_of: list[str] = []
    signed_in = people_only = False
    stack = list(dependant.dependencies)
    while stack:
        dep = stack.pop()
        call = dep.call
        if call in (current_principal, principal_pre_mfa):
            signed_in = True
        if call is principal_pre_mfa:
            people_only = True  # completes a person's two-factor sign-in; not for API clients
        perms += list(getattr(call, "required_permissions", ()))
        any_of += list(getattr(call, "any_permissions", ()))
        stack.extend(dep.dependencies)
    signed_in = signed_in or bool(perms or any_of)
    assignable = set(api_clients.assignable_permissions())
    client_ok = signed_in and not people_only and set(perms) <= assignable and (not any_of or bool(set(any_of) & assignable))
    return {"x-auth": "permission" if (perms or any_of) else ("signed-in" if signed_in else "public"),
            "x-permissions": sorted(set(perms)), "x-permissions-any": sorted(set(any_of)),
            "x-api-clients": client_ok}


@router.get("/openapi")
def openapi(request: Request, _: Principal = Depends(require("api.view"))) -> dict:
    """The full OpenAPI 3 document, annotated with each operation's auth requirements
    (`x-auth`, `x-permissions`, `x-permissions-any`, `x-api-clients`). Available in production too."""
    app = request.app
    spec = copy.deepcopy(app.openapi())
    for path, methods, dependant in _operations(app.routes):
        info = _auth_info(dependant)
        for method in methods:
            op = spec.get("paths", {}).get(path, {}).get(method.lower())
            if op is not None:
                op.update(info)
    spec["servers"] = [{"url": "/", "description": "This console's API"}]
    spec.setdefault("info", {})["x-api-prefix"] = get_settings().api_prefix
    return spec


# -- clients ------------------------------------------------------------------------------------
@router.get("/scopes")
def scopes(_: Principal = Depends(require("api.view"))) -> dict:
    """Permissions that can be given to an API client, grouped by module."""
    return {"modules": api_clients.scopes(), "tokenTtlSeconds": int(api_clients.TOKEN_TTL.total_seconds())}


@router.get("/clients")
def list_clients(_: Principal = Depends(require("api.view")), db: Database = Depends(db_dep)) -> dict:
    return {"items": api_clients.list_clients(db)}


@router.post("/clients", status_code=201)
def create_client(body: ClientIn, principal: Principal = Depends(require("api.create")),
                  db: Database = Depends(db_dep)) -> dict:
    """Creates a client. The response holds `clientSecret`, shown this once and never again."""
    return api_clients.create(db, principal, name=body.name, description=body.description, permissions=body.permissions)


@router.patch("/clients/{client_id}")
def update_client(client_id: str, body: ClientUpdate, principal: Principal = Depends(require("api.edit")),
                  db: Database = Depends(db_dep)) -> dict:
    """Rename, change permissions, or activate/deactivate (deactivating ends its tokens at once)."""
    return api_clients.update(db, principal, client_id, body.model_dump(exclude_unset=True))


@router.post("/clients/{client_id}/rotate")
def rotate_secret(client_id: str, principal: Principal = Depends(require("api.edit")),
                  db: Database = Depends(db_dep)) -> dict:
    """Issues a new secret (shown once); the old secret and its tokens stop working immediately."""
    return api_clients.rotate(db, principal, client_id)


@router.delete("/clients/{client_id}")
def delete_client(client_id: str, principal: Principal = Depends(require("api.delete")),
                  db: Database = Depends(db_dep)) -> dict:
    api_clients.delete(db, principal, client_id)
    return {"ok": True}
