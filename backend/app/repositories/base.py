"""Database-agnostic document repository.

Services talk to `Repository` only; `DATABASE_PROVIDER` picks the implementation
(Firestore by default, PostgreSQL as the alternative). Exactly one provider is the source of
truth: the factory fails loudly instead of falling back.

Documents are plain dicts with a string `id`. `createdAt` / `updatedAt` are set by the
repository (server time). Queries are built from a closed set of operators, and services
allow-list the fields they filter and sort on, so the browser can never send raw queries.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, Protocol

Op = Literal["==", "!=", "in", ">=", "<=", ">", "<", "array_contains"]


@dataclass(frozen=True)
class Filter:
    field: str
    op: Op
    value: Any


@dataclass
class ListQuery:
    filters: list[Filter] = field(default_factory=list)
    order_by: str | None = None
    descending: bool = False
    page: int = 1
    page_size: int = 20
    #: Upper bound for internal scans (exports, backups, search).
    limit: int | None = None


@dataclass
class Page:
    items: list[dict]
    total: int
    page: int
    page_size: int

    @property
    def total_pages(self) -> int:
        return (self.total + self.page_size - 1) // self.page_size if self.page_size else 0


class Repository(Protocol):
    collection: str

    def get(self, doc_id: str) -> dict | None: ...

    def get_many(self, ids: Iterable[str]) -> list[dict]: ...

    def list(self, query: ListQuery) -> Page: ...

    def scan(self, filters: list[Filter] | None = None, order_by: str | None = None,
             descending: bool = False, limit: int = 500) -> list[dict]: ...

    def count(self, filters: list[Filter] | None = None) -> int: ...

    def create(self, data: dict, doc_id: str | None = None) -> dict: ...

    def create_if_absent(self, doc_id: str, data: dict) -> bool: ...

    def update(self, doc_id: str, data: dict) -> dict: ...

    def upsert(self, doc_id: str, data: dict) -> dict: ...

    def delete(self, doc_id: str) -> None: ...

    def increment(self, doc_id: str, field_name: str, amount: int | float = 1) -> None: ...


class Database(Protocol):
    def repo(self, collection: str) -> Repository: ...

    def transaction(self, fn: Callable[[Database], Any]) -> Any: ...

    def health(self) -> bool: ...


def now() -> datetime:
    from datetime import UTC

    return datetime.now(UTC)
