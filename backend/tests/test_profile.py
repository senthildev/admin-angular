import pytest

from app.services import security as sec
from tests.conftest import ADMIN, API, install_console


@pytest.fixture(autouse=True)
def reset_limiter():
    from app.services.rate_limit import memory_limiter
    memory_limiter._hits.clear()
    yield
    memory_limiter._hits.clear()


@pytest.fixture
def outbox(monkeypatch):
    sent = {"email": [], "sms": []}
    monkeypatch.setattr(sec, "deliver_email", lambda db, **kw: sent["email"].append(kw))
    monkeypatch.setattr(sec, "deliver_sms", lambda db, **kw: sent["sms"].append(kw))
    return sent


@pytest.fixture
def h(client):
    h = install_console(client)
    h.pop("uid")
    return h


def test_get_and_update_profile(client, h, db):
    p = client.get(f"{API}/profile", headers=h).json()
    assert p["username"] == "owner" and p["email"] == ADMIN["email"]
    r = client.patch(f"{API}/profile", headers=h, json={"displayName": "Olivia O.", "city": "x"})
    assert r.status_code == 422  # unknown fields rejected
    r = client.patch(f"{API}/profile", headers=h, json={"displayName": "Olivia O.", "timezone": "Asia/Kolkata",
                                                         "country": "India", "postalCode": "600001"})
    assert r.status_code == 200 and r.json()["timezone"] == "Asia/Kolkata"
    assert client.patch(f"{API}/profile", headers=h, json={"timezone": "Mars/Base"}).status_code == 422


def test_profile_update_keeps_mobile_app_fields(client, h, db):
    uid = client.get(f"{API}/auth/me", headers=h).json()["uid"]
    db.repo("users").upsert(uid, {"xp": 420, "coins": 9})
    client.patch(f"{API}/profile", headers=h, json={"displayName": "New Name"})
    doc = db.repo("users").get(uid)
    assert doc["xp"] == 420 and doc["coins"] == 9 and doc["displayName"] == "New Name"


def test_username_rename_is_unique_and_atomic(client, h, db, identity):
    other = identity.create_user(email="b@example.com", password="x")
    db.repo("usernames").create({"uid": other.uid}, "taken")
    r = client.patch(f"{API}/profile", headers=h, json={"username": "taken"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "username_taken"
    assert client.patch(f"{API}/profile", headers=h, json={"username": "olivia"}).status_code == 200
    assert db.repo("usernames").get("owner") is None and db.repo("usernames").get("olivia")
    # login works with the new username
    assert client.post(f"{API}/auth/login", json={"identifier": "olivia", "password": ADMIN["password"]}).status_code == 200


def test_phone_cannot_be_changed_without_otp(client, h):
    r = client.patch(f"{API}/profile", headers=h, json={"phone": "+919876543210"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "phone_requires_verification"


def test_preferences_never_touch_system_theme(client, h, db):
    before = client.get(f"{API}/site/public").json()["theme"]
    r = client.patch(f"{API}/profile/preferences", headers=h, json={"theme": "dark"})
    assert r.json()["preferences"]["theme"] == "dark"
    assert client.get(f"{API}/site/public").json()["theme"] == before
    assert client.get(f"{API}/auth/me", headers=h).json()["preferences"]["theme"] == "dark"


def test_photo_upload_validates_bytes(client, h, uploads):
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 100
    r = client.post(f"{API}/profile/photo", headers=h, files={"file": ("a.png", png, "image/png")})
    assert r.status_code == 200 and r.json()["photoURL"].startswith("http")
    r = client.post(f"{API}/profile/photo", headers=h, files={"file": ("a.png", b"<svg onload=x>", "image/png")})
    assert r.status_code == 422


def test_email_change_requires_confirmation_link(client, h, outbox, identity):
    r = client.post(f"{API}/profile/email", headers=h, json={"email": "new@example.com", "password": "wrong"})
    assert r.status_code == 401
    r = client.post(f"{API}/profile/email", headers=h, json={"email": "new@example.com", "password": ADMIN["password"]})
    assert r.status_code == 200 and outbox["email"][0]["to"] == "new@example.com"
    assert client.get(f"{API}/profile", headers=h).json()["email"] == ADMIN["email"]  # not applied yet
    token = outbox["email"][0]["text"].split("confirmEmail=")[1].split()[0]
    assert client.post(f"{API}/profile/email/confirm", headers=h, json={"token": "x" * 30}).status_code == 422
    r = client.post(f"{API}/profile/email/confirm", headers=h, json={"token": token})
    assert r.status_code == 200 and r.json()["email"] == "new@example.com"
    assert identity.get_user_by_email("new@example.com")


def test_last_super_admin_cannot_deactivate(client, h):
    r = client.post(f"{API}/profile/deactivate", headers=h, json={"password": ADMIN["password"], "confirm": "DEACTIVATE"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "last_super_admin"


def test_deactivate_disables_account(client, h, db, identity):
    u = identity.create_user(email="ed@example.com", password="Ed1tor!Passw0rd")
    db.repo("users").upsert(u.uid, {"role": "editor", "status": "active", "email": "ed@example.com"})
    eh = {"Authorization": f"Bearer token:{u.uid}"}
    assert client.post(f"{API}/profile/deactivate", headers=eh, json={"password": "Ed1tor!Passw0rd", "confirm": "nope"}).status_code == 422
    r = client.post(f"{API}/profile/deactivate", headers=eh, json={"password": "Ed1tor!Passw0rd", "confirm": "DEACTIVATE"})
    assert r.status_code == 200
    assert identity.users[u.uid].disabled and u.uid in identity.revoked
    assert db.repo("users").get(u.uid)["status"] == "inactive"
