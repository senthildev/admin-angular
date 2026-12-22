"""Feeds and events (`feeds` collection). Events live in the same collection with
type "event" / "event_report" and top-level event fields (startAt, endAt, ...), so the
dashboard can query upcoming events directly.

Content HTML is sanitized on every write with an allow-list (nh3); the browser preview uses
DOMPurify as well, but only the server copy is trusted.
"""

from __future__ import annotations

import re
import time
import unicodedata
from datetime import UTC, datetime

import nh3

from app.core.config import get_settings
from app.core.exceptions import Conflict, NotFound, ValidationFailed
from app.core.security import Principal
from app.repositories.base import Database, Filter, ListQuery, now
from app.schemas.feeds import EVENT_TYPES, FeedCreate, FeedPatch
from app.services import assets, audit, tasks
from app.services.notifications import notify
from app.services.users import search_tokens

COLLECTION = "feeds"
TYPES = ("blog", "event", "event_report", "tech_news", "announcement", "article")
STATUSES = ("draft", "scheduled", "published", "unpublished", "archived")
SORTS = {"createdAt", "updatedAt", "publishedAt", "title", "startAt"}

TAGS = {
    "p",
    "h2",
    "h3",
    "h4",
    "strong",
    "b",
    "em",
    "i",
    "u",
    "s",
    "a",
    "ul",
    "ol",
    "li",
    "blockquote",
    "code",
    "pre",
    "img",
    "figure",
    "figcaption",
    "hr",
    "br",
    "table",
    "thead",
    "tbody",
    "tr",
    "th",
    "td",
}
ATTRIBUTES = {
    "a": {"href", "title"},
    "img": {"src", "alt", "title", "width", "height", "data-asset-id"},
    "th": {"colspan", "rowspan"},
    "td": {"colspan", "rowspan"},
}
ASSET_ATTR = re.compile(r'data-asset-id="([0-9a-f]{32})"')

PUBLIC_FIELDS = (
    "id",
    "title",
    "slug",
    "type",
    "shortDescription",
    "content",
    "featuredImage",
    "tags",
    "category",
    "seoTitle",
    "seoDescription",
    "authorName",
    "publishedAt",
    "startAt",
    "endAt",
    "timezone",
    "venue",
    "meetingUrl",
    "registrationUrl",
    "organizer",
    "capacity",
    "eventStatus",
)


def sanitize(html: str) -> str:
    schemes = {"https", "mailto"} if get_settings().is_production else {"https", "http", "mailto"}
    return nh3.clean(
        html or "",
        tags=TAGS,
        attributes=ATTRIBUTES,
        url_schemes=schemes,
        link_rel="noopener noreferrer nofollow",
    )


