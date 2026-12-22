"""Feeds: blogs, events, event reports, tech news, announcements and articles."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator, model_validator

from app.schemas.common import ApiModel

FeedType = Literal["blog", "event", "event_report", "tech_news", "announcement", "article"]
FeedStatus = Literal["draft", "scheduled", "published", "unpublished", "archived"]
EventStatus = Literal["scheduled", "live", "completed", "postponed", "cancelled"]
SLUG = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
EVENT_TYPES = ("event", "event_report")


class ImageRef(ApiModel):
    assetId: str = Field(max_length=64)
    url: str = Field(max_length=1000)


def _https(v: str) -> str:
    if v and not v.startswith(("https://", "http://")):
        raise ValueError("Use a full URL starting with https://")
    return v


class FeedFields(ApiModel):
    """Shared by create and update (update: every field optional, see FeedPatch)."""

    title: str = Field(min_length=1, max_length=200)
    slug: str | None = Field(None, max_length=120, pattern=SLUG)
    type: FeedType = "blog"
    shortDescription: str = Field("", max_length=500)
    content: str = Field("", max_length=200_000)
    featuredImage: ImageRef | None = None
    attachments: list[str] = Field(default_factory=list, max_length=20)
    tags: list[str] = Field(default_factory=list, max_length=20)
    category: str = Field("", max_length=60)
    seoTitle: str = Field("", max_length=70)
    seoDescription: str = Field("", max_length=170)
    # Event fields (used for type event / event_report)
    startAt: datetime | None = None
    endAt: datetime | None = None
    timezone: str = Field("", max_length=60)
    venue: str = Field("", max_length=200)
    meetingUrl: str = Field("", max_length=500)
    registrationUrl: str = Field("", max_length=500)
    organizer: str = Field("", max_length=120)
    capacity: int | None = Field(None, ge=0, le=1_000_000)
    eventStatus: EventStatus | None = None

    @field_validator("tags")
    @classmethod
    def _tags(cls, v: list[str]) -> list[str]:
        out = []
        for t in v:
            t = t.strip()
            if not t:
                continue
            if len(t) > 40:
                raise ValueError("Tags are at most 40 characters.")
            if t.lower() not in [x.lower() for x in out]:
                out.append(t)
        return out

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str) -> str:
        if v:
            try:
                ZoneInfo(v)
            except (ZoneInfoNotFoundError, ValueError) as exc:
                raise ValueError("Unknown time zone.") from exc
        return v

    @field_validator("meetingUrl", "registrationUrl")
    @classmethod
    def _url(cls, v: str) -> str:
        return _https(v)

    @model_validator(mode="after")
    def _dates(self):
        if self.startAt and self.endAt and self.endAt < self.startAt:
            raise ValueError("The event can't end before it starts.")
        return self


class FeedCreate(FeedFields):
    pass


class FeedPatch(FeedFields):
    title: str | None = Field(None, min_length=1, max_length=200)  # type: ignore[assignment]
    type: FeedType | None = None  # type: ignore[assignment]


class ScheduleIn(ApiModel):
    scheduledAt: datetime


class PreviewIn(ApiModel):
    content: str = Field("", max_length=200_000)


class BulkIn(ApiModel):
    ids: list[str] = Field(min_length=1, max_length=100)
    action: Literal["publish", "unpublish", "archive", "delete"]
