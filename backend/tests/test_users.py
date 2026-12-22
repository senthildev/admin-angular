from datetime import UTC, datetime, timedelta

import pytest

from app.repositories.base import Filter
from tests.conftest import API, install_console


@pytest.fixture
def admin(client):
    h = install_console(client)
    uid = h.pop("uid")
    return h, uid


def _create(client, h, **kw):
    body = {"displayName": "Asha Rao", "email": "asha@example.com", "username": "asha", "phone": "+91 98765 43210",
            "gender": "female", "role": "editor", **kw}
    return client.post(f"{API}/users", json=body, headers=h)


def test_create_list_search_and_summary(client, admin, identity):
    h, _ = admin
    r = _create(client, h)
    assert r.status_code == 201, r.text
    u = r.json()
    assert u["role"] == "editor" and identity.claims[u["id"]] == {"role": "editor"}
    _create(client, h, displayName="Ravi Kumar", email="ravi@example.com", username="ravi", phone="", gender="male", role="user")
    page = client.get(f"{API}/users", params={"q": "ash"}, headers=h).json()
    assert [x["email"] for x in page["items"]] == ["asha@example.com"]
    assert page["pagination"]["total_items"] == 1
    page = client.get(f"{API}/users", params={"gender": "male", "role": "user"}, headers=h).json()
    assert [x["email"] for x in page["items"]] == ["ravi@example.com"]
    s = client.get(f"{API}/users/summary", headers=h).json()
    assert s["total"] == 3 and s["female"] == 1 and s["male"] == 1 and s["active"] == 3
    assert s["phoneVerified"] == 0  # an admin-entered phone is not a verified phone


def test_duplicates_are_rejected_with_field_errors(client, admin):
    h, _ = admin
    _create(client, h)
    r = _create(client, h, username="other")
    assert r.status_code == 409 and r.json()["error"]["code"] == "email_exists"
    r = _create(client, h, email="new@example.com")
    assert r.json()["error"]["code"] == "username_exists"
    assert r.json()["error"]["details"][0]["field"] == "username"
    r = _create(client, h, email="new2@example.com", username="new2")
    assert r.json()["error"]["code"] == "phone_exists"


def test_invite_sends_password_reset(client, admin, identity):
    h, _ = admin
    _create(client, h, password="")
    assert identity.resets == ["asha@example.com"]


def test_sort_allow_list(client, admin):
    h, _ = admin
    r = client.get(f"{API}/users", params={"sort": "searchTokens"}, headers=h)
    assert r.status_code == 422


def test_patch_only_admin_fields_and_keeps_app_fields(client, admin, db):
    h, _ = admin
    uid = _create(client, h).json()["id"]
    db.repo("users").update(uid, {"xp": 420, "coins": 9, "profileRevision": 3})  # mobile-app fields
    r = client.patch(f"{API}/users/{uid}", json={"displayName": "Asha R", "country": "India"}, headers=h)
    assert r.status_code == 200 and r.json()["displayName"] == "Asha R"
    doc = db.repo("users").get(uid)
    assert doc["xp"] == 420 and doc["coins"] == 9 and doc["country"] == "India"
    assert client.patch(f"{API}/users/{uid}", json={"emailVerified": True}, headers=h).status_code == 422
    assert client.patch(f"{API}/users/{uid}", json={"role": "super_admin"}, headers=h).status_code == 422


def test_username_change_moves_mapping(client, admin, db):
    h, _ = admin
    uid = _create(client, h).json()["id"]
    client.patch(f"{API}/users/{uid}", json={"username": "asha.r"}, headers=h)
    assert db.repo("usernames").get("asha") is None and db.repo("usernames").get("asha.r")["uid"] == uid


def test_deactivate_revokes_and_notifies(client, admin, identity, db):
    h, _ = admin
    uid = _create(client, h).json()["id"]
    r = client.post(f"{API}/users/{uid}/status", json={"status": "inactive"}, headers=h)
    assert r.json()["status"] == "inactive" and identity.users[uid].disabled and uid in identity.revoked
    assert db.repo("notifications").count([Filter("title", "==", "User deactivated")]) == 1
    client.post(f"{API}/users/{uid}/status", json={"status": "active"}, headers=h)
    assert identity.users[uid].disabled is False


def test_cannot_act_on_self_or_last_super_admin(client, admin):
    h, me = admin
    assert client.post(f"{API}/users/{me}/status", json={"status": "inactive"}, headers=h).status_code == 403
    assert client.post(f"{API}/users/{me}/role", json={"role": "user"}, headers=h).status_code == 403
    assert client.delete(f"{API}/users/{me}", headers=h).status_code == 403


