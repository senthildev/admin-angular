"""One contract, two providers: the same tests run against the PostgreSQL implementation (on
SQLite) and, when FIRESTORE_EMULATOR_HOST is set, against the Firestore emulator."""

import os
import uuid

import pytest

from app.repositories.base import Filter, ListQuery
from app.repositories.postgresql.repository import PostgresDatabase


def _firestore():
    if not os.environ.get("FIRESTORE_EMULATOR_HOST"):
        pytest.skip("Firestore emulator not running")
    from google.auth.credentials import AnonymousCredentials
    from google.cloud import firestore

    from app.repositories.firestore.repository import FirestoreDatabase
    return FirestoreDatabase(firestore.Client(project="demo-admin", credentials=AnonymousCredentials()))


@pytest.fixture(params=["sql", pytest.param("firestore", marks=pytest.mark.integration)])
def database(request, tmp_path):
    if request.param == "sql":
        return PostgresDatabase(f"sqlite:///{tmp_path}/r.db", create_tables=True)
    return _firestore()


@pytest.fixture
def repo(database):
    return database.repo(f"contract_{uuid.uuid4().hex[:8]}")


def test_create_get_update_delete(repo):
    doc = repo.create({"name": "Ada", "score": 3, "tags": ["a", "b"]})
    assert repo.get(doc["id"])["name"] == "Ada"
    updated = repo.update(doc["id"], {"score": 5})
    assert updated["score"] == 5 and updated["name"] == "Ada"  # merge, not replace
    assert updated["createdAt"] and updated["updatedAt"]
    repo.delete(doc["id"])
    assert repo.get(doc["id"]) is None


def test_create_if_absent_is_atomic(repo):
    assert repo.create_if_absent("lock", {"v": 1}) is True
    assert repo.create_if_absent("lock", {"v": 2}) is False
    assert repo.get("lock")["v"] == 1


def test_filters_sort_pagination_and_count(repo):
    for i in range(25):
        repo.create({"n": i, "even": i % 2 == 0, "group": "x" if i < 10 else "y", "tags": [f"t{i % 3}"]}, f"d{i:02d}")
    page = repo.list(ListQuery(filters=[Filter("group", "==", "y")], order_by="n", descending=True, page=2, page_size=5))
    assert page.total == 15 and page.total_pages == 3
    assert [d["n"] for d in page.items] == [19, 18, 17, 16, 15]
    assert repo.count([Filter("even", "==", True)]) == 13
    assert repo.count([Filter("n", ">=", 20)]) == 5
    assert repo.count([Filter("tags", "array_contains", "t1")]) == 8
    assert repo.count([Filter("group", "in", ["x"])]) == 10


def test_upsert_and_increment(repo):
    repo.upsert("c", {"hits": 1})
    repo.increment("c", "hits", 2)
    assert repo.get("c")["hits"] == 3


def test_transaction(database):
    name = f"tx_{uuid.uuid4().hex[:8]}"
    database.repo(name).create({"v": 1}, "a")

    def fn(t):
        r = t.repo(name)
        doc = r.get("a")
        r.update("a", {"v": doc["v"] + 1})

    database.transaction(fn)
    assert database.repo(name).get("a")["v"] == 2
