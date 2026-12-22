"""Audit log listing (read-only; audit entries are never edited or deleted from the console)."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta

from app.repositories.base import Database, Filter, ListQuery, Page
from app.services.audit import COLLECTION

SEVERITIES = {"info", "warning", "critical"}


def list_logs(db: Database, *, action: str = "", actor_uid: str = "", resource_type: str = "", resource_id: str = "",
              severity: str = "", start: date | None = None, end: date | None = None, page: int = 1,
              page_size: int = 25) -> Page:
    filters: list[Filter] = []
    if action:
        filters.append(Filter("action", "==", action))
    if actor_uid:
        filters.append(Filter("actorUid", "==", actor_uid))
    if resource_type:
        filters.append(Filter("resourceType", "==", resource_type))
    if resource_id:
        filters.append(Filter("resourceId", "==", resource_id))
    if severity:
        filters.append(Filter("severity", "==", severity))
    if start:
        filters.append(Filter("createdAt", ">=", datetime.combine(start, time.min, tzinfo=UTC)))
    if end:
        filters.append(Filter("createdAt", "<", datetime.combine(end, time.min, tzinfo=UTC) + timedelta(days=1)))
    return db.repo(COLLECTION).list(ListQuery(filters=filters, order_by="createdAt", descending=True, page=page,
                                              page_size=page_size))
