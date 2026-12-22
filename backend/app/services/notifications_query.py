"""Reading the notification centre for one user: addressed to them, or to a permission they hold."""

from __future__ import annotations

from datetime import UTC, datetime

from app.core.exceptions import NotFound
from app.core.security import Principal
from app.repositories.base import Database, Filter
from app.services.notifications import COLLECTION

SCAN = 200


def _visible(db: Database, principal: Principal) -> list[dict]:
    repo = db.repo(COLLECTION)
    items = {n["id"]: n for n in repo.scan([Filter("uid", "==", principal.uid)], order_by="createdAt", descending=True, limit=SCAN)}
    perms = sorted(principal.permissions)
    for i in range(0, len(perms), 30):  # Firestore 'in' takes up to 30 values
        for n in repo.scan([Filter("permission", "in", perms[i:i + 30])], order_by="createdAt", descending=True, limit=SCAN):
            items[n["id"]] = n
    return sorted(items.values(), key=lambda n: n.get("createdAt") or datetime.min.replace(tzinfo=UTC), reverse=True)[:SCAN]


def _view(n: dict, uid: str) -> dict:
    return {"id": n["id"], "title": n.get("title", ""), "body": n.get("body", ""), "type": n.get("type", "system"),
            "route": n.get("route", ""), "read": uid in (n.get("readBy") or []), "createdAt": n.get("createdAt")}


def page(db: Database, principal: Principal, page: int, page_size: int, unread_only: bool = False) -> dict:
    items = [_view(n, principal.uid) for n in _visible(db, principal)]
    if unread_only:
        items = [i for i in items if not i["read"]]
    total = len(items)
    start = (page - 1) * page_size
    return {"items": items[start:start + page_size],
            "pagination": {"page": page, "page_size": page_size, "total_items": total,
                           "total_pages": (total + page_size - 1) // page_size}}


def unread_count(db: Database, principal: Principal) -> int:
    return sum(1 for n in _visible(db, principal) if principal.uid not in (n.get("readBy") or []))


def mark_read(db: Database, principal: Principal, notification_id: str) -> None:
    n = db.repo(COLLECTION).get(notification_id)
    visible = n and (n.get("uid") == principal.uid or (n.get("permission") and principal.can(n["permission"])))
    if not visible:
        raise NotFound("Notification not found.")
    read_by = list(n.get("readBy") or [])
    if principal.uid not in read_by:
        db.repo(COLLECTION).update(notification_id, {"readBy": [*read_by, principal.uid][-500:]})


def mark_all_read(db: Database, principal: Principal) -> int:
    n = 0
    for item in _visible(db, principal):
        read_by = list(item.get("readBy") or [])
        if principal.uid not in read_by:
            db.repo(COLLECTION).update(item["id"], {"readBy": [*read_by, principal.uid][-500:]})
            n += 1
    return n
