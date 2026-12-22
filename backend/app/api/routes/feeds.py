"""Feeds and events. Admin endpoints need feeds.* permissions; /feeds/public/* is the
read-only API for the product website and mobile app (published items only)."""

from datetime import datetime

from fastapi import APIRouter, Depends, Query

from app.core.deps import db_dep
from app.core.security import Principal, require
from app.repositories.base import Database
from app.schemas.common import page_response
from app.schemas.feeds import BulkIn, FeedCreate, FeedPatch, PreviewIn, ScheduleIn
from app.services import feeds

router = APIRouter(prefix="/feeds", tags=["feeds"])


@router.get("/public")
def public_list(
    type: str = Query("", max_length=20),
    page: int = Query(1, ge=1, le=1000),
    page_size: int = Query(12, ge=1, le=50),
    db: Database = Depends(db_dep),
) -> dict:
    return page_response(feeds.public_list(db, type, page, page_size))


@router.get("/public/{slug}")
def public_get(slug: str, db: Database = Depends(db_dep)) -> dict:
    return feeds.public_get(db, slug[:120])


@router.get("")
def list_feeds(
    search: str = Query("", max_length=100),
    type: str = Query("", max_length=20),
    status: str = Query("", max_length=20),
    author: str = Query("", max_length=128),
    created_from: datetime | None = None,
    created_to: datetime | None = None,
    sort: str = Query("createdAt", max_length=20),
    direction: str = Query("desc", pattern="^(asc|desc)$"),
    page: int = Query(1, ge=1, le=10_000),
    page_size: int = Query(20, ge=1, le=100),
    _: Principal = Depends(require("feeds.view")),
    db: Database = Depends(db_dep),
) -> dict:
    feeds.maybe_publish_due(db)
    return page_response(
        feeds.list_feeds(
            db,
            search=search,
            type=type,
            status=status,
            author=author,
            created_from=created_from,
            created_to=created_to,
            sort=sort,
            direction=direction,
            page=page,
            page_size=page_size,
        )
    )


@router.post("", status_code=201)
def create(
    body: FeedCreate, p: Principal = Depends(require("feeds.create")), db: Database = Depends(db_dep)
) -> dict:
    return feeds.create(db, p, body)


@router.post("/preview")
def preview(body: PreviewIn, _: Principal = Depends(require("feeds.view"))) -> dict:
    return {"html": feeds.sanitize(body.content)}


@router.post("/publish-due")
def publish_due(_: Principal = Depends(require("feeds.publish")), db: Database = Depends(db_dep)) -> dict:
    return {"published": feeds.publish_due(db)}


@router.post("/bulk")
def bulk(body: BulkIn, p: Principal = Depends(require("feeds.edit")), db: Database = Depends(db_dep)) -> dict:
    needed = {"publish": "feeds.publish", "unpublish": "feeds.publish", "delete": "feeds.delete"}.get(
        body.action
    )
    if needed:
        require(needed)(p)
    return feeds.bulk(db, p, body.ids, body.action)


@router.get("/{feed_id}")
def get_feed(
    feed_id: str, _: Principal = Depends(require("feeds.view")), db: Database = Depends(db_dep)
) -> dict:
    return feeds.get(db, feed_id)


@router.patch("/{feed_id}")
def update(
    feed_id: str,
    body: FeedPatch,
    p: Principal = Depends(require("feeds.edit")),
    db: Database = Depends(db_dep),
) -> dict:
    return feeds.update(db, p, feed_id, body)


@router.post("/{feed_id}/publish")
def publish(
    feed_id: str, p: Principal = Depends(require("feeds.publish")), db: Database = Depends(db_dep)
) -> dict:
    return feeds.publish(db, p, feed_id)


@router.post("/{feed_id}/schedule")
def schedule(
    feed_id: str,
    body: ScheduleIn,
    p: Principal = Depends(require("feeds.publish")),
    db: Database = Depends(db_dep),
) -> dict:
    return feeds.schedule(db, p, feed_id, body.scheduledAt)


@router.post("/{feed_id}/unpublish")
def unpublish(
    feed_id: str, p: Principal = Depends(require("feeds.publish")), db: Database = Depends(db_dep)
) -> dict:
    return feeds.set_status(db, p, feed_id, "unpublished")


@router.post("/{feed_id}/archive")
def archive(
    feed_id: str, p: Principal = Depends(require("feeds.edit")), db: Database = Depends(db_dep)
) -> dict:
    return feeds.set_status(db, p, feed_id, "archived")


@router.delete("/{feed_id}")
def delete(
    feed_id: str, p: Principal = Depends(require("feeds.delete")), db: Database = Depends(db_dep)
) -> dict:
    feeds.delete(db, p, feed_id)
    return {"ok": True}
