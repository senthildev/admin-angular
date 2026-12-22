"""Notification centre (`notifications`). Any module calls `notify(...)`; the topbar lists
what the signed-in user may see: notifications addressed to them, or to a permission they hold.

Document: {title, body, type, route, uid | permission, readBy: [uid], createdAt}
"""

from __future__ import annotations

from app.repositories.base import Database

COLLECTION = "notifications"
TYPES = {"user", "payment", "subscription", "channel", "security", "backup", "ai", "feed", "system"}


def notify(db: Database, *, title: str, body: str = "", type: str = "system", route: str = "",
           uid: str = "", permission: str = "") -> dict:
    """Address a notification to one user (`uid`) or everyone holding `permission`
    (e.g. "payment.view"). One of the two is required."""
    if not uid and not permission:
        raise ValueError("notify() needs a uid or a permission")
    return db.repo(COLLECTION).create({
        "title": title[:120], "body": body[:500], "type": type if type in TYPES else "system", "route": route[:300],
        "uid": uid, "permission": permission, "readBy": [],
    })