def test_last_super_admin_protected(client, admin, identity, db):
    h, me = admin
    other = _create(client, h, role="super_admin").json()["id"]
    # Two super admins: demoting the other is fine; it then can't demote me as the last one.
    assert client.post(f"{API}/users/{other}/role", json={"role": "admin"}, headers=h).status_code == 200
    db.repo("users").update(me, {"status": "inactive"})
    db.repo("users").update(me, {"status": "active"})
    from app.services.users_admin import _guard_last_super
    from app.core.exceptions import Conflict
    with pytest.raises(Conflict):
        _guard_last_super(db, db.repo("users").get(me))


def test_role_escalation_guard(client, admin, identity, db):
    h, _ = admin
    support = _create(client, h, role="admin").json()["id"]
    from app.services import sessions
    s = sessions.create(db, support, user_agent="pytest", ip="1.1.1.1", mfa_verified=True, method="password")
    sh = {"Authorization": f"Bearer token:{support}", "X-Session-Id": s["id"]}
    target = _create(client, h, email="t@example.com", username="tee", phone="", role="user").json()["id"]
    r = client.post(f"{API}/users/{target}/role", json={"role": "super_admin"}, headers=sh)
    assert r.status_code == 403 and r.json()["error"]["code"] == "privilege_escalation"
    assert client.post(f"{API}/users/{target}/role", json={"role": "editor"}, headers=sh).status_code == 200


def test_delete_soft_deletes_and_keeps_app_fields(client, admin, identity, db):
    h, _ = admin
    uid = _create(client, h).json()["id"]
    db.repo("users").update(uid, {"xp": 50})
    assert client.delete(f"{API}/users/{uid}", headers=h).json()["ok"]
    doc = db.repo("users").get(uid)
    assert doc["status"] == "deleted" and doc["email"] == "" and doc["xp"] == 50 and uid not in identity.users
    assert client.get(f"{API}/users/{uid}", headers=h).status_code == 404
    assert db.repo("usernames").get("asha") is None


def test_bulk_and_export(client, admin):
    h, me = admin
    ids = [_create(client, h, email=f"u{i}@example.com", username=f"user{i}", phone="", role="user").json()["id"] for i in range(3)]
    r = client.post(f"{API}/users/bulk", json={"action": "deactivate", "ids": [*ids, me]}, headers=h).json()
    assert sorted(r["done"]) == sorted(ids) and r["failed"][0]["id"] == me
    csv = client.get(f"{API}/users/export", params={"status": "inactive"}, headers=h)
    assert csv.status_code == 200 and csv.text.count("\n") == 4 and "u0@example.com" in csv.text


def test_csv_neutralises_formulas():
    from app.services.users_admin import _csv_safe
    assert _csv_safe("=HYPERLINK()") == "'=HYPERLINK()"


def test_detail_reads_verification_from_auth(client, admin, identity, db):
    h, _ = admin
    uid = _create(client, h).json()["id"]
    identity.users[uid].email_verified = True
    d = client.get(f"{API}/users/{uid}", headers=h).json()
    assert d["emailVerified"] is True and d["auth"]["providers"] == ["password"]
    assert db.repo("users").get(uid)["emailVerified"] is True
    assert any(a["action"] == "users.create" for a in d["activity"])


def test_sync_imports_auth_users_without_touching_app_fields(client, admin, identity, db):
    h, _ = admin
    u = identity.create_user(email="player@example.com", password="x" * 12, display_name="Player One")
    db.repo("users").upsert(u.uid, {"displayName": "Gamer", "xp": 120})  # written by the mobile app
    r = client.post(f"{API}/users/sync", headers=h).json()
    assert r["processed"] >= 2
    doc = db.repo("users").get(u.uid)
    assert doc["displayName"] == "Gamer" and doc["xp"] == 120 and doc["email"] == "player@example.com"
    assert doc["role"] == "user" and doc["status"] == "active" and doc["registeredAt"]


def test_notify_user_and_permissions(client, admin, identity, db):
    h, _ = admin
    uid = _create(client, h, role="analyst").json()["id"]
    assert client.post(f"{API}/users/{uid}/notify", json={"title": "Hello"}, headers=h).json()["ok"]
    from app.services import sessions
    s = sessions.create(db, uid, user_agent="pytest", ip="", mfa_verified=True, method="password")
    ah = {"Authorization": f"Bearer token:{uid}", "X-Session-Id": s["id"]}
    assert client.get(f"{API}/users", headers=ah).status_code == 200  # analyst: users.view
    assert client.post(f"{API}/users", json={"displayName": "x", "email": "x@example.com"}, headers=ah).status_code == 403
    assert client.get(f"{API}/notifications/unread-count", headers=ah).json()["count"] >= 1


def test_registration_date_filter(client, admin, db):
    h, _ = admin
    uid = _create(client, h).json()["id"]
    db.repo("users").update(uid, {"registeredAt": datetime.now(UTC) - timedelta(days=40)})
    today = datetime.now(UTC).date()
    page = client.get(f"{API}/users", params={"registeredFrom": str(today - timedelta(days=45)),
                                              "registeredTo": str(today - timedelta(days=35))}, headers=h).json()
    assert [x["id"] for x in page["items"]] == [uid]
