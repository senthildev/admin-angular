"""User administration: list/filter, create, edit, status, roles, delete, bulk actions, export
and syncing existing Firebase Auth accounts.

Identity (email, phone, password, disabled, verification) is owned by Firebase Authentication;
`users/{uid}` holds the console's fields, merged so the mobile app's own fields survive.
"""

from __future__ import annotations

import csv
import io
import re
import secrets as pysecrets
from collections.abc import Iterator
from datetime import UTC, date, datetime, time, timedelta

from app.core.exceptions import Conflict, Forbidden, NotFound, ValidationFailed
from app.core.security import Principal
from app.integrations.firebase.identity import Identity, IdentityUser
from app.repositories.base import Database, Filter, ListQuery, Page, now
from app.schemas.users import UserCreate, UserUpdate
from app.services import audit, sessions
from app.services import roles as roles_service
from app.services.notifications import notify
from app.services.permissions import SUPER_ADMIN
from app.services.users import ADMIN_FIELDS, search_term, search_tokens

COLLECTION = "users"
SORTS = {"registeredAt", "displayName", "lastLoginAt", "email", "role", "status"}
PII_FIELDS = ("displayName", "username", "email", "phone", "photoURL", "address", "state", "postalCode", "country",
              "gender", "searchTokens")

#: Fields returned to the console (the mobile app's own fields are not exposed here).
PUBLIC_FIELDS = ("id", "displayName", "username", "email", "phone", "gender", "photoURL", "role", "status",
                 "emailVerified", "phoneVerified", "registeredAt", "lastLoginAt", "createdAt", "updatedAt",
                 "address", "state", "postalCode", "country", "language", "timezone", "source", "deactivatedAt")


def view(doc: dict) -> dict:
    out = {k: doc.get(k) for k in PUBLIC_FIELDS}
    out["role"] = out["role"] or "user"
    out["status"] = out["status"] or "active"
    out["registeredAt"] = out["registeredAt"] or doc.get("createdAt")
    out["emailVerified"] = bool(out["emailVerified"])
    out["phoneVerified"] = bool(out["phoneVerified"])
    for k in ("displayName", "username", "email", "phone", "gender", "photoURL"):
        out[k] = out[k] or ""
    return out


def _tokens(doc: dict) -> list[str]:
    return search_tokens(doc.get("displayName", ""), doc.get("email", ""), doc.get("username", ""),
                         re.sub(r"\D", "", doc.get("phone", "") or ""))


def _day_start(d: date) -> datetime:
    return datetime.combine(d, time.min, tzinfo=UTC)


# -- query ------------------------------------------------------------------------------------
def build_filters(*, q: str = "", role: str = "", status: str = "", email_verified: bool | None = None,
                  phone_verified: bool | None = None, gender: str = "", registered_from: date | None = None,
                  registered_to: date | None = None) -> list[Filter]:
    filters: list[Filter] = []
    term = search_term(q)
    if term:
        filters.append(Filter("searchTokens", "array_contains", term))
    if role:
        filters.append(Filter("role", "==", role))
    if status:
        filters.append(Filter("status", "==", status))
    if email_verified is not None:
        filters.append(Filter("emailVerified", "==", email_verified))
    if phone_verified is not None:
        filters.append(Filter("phoneVerified", "==", phone_verified))
    if gender:
        filters.append(Filter("gender", "==", gender))
    if registered_from:
        filters.append(Filter("registeredAt", ">=", _day_start(registered_from)))
    if registered_to:
        filters.append(Filter("registeredAt", "<", _day_start(registered_to) + timedelta(days=1)))
    return filters


def list_users(db: Database, filters: list[Filter], *, sort: str, descending: bool, page: int, page_size: int) -> Page:
    if sort not in SORTS:
        raise ValidationFailed("Unsupported sort field.", details={"allowed": sorted(SORTS)})
    # Firestore needs the range field to be the first sort key.
    if any(f.op in (">=", "<", ">", "<=") for f in filters):
        sort = "registeredAt"
    result = db.repo(COLLECTION).list(ListQuery(filters=filters, order_by=sort, descending=descending,
                                                 page=page, page_size=page_size))
    result.items = [view(u) for u in result.items]
    return result


