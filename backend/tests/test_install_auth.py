from tests.conftest import ADMIN, API, WEB_CONFIG, headers_for, install_console


def test_status_before_install(client):
    s = client.get(f"{API}/install/status").json()
    assert s["installed"] is False and "setup_code" in s["ownershipMethods"]


def test_verify_config_reports_project_mismatch(client):
    bad = {**WEB_CONFIG, "projectId": "someone-else"}
    out = client.post(f"{API}/install/verify-config", json={"config": bad}).json()
    assert out["ok"] is False
    assert next(c for c in out["checks"] if c["id"] == "project")["ok"] is False


def test_verify_config_rejects_garbage(client):
    out = client.post(f"{API}/install/verify-config", json={"config": {"apiKey": "x"}}).json()
    assert out["ok"] is False and out["checks"][0]["id"] == "format"


def test_claim_requires_verified_config_and_correct_code(client):
    r = client.post(f"{API}/install/claim", json={"method": "setup_code", "code": "setup-code-123456"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "config_not_verified"
    client.post(f"{API}/install/verify-config", json={"config": WEB_CONFIG})
    r = client.post(f"{API}/install/claim", json={"method": "setup_code", "code": "wrong"})
    assert r.status_code == 403


def test_full_install_then_login_by_username_and_email(client, identity):
    h = install_console(client)
    s = client.get(f"{API}/install/status").json()
    assert s["installed"] and s["site"]["branding"]["name"] == "Acme"
    assert identity.claims[h["uid"]] == {"role": "super_admin"}
    r = client.post(f"{API}/auth/login", json={"identifier": ADMIN["email"], "password": ADMIN["password"]})
    assert r.status_code == 200 and r.json()["customToken"] == f"custom:{h['uid']}"
    me = client.get(f"{API}/auth/me", headers={k: v for k, v in h.items() if k != "uid"}).json()
    assert me["role"] == "super_admin" and "roles.delete" in me["permissions"]


def test_install_cannot_run_twice(client):
    install_console(client)
    r = client.post(f"{API}/install/claim", json={"method": "setup_code", "code": "setup-code-123456"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "already_installed"


def test_weak_admin_password_rejected(client):
    client.post(f"{API}/install/verify-config", json={"config": WEB_CONFIG})
    token = client.post(f"{API}/install/claim", json={"method": "setup_code", "code": "setup-code-123456"}).json()["installToken"]
    r = client.post(f"{API}/install/admin", json={"installToken": token, **ADMIN, "password": "alllowercase123"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "weak_password"


def test_wrong_password_is_rejected_and_audited(client, db):
    install_console(client)
    r = client.post(f"{API}/auth/login", json={"identifier": "owner", "password": "nope-nope-nope"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_credentials"
    from app.repositories.base import Filter
    assert db.repo("auditLogs").count([Filter("action", "==", "auth.login_failed")]) == 1


def test_users_without_console_role_cannot_sign_in(client, identity, db):
    install_console(client)
    u = identity.create_user(email="player@example.com", password="Pl@yerPassw0rd!")
    db.repo("users").upsert(u.uid, {"displayName": "Player", "xp": 120})  # a mobile-app user
    r = client.post(f"{API}/auth/login", json={"identifier": "player@example.com", "password": "Pl@yerPassw0rd!"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "no_console_access"


def test_unauthenticated_and_revoked_sessions(client, db):
    h = install_console(client)
    assert client.get(f"{API}/auth/me").status_code == 401
    db.repo("sessions").update(h["X-Session-Id"], {"revokedAt": __import__("datetime").datetime.now(__import__("datetime").UTC)})
    r = client.get(f"{API}/auth/me", headers={"Authorization": h["Authorization"], "X-Session-Id": h["X-Session-Id"]})
    assert r.status_code == 401 and r.json()["error"]["code"] == "session_ended"
    assert client.get(f"{API}/auth/me", headers=headers_for(h["uid"])).status_code == 200


def test_error_envelope_has_request_id(client):
    r = client.get(f"{API}/auth/me")
    assert set(r.json()["error"]) >= {"code", "message", "requestId"}


def test_config_without_app_id_is_accepted(client):
    from tests.conftest import WEB_CONFIG
    cfg = {k: v for k, v in WEB_CONFIG.items() if k != "appId"}
    out = client.post(f"{API}/install/verify-config", json={"config": cfg}).json()
    assert next(c for c in out["checks"] if c["id"] == "format")["ok"] is True


def test_format_error_names_missing_fields(client):
    out = client.post(f"{API}/install/verify-config", json={"config": {"apiKey": "k"}}).json()
    assert "authDomain" in out["checks"][0]["detail"] and "projectId" in out["checks"][0]["detail"]
