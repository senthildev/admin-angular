"""Roles: stored in `roles/{roleId}`, seeded from DEFAULT_ROLES at install, cached briefly."""

from __future__ import annotations

import re
import time

from app.core.exceptions import Conflict, Forbidden, NotFound, ValidationFailed
from app.repositories.base import Database, Filter, ListQuery
from app.services.permissions import ALL_PERMISSIONS, DEFAULT_ROLES, SELF_SERVICE, SUPER_ADMIN, validate_permissions

COLLECTION = "roles"
_cache: dict[str, tuple[float, frozenset[str], int]] = {}
_TTL = 30.0


def invalidate() -> None:
    _cache.clear()


def seed(db: Database) -> None:
    repo = db.repo(COLLECTION)
    for role in DEFAULT_ROLES:
        if repo.get(role["id"]) is None:
            repo.create({k: v for k, v in role.items() if k != "id"}, role["id"])
    invalidate()


def role_permissions(db: Database, role_id: str) -> tuple[frozenset[str], int]:
    hit = _cache.get(role_id)
    if hit and time.monotonic() - hit[0] < _TTL:
        return hit[1], hit[2]
    doc = db.repo(COLLECTION).get(role_id or "user")
    if role_id == SUPER_ADMIN:
        # Always the full catalogue, so permissions added after installation reach the Super Admin.
        perms, rank = frozenset(ALL_PERMISSIONS), int((doc or {}).get("rank", 100))
    elif doc is None:
        perms, rank = frozenset(SELF_SERVICE), 0
    else:
        perms, rank = frozenset(doc.get("permissions", [])), int(doc.get("rank", 0))
    _cache[role_id] = (time.monotonic(), perms, rank)
    return perms, rank


def list_roles(db: Database) -> list[dict]:
    roles = db.repo(COLLECTION).scan(limit=200)
    for r in roles:
        r["userCount"] = db.repo("users").count([Filter("role", "==", r["id"])])
    return sorted(roles, key=lambda r: -int(r.get("rank", 0)))


_ID = re.compile(r"^[a-z][a-z0-9_]{1,39}$")


def _guard_escalation(actor_perms: frozenset[str], actor_rank: int, perms: list[str], rank: int) -> None:
    if not set(perms) <= actor_perms:
        raise Forbidden("You can't grant permissions you don't have.", code="privilege_escalation")
    if rank >= actor_rank:
        raise Forbidden("You can only manage roles ranked below your own.", code="privilege_escalation")


def create_role(db: Database, actor, data: dict) -> dict:
    role_id = data["id"]
    if not _ID.match(role_id):
        raise ValidationFailed("Role IDs use lowercase letters, digits and underscores.")
    perms = validate_permissions(data.get("permissions", []))
    rank = int(data.get("rank", 10))
    _guard_escalation(actor.permissions, actor.rank, perms, rank)
    repo = db.repo(COLLECTION)
    if repo.get(role_id):
        raise Conflict("A role with this ID already exists.")
    out = repo.create({"name": data["name"], "description": data.get("description", ""), "permissions": perms,
                       "rank": rank, "system": False, "protected": False}, role_id)
    invalidate()
    return out


def update_role(db: Database, actor, role_id: str, data: dict) -> dict:
    repo = db.repo(COLLECTION)
    current = repo.get(role_id)
    if current is None:
        raise NotFound("Role not found.")
    if role_id == SUPER_ADMIN:
        raise Forbidden("The Super Admin role always has every permission.", code="protected_role")
    rank = int(data.get("rank", current.get("rank", 0)))
    _guard_escalation(actor.permissions, actor.rank, current.get("permissions", []), int(current.get("rank", 0)))
    patch: dict = {}
    if "permissions" in data:
        perms = validate_permissions(data["permissions"])
        _guard_escalation(actor.permissions, actor.rank, perms, rank)
        if current.get("protected") and not set(SELF_SERVICE) <= set(perms):
            raise ValidationFailed("Protected roles keep the self-service permissions.")
        patch["permissions"] = perms
    for key in ("name", "description"):
        if key in data:
            patch[key] = data[key]
    if "rank" in data:
        patch["rank"] = rank
    out = repo.update(role_id, patch)
    invalidate()
    return out


def delete_role(db: Database, actor, role_id: str) -> None:
    repo = db.repo(COLLECTION)
    current = repo.get(role_id)
    if current is None:
        raise NotFound("Role not found.")
    if current.get("system"):
        raise Forbidden("System roles can't be deleted.", code="protected_role")
    _guard_escalation(actor.permissions, actor.rank, current.get("permissions", []), int(current.get("rank", 0)))
    if db.repo("users").count([Filter("role", "==", role_id)]):
        raise Conflict("Move this role's users to another role first.", code="role_in_use")
    repo.delete(role_id)
    invalidate()


def page_roles(db: Database, page: int, size: int):
    return db.repo(COLLECTION).list(ListQuery(order_by="rank", descending=True, page=page, page_size=size))