def summary(db: Database) -> dict:
    repo = db.repo(COLLECTION)
    gender_counts = {g: repo.count([Filter("gender", "==", g)]) for g in ("male", "female", "non_binary", "other")}
    return {
        "total": repo.count(),
        "active": repo.count([Filter("status", "==", "active")]),
        "emailVerified": repo.count([Filter("emailVerified", "==", True)]),
        "phoneVerified": repo.count([Filter("phoneVerified", "==", True)]),
        "male": gender_counts["male"],
        "female": gender_counts["female"],
        "otherGenders": gender_counts["non_binary"] + gender_counts["other"],
    }


def get_user(db: Database, uid: str) -> dict:
    doc = db.repo(COLLECTION).get(uid)
    if not doc or doc.get("status") == "deleted":
        raise NotFound("User not found.")
    return doc


# -- guards -----------------------------------------------------------------------------------
def _is_super(principal: Principal) -> bool:
    return principal.role == SUPER_ADMIN


def _guard_target(db: Database, actor: Principal, target: dict) -> None:
    """Only manage users ranked below you (super admins may manage anyone)."""
    if _is_super(actor):
        return
    _, rank = roles_service.role_permissions(db, target.get("role") or "user")
    if rank >= actor.rank:
        raise Forbidden("You can only manage users whose role ranks below yours.", code="privilege_escalation")


def _guard_role(db: Database, actor: Principal, role_id: str) -> None:
    role = db.repo("roles").get(role_id)
    if not role:
        raise ValidationFailed("Unknown role.", code="unknown_role")
    if _is_super(actor):
        return
    if int(role.get("rank", 0)) >= actor.rank or not set(role.get("permissions", [])) <= actor.permissions:
        raise Forbidden("You can't assign a role at or above your own.", code="privilege_escalation")


def _active_super_admins(db: Database) -> int:
    return db.repo(COLLECTION).count([Filter("role", "==", SUPER_ADMIN), Filter("status", "==", "active")])


def _guard_last_super(db: Database, target: dict) -> None:
    if target.get("role") == SUPER_ADMIN and (target.get("status") or "active") == "active" and _active_super_admins(db) <= 1:
        raise Conflict("This is the last active Super Admin. Promote someone else first.", code="last_super_admin")


def _check_username(db: Database, username: str, uid: str | None = None) -> None:
    if not username:
        return
    owner = db.repo("usernames").get(username)
    if owner and owner.get("uid") != uid:
        raise Conflict("That username is taken.", code="username_exists", details=[{"field": "username", "message": "That username is taken."}])


def _check_phone(db: Database, phone: str, uid: str | None = None) -> None:
    if not phone:
        return
    for other in db.repo(COLLECTION).scan([Filter("phone", "==", phone)], limit=2):
        if other["id"] != uid and other.get("status") != "deleted":
            raise Conflict("Another user has this phone number.", code="phone_exists", details=[{"field": "phone", "message": "Another user has this phone number."}])


