"""Feature settings, API clients (client-credentials tokens) and the annotated API reference."""

import base64

from tests.conftest import API


# -- feature settings ---------------------------------------------------------------------------
def test_features_default_on_and_toggle(client, admin_headers):
    body = client.get(f"{API}/settings/features", headers=admin_headers).json()
    assert {f["id"] for f in body["features"]} >= {"payment", "subscription", "api"}
    assert all(f["enabled"] for f in body["features"])

    saved = client.put(f"{API}/settings/features", json={"enabled": {"payment": False, "subscription": False, "nope": False}},
                       headers=admin_headers).json()
    state = {f["id"]: f["enabled"] for f in saved["features"]}
    assert state["payment"] is False and state["subscription"] is False and state["feeds"] is True
    me = client.get(f"{API}/auth/me", headers=admin_headers).json()
    assert me["features"]["payment"] is False and "nope" not in me["features"]


def test_super_admin_gets_permissions_added_after_install(client, admin_headers):
    perms = client.get(f"{API}/auth/me", headers=admin_headers).json()["permissions"]
    assert {"features.manage_settings", "api.create"} <= set(perms)


# -- API clients --------------------------------------------------------------------------------
def _create(client, h, perms):
    r = client.post(f"{API}/developer/clients", json={"name": "Mobile app", "permissions": perms}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def _token(client, cid, secret):
    return client.post(f"{API}/oauth/token", json={"grant_type": "client_credentials", "client_id": cid,
                                                   "client_secret": secret})


def test_client_lifecycle_and_scoped_access(client, admin_headers):
    created = _create(client, admin_headers, ["users.view"])
    cid, secret = created["client"]["clientId"], created["clientSecret"]
    assert secret.startswith("ass_") and "secretHash" not in created["client"]
    listed = client.get(f"{API}/developer/clients", headers=admin_headers).json()["items"]
    assert [c["clientId"] for c in listed] == [cid] and "clientSecret" not in listed[0]

    # Wrong secret → 401; right secret (JSON, form and Basic) → bearer token.
    assert _token(client, cid, "ass_wrong").status_code == 401
    tok = _token(client, cid, secret).json()
    assert tok["token_type"] == "Bearer" and tok["expires_in"] == 3600 and tok["scope"] == "users.view"
    form = client.post(f"{API}/oauth/token", data={"grant_type": "client_credentials", "client_id": cid, "client_secret": secret})
    assert form.status_code == 200
    basic = base64.b64encode(f"{cid}:{secret}".encode()).decode()
    assert client.post(f"{API}/oauth/token", data={"grant_type": "client_credentials"},
                       headers={"Authorization": f"Basic {basic}"}).status_code == 200

    h = {"Authorization": f"Bearer {tok['access_token']}"}
    assert client.get(f"{API}/users", headers=h).status_code == 200          # granted
    assert client.get(f"{API}/feeds", headers=h).status_code == 403          # not granted
    assert client.get(f"{API}/developer/clients", headers=h).status_code == 403  # never delegable

    # Rotating the secret ends existing tokens and the old secret.
    rotated = client.post(f"{API}/developer/clients/{cid}/rotate", headers=admin_headers).json()
    assert client.get(f"{API}/users", headers=h).status_code == 401
    assert _token(client, cid, secret).status_code == 401
    h2 = {"Authorization": f"Bearer {_token(client, cid, rotated['clientSecret']).json()['access_token']}"}
    assert client.get(f"{API}/users", headers=h2).status_code == 200

    # Deactivating ends tokens; deleting removes the client.
    client.patch(f"{API}/developer/clients/{cid}", json={"active": False}, headers=admin_headers)
    assert client.get(f"{API}/users", headers=h2).status_code == 401
    assert _token(client, cid, rotated["clientSecret"]).status_code == 401
    assert client.delete(f"{API}/developer/clients/{cid}", headers=admin_headers).status_code == 200
    assert client.get(f"{API}/developer/clients", headers=admin_headers).json()["items"] == []


def test_clients_cannot_hold_account_or_access_control_permissions(client, admin_headers):
    r = client.post(f"{API}/developer/clients", json={"name": "Bad", "permissions": ["roles.edit", "api.create"]},
                    headers=admin_headers)
    assert r.status_code == 422
    scopes = client.get(f"{API}/developer/scopes", headers=admin_headers).json()["modules"]
    flat = {p for m in scopes for p in m["permissions"]}
    assert "feeds.view" in flat and not any(p.startswith(("roles.", "api.", "profile.", "security.", "features.")) for p in flat)


def test_token_endpoint_rejects_bad_requests(client):
    assert client.post(f"{API}/oauth/token", json={"grant_type": "password"}).status_code == 422
    assert client.post(f"{API}/oauth/token", json={"client_id": "asc_x"}).status_code == 422
    assert client.get(f"{API}/users", headers={"Authorization": "Bearer asat_forged"}).status_code == 401


# -- API reference ------------------------------------------------------------------------------
def test_openapi_reference_is_annotated(client, admin_headers):
    spec = client.get(f"{API}/developer/openapi", headers=admin_headers).json()
    users = spec["paths"][f"{API}/users"]["get"]
    assert users["x-auth"] == "permission" and users["x-permissions"] == ["users.view"] and users["x-api-clients"] is True
    assert spec["paths"][f"{API}/oauth/token"]["post"]["x-auth"] == "public"
    assert spec["paths"][f"{API}/developer/clients"]["post"]["x-api-clients"] is False


def test_openapi_reference_needs_permission(client, admin_headers):
    created = _create(client, admin_headers, ["feeds.view"])
    tok = _token(client, created["client"]["clientId"], created["clientSecret"]).json()["access_token"]
    assert client.get(f"{API}/developer/openapi", headers={"Authorization": f"Bearer {tok}"}).status_code == 403
