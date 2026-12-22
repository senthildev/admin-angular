from datetime import datetime
from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class ApiModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid", str_strip_whitespace=True)


class Pagination(BaseModel):
    page: int
    page_size: int
    total_items: int
    total_pages: int


class PageResponse(BaseModel, Generic[T]):
    items: list[T]
    pagination: Pagination


def page_response(page) -> dict:
    return {"items": page.items, "pagination": {"page": page.page, "page_size": page.page_size,
                                                "total_items": page.total, "total_pages": page.total_pages}}


class PageParams(BaseModel):
    page: int = Field(1, ge=1, le=10_000)
    page_size: int = Field(20, ge=1, le=100)


class Ok(BaseModel):
    ok: bool = True


class Timestamped(BaseModel):
    createdAt: datetime | None = None
    updatedAt: datetime | None = None