# -- mutations --------------------------------------------------------------------------------
def create_user(db: Database, identity: Identity, actor: Principal, data: UserCreate) -> dict:
    _guard_role(db, actor, data.role)
    email = str(data.email).lower()
    if identity.get_user_by_email(email):
        raise Conflict("An account with this email already exists.", code="email_exists",
                       details=[{"field": "email", "message": "An account with this email already exists."}])
    _check_username(db, data.username)
    _check_phone(db, data.phone)
    invite = not data.password
    if not invite:
        from app.services.install import validate_password
        validate_password(data.password)
    password = data.password or pysecrets.token_urlsafe(24) + "aA1!"
    # The phone is stored on the profile only: an admin typing a number doesn't verify it.
    # "Phone verified" comes from Firebase Auth (SMS sign-in or the security OTP flow).
    user = identity.create_user(email=email, password=password, display_name=data.displayName)
    identity.set_claims(user.uid, {"role": data.role})
    if data.status != "active":
        identity.update_user(user.uid, disabled=True)
    doc = {"displayName": data.displayName, "email": email, "username": data.username, "phone": data.phone,
           "gender": data.gender, "role": data.role, "status": data.status, "emailVerified": user.email_verified,
           "phoneVerified": bool(user.phone), "registeredAt": now(), "source": "admin"}
    doc["searchTokens"] = _tokens(doc)
    saved = db.repo(COLLECTION).upsert(user.uid, doc)
    if data.username:
        db.repo("usernames").create({"uid": user.uid}, data.username)
    if invite:
        try:
            from app.services.auth import _api_key
            identity.send_password_reset(_api_key(db), email)
        except Exception:  # noqa: BLE001 - the account exists; the admin can resend
            pass
    audit.record(db, actor, "users.create", resource_type="users", resource_id=user.uid,
                 summary=f"Created {email} as {data.role}", metadata={"role": data.role, "invite": invite})
    notify(db, title="New user created", body=f"{data.displayName} ({email}) was added as {data.role}.", type="user",
           route=f"/users/{user.uid}", permission="users.view")
    return view(saved)


def update_user(db: Database, identity: Identity, actor: Principal, uid: str, data: UserUpdate) -> dict:
    current = get_user(db, uid)
    if uid != actor.uid:
        _guard_target(db, actor, current)
    patch = {k: v for k, v in data.model_dump(exclude_none=True).items() if k in ADMIN_FIELDS}
    auth_patch: dict = {}
    if "email" in patch:
        patch["email"] = str(patch["email"]).lower()
        if patch["email"] != (current.get("email") or ""):
            other = identity.get_user_by_email(patch["email"])
            if other and other.uid != uid:
                raise Conflict("An account with this email already exists.", code="email_exists",
                               details=[{"field": "email", "message": "An account with this email already exists."}])
            auth_patch.update(email=patch["email"], email_verified=False)
            patch["emailVerified"] = False
    if "username" in patch and patch["username"] != (current.get("username") or ""):
        _check_username(db, patch["username"], uid)
    if "phone" in patch and patch["phone"] != (current.get("phone") or ""):
        _check_phone(db, patch["phone"], uid)
    if "displayName" in patch:
        auth_patch["display_name"] = patch["displayName"]
    if "photoURL" in patch:
        auth_patch["photo_url"] = patch["photoURL"] or None
    if auth_patch:
        identity.update_user(uid, **auth_patch)
    merged = {**current, **patch}
    patch["searchTokens"] = _tokens(merged)
    saved = db.repo(COLLECTION).update(uid, patch)
    old_username, new_username = current.get("username") or "", patch.get("username")
    if new_username is not None and new_username != old_username:
        if old_username:
            db.repo("usernames").delete(old_username)
        if new_username:
            db.repo("usernames").upsert(new_username, {"uid": uid})
    audit.record(db, actor, "users.update", resource_type="users", resource_id=uid, summary="Updated profile",
                 metadata={"fields": sorted(k for k in patch if k != "searchTokens")})
    return view(saved)


def set_status(db: Database, identity: Identity, actor: Principal, uid: str, status: str) -> dict:
    current = get_user(db, uid)
    if uid == actor.uid:
        raise Forbidden("You can't change your own account status.", code="self_action")
    _guard_target(db, actor, current)
    if status != "active":
        _guard_last_super(db, current)
    identity.update_user(uid, disabled=status != "active")
    if status != "active":
        identity.revoke_tokens(uid)
        sessions.revoke_others(db, uid, keep=None)
    saved = db.repo(COLLECTION).update(uid, {"status": status, "deactivatedAt": now() if status != "active" else None})
    audit.record(db, actor, "users.status", resource_type="users", resource_id=uid, summary=f"Status set to {status}",
                 severity="warning" if status != "active" else "info", metadata={"status": status})
    if status != "active":
        notify(db, title="User deactivated", body=f"{current.get('displayName') or current.get('email')} was set to {status}.",
               type="user", route=f"/users/{uid}", permission="users.view")
    return view(saved)


