import pytest

from app.services import backups, tasks
from tests.conftest import ADMIN, API, install_console


@pytest.fixture(autouse=True)
def reset_limiter():
    from app.services.rate_limit import memory_limiter
    memory_limiter._hits.clear()
    yield
    memory_limiter._hits.clear()


@pytest.fixture
def h(client, db, monkeypatch, uploads):
    monkeypatch.setattr(tasks, "SYNC", True)
    monkeypatch.setattr(backups, "_database", lambda: db)
    h = install_console(client)
    h.pop("uid")
    return h


def test_create_backup_excludes_secrets(client, h, db, uploads):
    db.repo("channelConfigurations").upsert("email", {"provider": "smtp", "host": "smtp.test", "passwordRef": "s-1",
                                                       "passwordHint": "••••abcd", "apiKey": "LEAK"})
    db.repo("secrets").upsert("s-1", {"ciphertext": "zzz"})
    r = client.post(f"{API}/backups", headers=h, json={"scope": "configuration", "include": ["roles", "channel_metadata", "theme"]})
    assert r.status_code == 200
    b = client.get(f"{API}/backups/{r.json()['id']}", headers=h).json()
    assert b["status"] == "completed" and b["sha256"] and b["size"] > 0
    blob = uploads.objects[b["path"]]
    assert b"LEAK" not in blob and b"smtp.test" not in blob  # encrypted
    data = backups._decrypt(b["id"], blob)
    email = data["items"]["channel_metadata"]["email"]
    assert email["host"] == "smtp.test" and "passwordRef" not in email and "apiKey" not in email and "passwordHint" not in email


def test_application_items_need_application_scope(client, h):
    r = client.post(f"{API}/backups", headers=h, json={"scope": "configuration", "include": ["feeds"]})
    assert r.status_code == 422


def test_restore_requires_reauth_and_restores(client, h, db):
    bid = client.post(f"{API}/backups", headers=h, json={"scope": "configuration", "include": ["roles", "branding"]}).json()["id"]
    db.repo("roles").update("editor", {"name": "Changed"})
    s = client.get(f"{API}/settings/website", headers=h).json()
    s.pop("updatedAt", None)
    s["branding"]["name"] = "Different"
    client.put(f"{API}/settings/website", headers=h, json=s)
    assert client.post(f"{API}/backups/{bid}/restore", headers=h, json={"password": "bad", "confirm": "RESTORE"}).status_code == 401
    assert client.post(f"{API}/backups/{bid}/restore", headers=h, json={"password": ADMIN["password"], "confirm": "no"}).status_code == 422
    r = client.post(f"{API}/backups/{bid}/restore", headers=h, json={"password": ADMIN["password"], "confirm": "RESTORE"})
    assert r.status_code == 200 and r.json()["safetyBackupId"]
    assert db.repo("roles").get("editor")["name"] == "Editor"
    assert client.get(f"{API}/site/public").json()["branding"]["name"] == "Acme"


def test_tampered_backup_is_rejected(client, h, uploads):
    bid = client.post(f"{API}/backups", headers=h, json={"scope": "configuration", "include": ["roles"]}).json()["id"]
    b = client.get(f"{API}/backups/{bid}", headers=h).json()
    uploads.objects[b["path"]] = uploads.objects[b["path"]][:-1] + b"x"
    r = client.post(f"{API}/backups/{bid}/restore", headers=h, json={"password": ADMIN["password"], "confirm": "RESTORE"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "backup_integrity"
    assert client.get(f"{API}/backups/{bid}/download", headers=h).status_code == 422


def test_download_and_retention(client, h):
    client.put(f"{API}/backups/settings", headers=h, json={"retentionCount": 2})
    ids = [client.post(f"{API}/backups", headers=h, json={"scope": "configuration", "include": ["roles"]}).json()["id"] for _ in range(3)]
    listed = client.get(f"{API}/backups", headers=h).json()
    assert listed["pagination"]["total_items"] == 2
    d = client.get(f"{API}/backups/{ids[-1]}/download", headers=h)
    assert d.status_code == 200 and d.content.startswith(b"ADMB1") and "attachment" in d.headers["content-disposition"]
    r = client.delete(f"{API}/backups/{ids[-1]}", headers=h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "backup_retained"
    assert client.delete(f"{API}/backups/{ids[-2]}", headers=h).status_code == 200


def test_permissions(client, h, db, identity):
    u = identity.create_user(email="an@example.com", password="x")
    db.repo("users").upsert(u.uid, {"role": "analyst", "status": "active"})
    ah = {"Authorization": f"Bearer token:{u.uid}"}
    assert client.get(f"{API}/backups", headers=ah).status_code == 403
    assert client.post(f"{API}/backups", headers=ah, json={"scope": "configuration", "include": ["roles"]}).status_code == 403