def slugify(text: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")
    return slug[:100].strip("-") or "post"


def _unique_slug(db: Database, base: str, own_id: str | None = None) -> str:
    repo = db.repo(COLLECTION)
    candidate, n = base, 1
    while True:
        clash = [d for d in repo.scan([Filter("slug", "==", candidate)], limit=2) if d["id"] != own_id]
        if not clash:
            return candidate
        n += 1
        candidate = f"{base[:110]}-{n}"


def _author(db: Database, p: Principal) -> str:
    user = db.repo("users").get(p.uid) or {}
    return user.get("displayName") or p.name or p.email


def _prepare(data: dict, is_event: bool) -> dict:
    out = dict(data)
    if "content" in out:
        out["content"] = sanitize(out["content"])
    if not is_event:
        for k in (
            "startAt",
            "endAt",
            "timezone",
            "venue",
            "meetingUrl",
            "registrationUrl",
            "organizer",
            "capacity",
            "eventStatus",
        ):
            out.pop(k, None)
    return out


def _referenced_assets(doc: dict) -> list[str]:
    ids = list(doc.get("attachments") or [])
    if doc.get("featuredImage"):
        ids.append(doc["featuredImage"]["assetId"])
    ids += ASSET_ATTR.findall(doc.get("content") or "")
    return ids


def _tokens(doc: dict) -> list[str]:
    return search_tokens(
        doc.get("title", ""),
        doc.get("slug", ""),
        doc.get("category", ""),
        " ".join(doc.get("tags") or []),
        doc.get("authorName", ""),
    )


def get(db: Database, feed_id: str) -> dict:
    doc = db.repo(COLLECTION).get(feed_id)
    if not doc:
        raise NotFound("Feed not found.")
    return doc


def create(db: Database, p: Principal, body: FeedCreate) -> dict:
    data = body.model_dump(mode="python")
    is_event = data["type"] in EVENT_TYPES
    slug = data.get("slug") or slugify(data["title"])
    data = _prepare(data, is_event)
    data.update(
        slug=_unique_slug(db, slug),
        status="draft",
        scheduledAt=None,
        publishedAt=None,
        authorUid=p.uid,
        authorName=_author(db, p),
    )
    data["searchTokens"] = _tokens(data)
    doc = db.repo(COLLECTION).create(data)
    assets.attach(db, _referenced_assets(doc), f"feed:{doc['id']}")
    audit.record(
        db,
        p,
        "feed.create",
        resource_type="feeds",
        resource_id=doc["id"],
        summary=f"Created “{doc['title']}”",
    )
    return doc


def update(db: Database, p: Principal, feed_id: str, body: FeedPatch) -> dict:
    current = get(db, feed_id)
    patch = body.model_dump(mode="python", exclude_unset=True)
    if "slug" in patch and patch["slug"]:
        if patch["slug"] != current.get("slug") and db.repo(COLLECTION).scan(
            [Filter("slug", "==", patch["slug"])], limit=1
        ):
            raise Conflict("Another feed already uses this slug.", code="slug_taken")
    elif "slug" in patch:
        patch.pop("slug")
    merged_type = patch.get("type") or current.get("type")
    patch = _prepare(patch, merged_type in EVENT_TYPES)
    merged = {**current, **patch}
    patch["searchTokens"] = _tokens(merged)
    doc = db.repo(COLLECTION).update(feed_id, patch)
    assets.attach(db, _referenced_assets(doc), f"feed:{feed_id}")
    audit.record(
        db,
        p,
        "feed.update",
        resource_type="feeds",
        resource_id=feed_id,
        summary=f"Edited “{doc.get('title')}”",
        metadata={"fields": sorted(k for k in patch if k != "searchTokens")},
    )
    return doc


def _publish(db: Database, doc: dict, actor: Principal | None) -> dict:
    ts = now()
    out = db.repo(COLLECTION).update(
        doc["id"], {"status": "published", "publishedAt": doc.get("publishedAt") or ts, "scheduledAt": None}
    )
    notify(
        db,
        title="Feed published",
        body=f"“{doc.get('title', '')}” is now live.",
        type="feed",
        route=f"/feeds/{doc['id']}",
        permission="feeds.view",
    )
    audit.record(
        db,
        actor,
        "feed.publish",
        resource_type="feeds",
        resource_id=doc["id"],
        summary=f"Published “{doc.get('title')}”" + ("" if actor else " (scheduled)"),
    )
    return out


def publish(db: Database, p: Principal, feed_id: str) -> dict:
    doc = get(db, feed_id)
    if not (doc.get("title") or "").strip():
        raise ValidationFailed("Add a title before publishing.")
    return _publish(db, doc, p)


def schedule(db: Database, p: Principal, feed_id: str, when: datetime) -> dict:
    doc = get(db, feed_id)
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    if when <= now():
        raise ValidationFailed("Pick a time in the future.", code="schedule_in_past")
    out = db.repo(COLLECTION).update(feed_id, {"status": "scheduled", "scheduledAt": when})
    audit.record(
        db,
        p,
        "feed.schedule",
        resource_type="feeds",
        resource_id=feed_id,
        summary=f"Scheduled “{doc.get('title')}”",
        metadata={"scheduledAt": when.isoformat()},
    )
    return out


def set_status(db: Database, p: Principal, feed_id: str, status: str) -> dict:
    doc = get(db, feed_id)
    out = db.repo(COLLECTION).update(feed_id, {"status": status, "scheduledAt": None})
    audit.record(
        db,
        p,
        f"feed.{status}",
        resource_type="feeds",
        resource_id=feed_id,
        summary=f"{status.title()} “{doc.get('title')}”",
    )
    return out


def delete(db: Database, p: Principal, feed_id: str) -> None:
    doc = get(db, feed_id)
    removed = assets.delete_related(db, f"feed:{feed_id}")
    db.repo(COLLECTION).delete(feed_id)
    audit.record(
        db,
        p,
        "feed.delete",
        resource_type="feeds",
        resource_id=feed_id,
        severity="warning",
        summary=f"Deleted “{doc.get('title')}”",
        metadata={"filesRemoved": removed},
    )


def bulk(db: Database, p: Principal, ids: list[str], action: str) -> dict:
    done, failed = [], []
    for feed_id in dict.fromkeys(ids):
        try:
            if action == "publish":
                publish(db, p, feed_id)
            elif action == "delete":
                delete(db, p, feed_id)
            else:
                set_status(db, p, feed_id, "unpublished" if action == "unpublish" else "archived")
            done.append(feed_id)
        except Exception as exc:  # noqa: BLE001 - reported per item
            failed.append({"id": feed_id, "message": getattr(exc, "message", "Failed")})
    return {"done": done, "failed": failed}


_last_due_check = 0.0


@tasks.task("feeds.publish_due")
def publish_due_task(_payload: dict) -> dict:
    from app.repositories.factory import get_database

    return {"published": publish_due(get_database())}


def publish_due(db: Database) -> int:
    """Publishes scheduled feeds whose time has come. Idempotent: a published feed is no
    longer 'scheduled', so re-running (or a retried task) does nothing."""
    n = 0
    for doc in db.repo(COLLECTION).scan([Filter("status", "==", "scheduled")], limit=200):
        when = doc.get("scheduledAt")
        if when and when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        if when and when <= now():
            _publish(db, doc, None)
            n += 1
    return n


def maybe_publish_due(db: Database) -> None:
    """Lazy safety net when nobody configured Cloud Scheduler: at most once a minute."""
    global _last_due_check
    if time.monotonic() - _last_due_check > 60:
        _last_due_check = time.monotonic()
        publish_due(db)


def list_feeds(
    db: Database,
    *,
    search: str = "",
    type: str = "",
    status: str = "",
    author: str = "",
    created_from: datetime | None = None,
    created_to: datetime | None = None,
    sort: str = "createdAt",
    direction: str = "desc",
    page: int = 1,
    page_size: int = 20,
):
    filters: list[Filter] = []
    if type:
        if type not in TYPES:
            raise ValidationFailed("Unknown feed type.")
        filters.append(Filter("type", "==", type))
    if status:
        if status not in STATUSES:
            raise ValidationFailed("Unknown status.")
        filters.append(Filter("status", "==", status))
    if author:
        filters.append(Filter("authorUid", "==", author))
    term = search.strip().lower().split()[0][:20] if search.strip() else ""
    if term:
        filters.append(Filter("searchTokens", "array_contains", term))
    if created_from:
        filters.append(Filter("createdAt", ">=", created_from))
    if created_to:
        filters.append(Filter("createdAt", "<=", created_to))
    if sort not in SORTS:
        raise ValidationFailed("Unknown sort field.")
    if created_from or created_to:
        sort = "createdAt"  # Firestore: the range field must be the first sort
    return db.repo(COLLECTION).list(
        ListQuery(
            filters=filters, order_by=sort, descending=direction != "asc", page=page, page_size=page_size
        )
    )


def public_view(doc: dict) -> dict:
    return {k: doc.get(k) for k in PUBLIC_FIELDS if doc.get(k) not in (None, "")}


def public_list(db: Database, type: str = "", page: int = 1, page_size: int = 12):
    maybe_publish_due(db)
    filters = [Filter("status", "==", "published")]
    if type:
        if type not in TYPES:
            raise ValidationFailed("Unknown feed type.")
        filters.append(Filter("type", "==", type))
    result = db.repo(COLLECTION).list(
        ListQuery(filters=filters, order_by="publishedAt", descending=True, page=page, page_size=page_size)
    )
    result.items = [{k: v for k, v in public_view(d).items() if k != "content"} for d in result.items]
    return result


def public_get(db: Database, slug: str) -> dict:
    docs = db.repo(COLLECTION).scan(
        [Filter("slug", "==", slug), Filter("status", "==", "published")], limit=1
    )
    if not docs:
        raise NotFound("Not found.")
    return public_view(docs[0])


def upcoming_events(db: Database, limit: int = 5) -> list[dict]:
    """For the dashboard: events starting from now, soonest first."""
    return db.repo(COLLECTION).scan(
        [Filter("type", "==", "event"), Filter("startAt", ">=", now())], order_by="startAt", limit=limit
    )