def assign_role(db: Database, identity: Identity, actor: Principal, uid: str, role: str) -> dict:
    current = get_user(db, uid)
    if uid == actor.uid:
        raise Forbidden("You can't change your own role.", code="self_action")
    _guard_target(db, actor, current)
    _guard_role(db, actor, role)
    if current.get("role") == SUPER_ADMIN and role != SUPER_ADMIN:
        _guard_last_super(db, current)
    identity.set_claims(uid, {"role": role})
    identity.revoke_tokens(uid)  # new claims take effect on the next sign-in
    saved = db.repo(COLLECTION).update(uid, {"role": role})
    roles_service.invalidate()
    audit.record(db, actor, "users.role", resource_type="users", resource_id=uid,
                 summary=f"Role changed from {current.get('role') or 'user'} to {role}", severity="warning",
                 metadata={"from": current.get("role") or "user", "to": role})
    notify(db, title="Role changed", body=f"{current.get('displayName') or current.get('email')} is now {role}.", type="user",
           route=f"/users/{uid}", permission="users.view")
    return view(saved)


def delete_user(db: Database, identity: Identity, actor: Principal, uid: str) -> None:
    current = get_user(db, uid)
    if uid == actor.uid:
        raise Forbidden("You can't delete your own account here.", code="self_action")
    _guard_target(db, actor, current)
    _guard_last_super(db, current)
    identity.delete_user(uid)
    if current.get("username"):
        db.repo("usernames").delete(current["username"])
    sessions.revoke_others(db, uid, keep=None)
    # Soft delete: clear personal data on the account.
    db.repo(COLLECTION).update(uid, {**{k: "" for k in PII_FIELDS}, "searchTokens": [], "status": "deleted",
                                     "deletedAt": now(), "emailVerified": False, "phoneVerified": False})
    audit.record(db, actor, "users.delete", resource_type="users", resource_id=uid, severity="warning",
                 summary=f"Deleted {current.get('email') or uid}")


def bulk(db: Database, identity: Identity, actor: Principal, action: str, ids: list[str], role: str = "") -> dict:
    if action == "assign_role" and not role:
        raise ValidationFailed("Choose a role.")
    done, failed = [], []
    for uid in dict.fromkeys(ids):
        try:
            if action in ("activate", "deactivate"):
                set_status(db, identity, actor, uid, "active" if action == "activate" else "inactive")
            elif action == "assign_role":
                assign_role(db, identity, actor, uid, role)
            elif action == "delete":
                delete_user(db, identity, actor, uid)
            done.append(uid)
        except Exception as exc:  # noqa: BLE001 - reported per user
            failed.append({"id": uid, "message": getattr(exc, "message", "Failed")})
    return {"done": done, "failed": failed}


def export_csv(db: Database, filters: list[Filter], limit: int = 5000) -> Iterator[str]:
    cols = ["id", "displayName", "username", "email", "phone", "gender", "role", "status", "emailVerified",
            "phoneVerified", "registeredAt", "lastLoginAt"]
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(cols)
    yield buf.getvalue()
    for doc in db.repo(COLLECTION).scan(filters, order_by="registeredAt", descending=True, limit=limit):
        buf.seek(0)
        buf.truncate()
        v = view(doc)
        writer.writerow([_csv_safe(v.get(c)) for c in cols])
        yield buf.getvalue()


def _csv_safe(value) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    s = "" if value is None else str(value)
    # Neutralise spreadsheet formula injection.
    return "'" + s if s[:1] in ("=", "+", "-", "@") else s


