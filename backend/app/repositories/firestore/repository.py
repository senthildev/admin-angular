"""Cloud Firestore implementation (default provider).

Admin SDK access bypasses security rules, so authorization happens in the services before any
call reaches this layer. Writes only touch the fields they are given (merge), which keeps
documents shared with other clients (e.g. the mobile app's `users/{uid}`) intact.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterable
from typing import Any

from google.api_core.exceptions import AlreadyExists
from google.cloud import firestore as gcf
from google.cloud.firestore_v1.base_query import FieldFilter

from app.core.exceptions import NotFound
from app.repositories.base import Filter, ListQuery, Page

_OPS = {"==": "==", "!=": "!=", "in": "in", ">=": ">=", "<=": "<=", ">": ">", "<": "<",
        "array_contains": "array_contains"}


def _clean(doc_id: str, data: dict | None) -> dict | None:
    if data is None:
        return None
    return {**data, "id": doc_id}


class FirestoreRepository:
    def __init__(self, client: gcf.Client, collection: str, transaction: Any = None):
        self.client = client
        self.collection = collection
        self._col = client.collection(collection)
        self._tx = transaction

    def _query(self, filters: list[Filter] | None):
        q = self._col
        for f in filters or []:
            q = q.where(filter=FieldFilter(f.field, _OPS[f.op], f.value))
        return q

    def get(self, doc_id: str) -> dict | None:
        snap = self._col.document(doc_id).get(transaction=self._tx) if self._tx else self._col.document(doc_id).get()
        return _clean(snap.id, snap.to_dict()) if snap.exists else None

    def get_many(self, ids: Iterable[str]) -> list[dict]:
        refs = [self._col.document(i) for i in dict.fromkeys(ids) if i]
        if not refs:
            return []
        return [_clean(s.id, s.to_dict()) for s in self.client.get_all(refs) if s.exists]

    def list(self, query: ListQuery) -> Page:
        base = self._query(query.filters)
        total = self._count(base)
        q = base
        if query.order_by:
            q = q.order_by(query.order_by, direction=gcf.Query.DESCENDING if query.descending else gcf.Query.ASCENDING)
        offset = max(0, (query.page - 1) * query.page_size)
        if offset:
            q = q.offset(offset)
        docs = q.limit(query.page_size).stream()
        return Page([_clean(d.id, d.to_dict()) for d in docs], total, query.page, query.page_size)

    def scan(self, filters=None, order_by=None, descending=False, limit=500) -> list[dict]:
        q = self._query(filters)
        if order_by:
            q = q.order_by(order_by, direction=gcf.Query.DESCENDING if descending else gcf.Query.ASCENDING)
        return [_clean(d.id, d.to_dict()) for d in q.limit(limit).stream()]

    @staticmethod
    def _count(q) -> int:
        result = q.count().get()
        return int(result[0][0].value) if result else 0

    def count(self, filters: list[Filter] | None = None) -> int:
        return self._count(self._query(filters))

    def create(self, data: dict, doc_id: str | None = None) -> dict:
        doc_id = doc_id or uuid.uuid4().hex
        ref = self._col.document(doc_id)
        payload = {**data, "createdAt": gcf.SERVER_TIMESTAMP, "updatedAt": gcf.SERVER_TIMESTAMP}
        payload.pop("id", None)
        if self._tx:
            self._tx.create(ref, payload)
            return {**data, "id": doc_id}
        ref.create(payload)
        return _clean(doc_id, ref.get().to_dict())  # type: ignore[return-value]

    def create_if_absent(self, doc_id: str, data: dict) -> bool:
        try:
            self._col.document(doc_id).create({**data, "createdAt": gcf.SERVER_TIMESTAMP, "updatedAt": gcf.SERVER_TIMESTAMP})
            return True
        except AlreadyExists:
            return False

    def update(self, doc_id: str, data: dict) -> dict:
        ref = self._col.document(doc_id)
        payload = {k: v for k, v in data.items() if k not in ("id", "createdAt")}
        payload["updatedAt"] = gcf.SERVER_TIMESTAMP
        if self._tx:
            self._tx.set(ref, payload, merge=True)
            return {**data, "id": doc_id}
        if not ref.get().exists:
            raise NotFound(f"{self.collection} record not found.")
        ref.set(payload, merge=True)
        return _clean(doc_id, ref.get().to_dict())  # type: ignore[return-value]

    def upsert(self, doc_id: str, data: dict) -> dict:
        ref = self._col.document(doc_id)
        payload = {k: v for k, v in data.items() if k != "id"}
        payload["updatedAt"] = gcf.SERVER_TIMESTAMP
        if self._tx:
            self._tx.set(ref, payload, merge=True)
            return {**data, "id": doc_id}
        snap = ref.get()
        if not snap.exists or "createdAt" not in (snap.to_dict() or {}):
            payload.setdefault("createdAt", gcf.SERVER_TIMESTAMP)
        ref.set(payload, merge=True)
        return _clean(doc_id, ref.get().to_dict())  # type: ignore[return-value]

    def delete(self, doc_id: str) -> None:
        ref = self._col.document(doc_id)
        if self._tx:
            self._tx.delete(ref)
        else:
            ref.delete()

    def increment(self, doc_id: str, field_name: str, amount: int | float = 1) -> None:
        self._col.document(doc_id).set({field_name: gcf.Increment(amount), "updatedAt": gcf.SERVER_TIMESTAMP}, merge=True)


class FirestoreDatabase:
    def __init__(self, client: gcf.Client):
        self.client = client

    def repo(self, collection: str) -> FirestoreRepository:
        return FirestoreRepository(self.client, collection)

    def transaction(self, fn: Callable[[Any], Any]) -> Any:
        tx = self.client.transaction()

        @gcf.transactional
        def run(transaction):
            return fn(_TxDatabase(self.client, transaction))

        return run(tx)

    def health(self) -> bool:
        list(self.client.collection("systemSettings").limit(1).stream())
        return True


class _TxDatabase:
    def __init__(self, client: gcf.Client, tx: Any):
        self.client, self.tx = client, tx

    def repo(self, collection: str) -> FirestoreRepository:
        return FirestoreRepository(self.client, collection, transaction=self.tx)
