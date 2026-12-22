from tests.conftest import API, install_console


def test_permission_catalog_and_roles(client):
    h = install_console(client)
    h.pop("uid")
    cat = client.get(f"{API}/permissions", headers=h).json()
    assert any(m["id"] == "users" and "export" in m["actions"] for m in cat["modules"])
    roles = client.get(f"{API}/roles", headers=h).json()["items"]
    sa = next(r for r in roles if r["id"] == "super_admin")
    assert sa["userCount"] == 1 and sa["editable"] is False


def test_role_crud_and_protection(client):
    h = install_console(client)
    h.pop("uid")
    r = client.post(f"{API}/roles", json={"id": "moderator", "name": "Moderator", "permissions": ["dashboard.view", "feeds.view"], "rank": 20}, headers=h)
    assert r.status_code == 201
    r = client.patch(f"{API}/roles/moderator", json={"permissions": ["dashboard.view", "feeds.view", "feeds.edit"]}, headers=h)
    assert r.json()["permissions"] == ["dashboard.view", "feeds.view", "feeds.edit"]
    assert client.patch(f"{API}/roles/moderator", json={"permissions": ["nope.view"]}, headers=h).status_code == 422
    assert client.patch(f"{API}/roles/super_admin", json={"name": "X"}, headers=h).json()["error"]["code"] == "protected_role"
    assert client.delete(f"{API}/roles/editor", headers=h).json()["error"]["code"] == "protected_role"
    assert client.delete(f"{API}/roles/moderator", headers=h).json()["ok"]


def test_role_in_use_cannot_be_deleted(client):
    h = install_console(client)
    h.pop("uid")
    client.post(f"{API}/roles", json={"id": "moderator", "name": "Moderator", "permissions": ["dashboard.view"], "rank": 20}, headers=h)
    client.post(f"{API}/users", json={"displayName": "M", "email": "m@example.com", "role": "moderator"}, headers=h)
    assert client.delete(f"{API}/roles/moderator", headers=h).json()["error"]["code"] == "role_in_use"
