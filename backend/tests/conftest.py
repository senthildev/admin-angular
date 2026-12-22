import os

os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("FIREBASE_PROJECT_ID", "demo-admin")
os.environ.setdefault("ADMIN_SETUP_CODE", "setup-code-123456")

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.deps import db_dep, identity_dep
from app.main import create_app
from app.repositories.postgresql.repository import PostgresDatabase
from app.services import roles, storage
from tests.fakes import FakeIdentity, FakeUploader

WEB_CONFIG = {"apiKey": "AIzaFakeKey123", "authDomain": "demo-admin.firebaseapp.com", "projectId": "demo-admin",
              "storageBucket": "demo-admin.firebasestorage.app", "messagingSenderId": "123", "appId": "1:123:web:abc"}
ADMIN = {"email": "owner@example.com", "username": "owner", "password": "Str0ng!Passw0rd", "displayName": "Olivia Owner"}


@pytest.fixture
def db(tmp_path):
    roles.invalidate()
    return PostgresDatabase(f"sqlite:///{tmp_path}/test.db", create_tables=True)


@pytest.fixture
def identity():
    return FakeIdentity()


@pytest.fixture
def uploads(monkeypatch):
    fake = FakeUploader()
    monkeypatch.setattr(storage, "uploader", fake)
    return fake


@pytest.fixture
def client(db, identity, uploads):
    get_settings.cache_clear()
    from app.services.rate_limit import memory_limiter
    memory_limiter._hits.clear()  # every TestClient shares one "IP"; keep tests independent
    app = create_app()
    app.dependency_overrides[db_dep] = lambda: db
    app.dependency_overrides[identity_dep] = lambda: identity
    with TestClient(app) as c:
        yield c


API = "/admin/api/v1"


def install_console(client) -> dict:
    """Runs the whole first-run flow with the setup code; returns auth headers for the admin."""
    assert client.post(f"{API}/install/verify-config", json={"config": WEB_CONFIG}).json()["ok"]
    token = client.post(f"{API}/install/claim", json={"method": "setup_code", "code": "setup-code-123456"}).json()["installToken"]
    admin = client.post(f"{API}/install/admin", json={"installToken": token, **ADMIN}).json()
    client.post(f"{API}/install/branding", json={"installToken": token, "name": "Acme", "supportEmail": "help@acme.test"})
    assert client.post(f"{API}/install/complete", json={"installToken": token}).json()["installed"]
    login = client.post(f"{API}/auth/login", json={"identifier": "owner", "password": ADMIN["password"]}).json()
    return {"Authorization": f"Bearer token:{admin['uid']}", "X-Session-Id": login["sessionId"], "uid": admin["uid"]}


@pytest.fixture
def admin_headers(client):
    h = install_console(client)
    h.pop("uid")
    return h


def headers_for(uid: str) -> dict:
    return {"Authorization": f"Bearer token:{uid}"}