def detail(db: Database, identity: Identity, uid: str) -> dict:
    doc = get_user(db, uid)
    out = view(doc)
    try:
        u = identity.get_user(uid)
        # Verification is read from Firebase Auth, never toggled by hand.
        if (u.email_verified, bool(u.phone)) != (bool(doc.get("emailVerified")), bool(doc.get("phoneVerified"))):
            db.repo(COLLECTION).update(uid, {"emailVerified": u.email_verified, "phoneVerified": bool(u.phone)})
        out.update(emailVerified=u.email_verified, phoneVerified=bool(u.phone),
                   auth={"disabled": u.disabled, "providers": u.providers, "emailVerified": u.email_verified,
                         "phone": u.phone, "lastSignInAt": _ms(u.last_sign_in_ms), "createdAt": _ms(u.created_at_ms)})
    except NotFound:
        out["auth"] = None
    perms, rank = roles_service.role_permissions(db, out["role"])
    role_doc = db.repo("roles").get(out["role"]) or {}
    out["roleInfo"] = {"id": out["role"], "name": role_doc.get("name", out["role"]), "rank": rank,
                       "permissionCount": len(perms)}
    activity = {a["id"]: a for a in db.repo("auditLogs").scan([Filter("resourceId", "==", uid)], order_by="createdAt", descending=True, limit=15)}
    for a in db.repo("auditLogs").scan([Filter("actorUid", "==", uid)], order_by="createdAt", descending=True, limit=15):
        activity[a["id"]] = a
    out["activity"] = sorted(activity.values(), key=lambda a: a.get("createdAt") or datetime.min.replace(tzinfo=UTC), reverse=True)[:20]
    out["logins"] = [{k: s.get(k) for k in ("id", "browser", "os", "device", "method", "createdAt", "lastSeenAt", "revokedAt", "ip")}
                     for s in sessions.list_for(db, uid, limit=15)]
    return out


def _ms(ms: int | None) -> datetime | None:
    return datetime.fromtimestamp(ms / 1000, UTC) if ms else None


def sync_from_auth(db: Database, identity: Identity, actor: Principal, page_token: str | None = None,
                   max_results: int = 500) -> dict:
    """Imports Firebase Auth accounts into users/{uid} (merge; never touches the app's own fields)."""
    users, next_token = identity.list_users(page_token=page_token, max_results=max_results)
    repo = db.repo(COLLECTION)
    created = updated = 0
    for u in users:
        existing = repo.get(u.uid) or {}
        patch = _auth_fields(u, existing)
        if not existing:
            created += 1
        elif patch:
            updated += 1
        if patch:
            merged = {**existing, **patch}
            patch["searchTokens"] = _tokens(merged)
            repo.upsert(u.uid, patch)
    audit.record(db, actor, "users.sync", resource_type="users", summary=f"Synced {len(users)} accounts from Firebase Auth",
                 metadata={"created": created, "updated": updated})
    return {"processed": len(users), "created": created, "updated": updated, "nextPageToken": next_token}


def _auth_fields(u: IdentityUser, existing: dict) -> dict:
    patch: dict = {}
    for key, value in (("email", u.email.lower()), ("displayName", u.display_name), ("photoURL", u.photo_url),
                       ("phone", u.phone)):
        if value and not existing.get(key):
            patch[key] = value
    if bool(existing.get("emailVerified")) != u.email_verified or "emailVerified" not in existing:
        patch["emailVerified"] = u.email_verified
    if bool(existing.get("phoneVerified")) != bool(u.phone) or "phoneVerified" not in existing:
        patch["phoneVerified"] = bool(u.phone)
    if not existing.get("status"):
        patch["status"] = "inactive" if u.disabled else "active"
    if not existing.get("role"):
        patch["role"] = (u.custom_claims or {}).get("role") or "user"
    if not existing.get("source"):
        patch["source"] = "auth_sync"
    if not existing.get("registeredAt") and u.created_at_ms:
        patch["registeredAt"] = _ms(u.created_at_ms)
    last = _ms(u.last_sign_in_ms)
    if last and (not existing.get("lastLoginAt") or existing["lastLoginAt"] < last):
        patch["lastLoginAt"] = last
    return patch
