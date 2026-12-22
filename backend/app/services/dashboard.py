"""Dashboard metrics. Every number comes from the database or the analytics service; metrics that
aren't available are returned as null (the UI shows "Not configured"), never as zero."""

from __future__ import annotations

from collections import Counter
from datetime import UTC, date, datetime, time, timedelta

from app.core.concurrency import gather
from app.core.exceptions import ValidationFailed
from app.repositories.base import Database, Filter, now
from app.services import analytics
from app.services.users_admin import view

RANGES = {"7d": 7, "30d": 30, "90d": 90}
MAX_CUSTOM_DAYS = 366


def resolve_range(range_: str, start: date | None, end: date | None) -> tuple[date, date]:
    today = now().date()
    if range_ == "custom":
        if not start or not end:
            raise ValidationFailed("Choose a start and end date.")
        if start > end:
            raise ValidationFailed("The start date must be before the end date.")
        if (end - start).days > MAX_CUSTOM_DAYS:
            raise ValidationFailed("Choose a range of at most one year.")
        return start, end
    if range_ not in RANGES:
        raise ValidationFailed("Unknown range.", details={"allowed": [*RANGES, "custom"]})
    return today - timedelta(days=RANGES[range_] - 1), today


def _ts(d: date) -> datetime:
    return datetime.combine(d, time.min, tzinfo=UTC)


def _safe_overview(db: Database, start: date, end: date) -> dict | None:
    try:
        return analytics.overview(db, start, end)
    except Exception:  # noqa: BLE001 - analytics must never break the dashboard
        return None


def _safe_traffic(db: Database, start: date, end: date) -> list[dict] | None:
    try:
        out = analytics.report_traffic(db, start, end)
    except Exception:  # noqa: BLE001 - analytics must never break the dashboard
        return None
    if not out.get("configured") or out.get("available") is False:
        return None
    return [{"source": r.get("sessionDefaultChannelGroup") or "(other)", "sessions": r.get("sessions") or 0}
            for r in out.get("rows") or []]


def summary(db: Database) -> dict:
    users, feeds = db.repo("users"), db.repo("feeds")
    t = now()
    start, end = (t - timedelta(days=29)).date(), t.date()
    # Independent aggregation queries: run them together rather than one round trip at a time.
    (total, active, recent, events, blogs, published, scheduled, draft, overview) = gather(
        lambda: users.count(),
        lambda: users.count([Filter("lastLoginAt", ">=", t - timedelta(days=30))]),
        lambda: users.count([Filter("registeredAt", ">=", t - timedelta(days=7))]),
        lambda: feeds.count([Filter("type", "==", "event")]),
        lambda: feeds.count([Filter("type", "==", "blog")]),
        lambda: feeds.count([Filter("status", "==", "published")]),
        lambda: feeds.count([Filter("status", "==", "scheduled")]),
        lambda: feeds.count([Filter("status", "==", "draft")]),
        lambda: _safe_overview(db, start, end),
    )
    return {
        "totalUsers": total,
        "activeUsers": active,
        "recentlyJoined": recent,
        "totalVisits": overview.get("visits") if overview else None,
        "totalEvents": events,
        "totalBlogs": blogs,
        "publication": {"published": published, "scheduled": scheduled, "draft": draft},
        "analyticsConfigured": overview is not None,
        "generatedAt": t,
    }


def _days(start: date, end: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def charts(db: Database, range_: str, start: date | None = None, end: date | None = None) -> dict:
    s, e = resolve_range(range_, start, end)
    days = _days(s, e)
    labels = [d.isoformat() for d in days]
    lo, hi = _ts(s), _ts(e) + timedelta(days=1)

    def registrations() -> Counter:
        out = Counter()
        for u in db.repo("users").scan([Filter("registeredAt", ">=", lo), Filter("registeredAt", "<", hi)],
                                       order_by="registeredAt", limit=20000):
            out[u["registeredAt"].date().isoformat()] += 1
        return out

    def publications() -> Counter:
        out = Counter()
        for f in db.repo("feeds").scan([Filter("publishedAt", ">=", lo), Filter("publishedAt", "<", hi)],
                                       order_by="publishedAt", limit=20000):
            if f.get("status") in ("published", "archived"):
                out[f["publishedAt"].date().isoformat()] += 1
        return out

    users = db.repo("users")
    regs, published, total, active, overview, traffic = gather(
        registrations,
        publications,
        lambda: users.count(),
        lambda: users.count([Filter("lastLoginAt", ">=", now() - timedelta(days=30))]),
        lambda: _safe_overview(db, s, e),
        lambda: _safe_traffic(db, s, e),
    )
    visits = None
    if overview:
        by_day = {str(x.get("date")): x.get("sessions") for x in overview.get("series") or []}
        visits = [by_day.get(d) for d in labels]
    return {
        "start": s, "end": e, "labels": labels,
        "registrations": [regs.get(d, 0) for d in labels],
        "published": [published.get(d, 0) for d in labels],
        "activeVsInactive": {"active": active, "inactive": max(0, total - active)},
        "visits": visits,
        "trafficSources": traffic,
    }


def recent_users(db: Database, limit: int = 8) -> list[dict]:
    return [view(u) for u in db.repo("users").scan(order_by="registeredAt", descending=True, limit=limit)
            if u.get("status") != "deleted"]


def upcoming(db: Database, limit: int = 8) -> list[dict]:
    t = now()
    feeds = db.repo("feeds")
    items = []
    for f in feeds.scan([Filter("type", "==", "event"), Filter("startAt", ">=", t)], order_by="startAt", limit=limit):
        if f.get("status") in ("archived", "deleted"):
            continue
        items.append({"id": f["id"], "kind": "event", "title": f.get("title", ""), "at": f.get("startAt"),
                      "status": f.get("status", "draft"), "venue": f.get("venue") or f.get("meetingUrl") or "",
                      "route": f"/feeds/{f['id']}"})
    for f in feeds.scan([Filter("status", "==", "scheduled")], order_by="scheduledAt", limit=limit):
        if f.get("scheduledAt") and f["scheduledAt"] >= t:
            items.append({"id": f["id"], "kind": "scheduled", "title": f.get("title", ""), "at": f["scheduledAt"],
                          "status": "scheduled", "venue": f.get("type", ""), "route": f"/feeds/{f['id']}"})
    seen, out = set(), []
    for i in sorted(items, key=lambda x: x["at"]):
        if (i["id"], i["kind"]) not in seen:
            seen.add((i["id"], i["kind"]))
            out.append(i)
    return out[:limit]
