"""PostgreSQL implementation (alternative provider, `DATABASE_PROVIDER=postgresql`).

Each collection is a partition of one `documents` table: `(collection, id)` primary key, the
document in a JSONB column, server timestamps in typed columns. Tables are created by the
Alembic migration in `migrations/` (or `create_all` in tests).

Differences from Firestore (see docs/database.md):
- Transactions are real SQL transactions (SERIALIZABLE not required: every write is a single
  statement or runs inside `Database.transaction`).
- Filters on JSON fields use the GIN index on `data`; equality on hot fields is fast, range
  queries on JSON fields scan the collection partition.
- The same code runs on SQLite (JSON1) for unit tests.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable, Iterable
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    Index,
    MetaData,
    String,
    Table,
    and_,
    create_engine,
    exists,
    func,
    insert,
    select,
    text,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import NotFound
from app.repositories.base import Filter, ListQuery, Page, now

metadata = MetaData()

documents = Table(
    "documents",
    metadata,
    Column("collection", String(120), primary_key=True),
    Column("id", String(200), primary_key=True),
    Column("data", JSON().with_variant(JSONB(), "postgresql"), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Index("ix_documents_collection_updated", "collection", "updated_at"),
)


def _encode(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _encode(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_encode(v) for v in value]
    return value


def _decode(value: Any, key: str = "") -> Any:
    if isinstance(value, str) and key.endswith("At") and len(value) >= 19:
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return value
    if isinstance(value, dict):
        return {k: _decode(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [_decode(v) for v in value]
    return value


class PostgresRepository:
    def __init__(self, engine: Engine, collection: str, conn: Connection | None = None):
        self.engine = engine
        self.collection = collection
        self._conn = conn
        self._sqlite = engine.dialect.name == "sqlite"

    # -- helpers ---------------------------------------------------------------------------
    def _run(self, fn: Callable[[Connection], Any]) -> Any:
        if self._conn is not None:
            return fn(self._conn)
        with self.engine.begin() as conn:
            return fn(conn)

    def _field(self, name: str):
        if name in ("createdAt", "updatedAt"):
            return documents.c.created_at if name == "createdAt" else documents.c.updated_at
        if self._sqlite:
            return func.json_extract(documents.c.data, f"$.{name}")
        return documents.c.data[name]

    def _scalar(self, name: str, value: Any):
        """Comparable expression for a JSON field and a Python value."""
        if name in ("createdAt", "updatedAt"):
            return self._field(name), value
        if self._sqlite:
            return self._field(name), _encode(value)
        col = documents.c.data[name]
        if isinstance(value, bool):
            return col.as_boolean(), value
        if isinstance(value, int | float):
            return col.as_float(), value
        return col.as_string(), _encode(value)

    def _where(self, filters: list[Filter] | None):
        clauses = [documents.c.collection == self.collection]
        for f in filters or []:
            if f.op == "array_contains":
                if self._sqlite:
                    clauses.append(exists(
                        select(text("1")).select_from(func.json_each(documents.c.data, f"$.{f.field}"))
                        .where(text("json_each.value = :v").bindparams(v=_encode(f.value)))
                    ))
                else:
                    clauses.append(documents.c.data[f.field].contains([_encode(f.value)]))
                continue
            col, val = self._scalar(f.field, f.value)
            match f.op:
                case "==": clauses.append(col == val)
                case "!=": clauses.append(col != val)
                case "in": clauses.append(col.in_([_encode(v) for v in f.value]))
                case ">=": clauses.append(col >= val)
                case "<=": clauses.append(col <= val)
                case ">": clauses.append(col > val)
                case "<": clauses.append(col < val)
        return and_(*clauses)

    def _row(self, row) -> dict:
        data = row.data if isinstance(row.data, dict) else json.loads(row.data)
        out = _decode(data)
        out.update(id=row.id, createdAt=row.created_at, updatedAt=row.updated_at)
        return out

    # -- Repository ------------------------------------------------------------------------
    def get(self, doc_id: str) -> dict | None:
        def q(conn):
            row = conn.execute(select(documents).where(
                documents.c.collection == self.collection, documents.c.id == doc_id)).first()
            return self._row(row) if row else None
        return self._run(q)

    def get_many(self, ids: Iterable[str]) -> list[dict]:
        ids = list(dict.fromkeys(i for i in ids if i))
        if not ids:
            return []
        return self._run(lambda c: [self._row(r) for r in c.execute(select(documents).where(
            documents.c.collection == self.collection, documents.c.id.in_(ids)))])

    def _ordered(self, stmt, order_by, descending):
        if order_by:
            col = self._field(order_by)
            stmt = stmt.order_by(col.desc() if descending else col.asc(), documents.c.id)
        return stmt

    def list(self, query: ListQuery) -> Page:
        where = self._where(query.filters)

        def q(conn):
            total = conn.execute(select(func.count()).select_from(documents).where(where)).scalar_one()
            stmt = self._ordered(select(documents).where(where), query.order_by, query.descending)
            stmt = stmt.limit(query.page_size).offset(max(0, (query.page - 1) * query.page_size))
            return Page([self._row(r) for r in conn.execute(stmt)], int(total), query.page, query.page_size)
        return self._run(q)

    def scan(self, filters=None, order_by=None, descending=False, limit=500) -> list[dict]:
        stmt = self._ordered(select(documents).where(self._where(filters)), order_by, descending).limit(limit)
        return self._run(lambda c: [self._row(r) for r in c.execute(stmt)])

    def count(self, filters: list[Filter] | None = None) -> int:
        return int(self._run(lambda c: c.execute(
            select(func.count()).select_from(documents).where(self._where(filters))).scalar_one()))

    def create(self, data: dict, doc_id: str | None = None) -> dict:
        doc_id = doc_id or uuid.uuid4().hex
        ts = now()
        payload = _encode({k: v for k, v in data.items() if k not in ("id", "createdAt", "updatedAt")})

        def q(conn):
            conn.execute(insert(documents).values(collection=self.collection, id=doc_id, data=payload,
                                                  created_at=ts, updated_at=ts))
        self._run(q)
        return {**data, "id": doc_id, "createdAt": ts, "updatedAt": ts}

    def create_if_absent(self, doc_id: str, data: dict) -> bool:
        try:
            self.create(data, doc_id)
            return True
        except IntegrityError:
            return False

    def update(self, doc_id: str, data: dict) -> dict:
        def q(conn):
            row = conn.execute(select(documents).where(
                documents.c.collection == self.collection, documents.c.id == doc_id).with_for_update()
                if not self._sqlite else select(documents).where(
                documents.c.collection == self.collection, documents.c.id == doc_id)).first()
            if not row:
                raise NotFound(f"{self.collection} record not found.")
            current = row.data if isinstance(row.data, dict) else json.loads(row.data)
            merged = {**current, **_encode({k: v for k, v in data.items() if k not in ("id", "createdAt", "updatedAt")})}
            ts = now()
            conn.execute(update(documents).where(documents.c.collection == self.collection, documents.c.id == doc_id)
                         .values(data=merged, updated_at=ts))
            out = _decode(merged)
            out.update(id=doc_id, createdAt=row.created_at, updatedAt=ts)
            return out
        return self._run(q)

    def upsert(self, doc_id: str, data: dict) -> dict:
        try:
            return self.update(doc_id, data)
        except NotFound:
            return self.create(data, doc_id)

    def delete(self, doc_id: str) -> None:
        from sqlalchemy import delete
        self._run(lambda c: c.execute(delete(documents).where(
            documents.c.collection == self.collection, documents.c.id == doc_id)))

    def increment(self, doc_id: str, field_name: str, amount: int | float = 1) -> None:
        current = self.get(doc_id)
        value = (current or {}).get(field_name, 0) or 0
        self.upsert(doc_id, {field_name: value + amount})


class PostgresDatabase:
    def __init__(self, url: str, *, create_tables: bool = False):
        kwargs: dict[str, Any] = {"pool_pre_ping": True}
        if not url.startswith("sqlite"):
            kwargs.update(pool_size=5, max_overflow=5)
        self.engine = create_engine(url, **kwargs)
        if create_tables:
            metadata.create_all(self.engine)

    def repo(self, collection: str) -> PostgresRepository:
        return PostgresRepository(self.engine, collection)

    def transaction(self, fn: Callable[[Any], Any]) -> Any:
        with self.engine.begin() as conn:
            return fn(_TxDatabase(self.engine, conn))

    def health(self) -> bool:
        with self.engine.connect() as conn:
            conn.execute(text("select 1"))
        return True


class _TxDatabase:
    def __init__(self, engine: Engine, conn: Connection):
        self.engine, self.conn = engine, conn

    def repo(self, collection: str) -> PostgresRepository:
        return PostgresRepository(self.engine, collection, conn=self.conn)
