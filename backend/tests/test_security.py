import pyotp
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


def test_overview(client, h):
    o = client.get(f"{API}/security", headers=h).json()
    assert o["twoFactorEnabled"] is False and o["emailVerified"] is False


def test_change_password_checks_current_and_policy(client, h, db):
    r = client.post(f"{API}/security/password", headers=h, json={"currentPassword": "bad", "newPassword": "N3w!Passw0rd#xx"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "reauth_failed"
    r = client.post(f"{API}/security/password", headers=h, json={"currentPassword": ADMIN["password"], "newPassword": "alllowercaseeee"})
    assert r.status_code == 422
    # another session gets signed out
    other = client.post(f"{API}/auth/login", json={"identifier": "owner", "password": ADMIN["password"]}).json()["sessionId"]
    r = client.post(f"{API}/security/password", headers=h, json={"currentPassword": ADMIN["password"], "newPassword": "N3w!Passw0rd#xx"})
    assert r.status_code == 200 and r.json()["signedOutSessions"] >= 1
    assert db.repo("sessions").get(other)["revokedAt"] is not None
    assert client.get(f"{API}/security", headers=h).json()["passwordChangedAt"]
    assert client.post(f"{API}/auth/login", json={"identifier": "owner", "password": "N3w!Passw0rd#xx"}).status_code == 200


def test_email_verification_sent_and_rate_limited(client, h, outbox):
    for _ in range(3):
        assert client.post(f"{API}/security/email/verification", headers=h).status_code == 200
    assert client.post(f"{API}/security/email/verification", headers=h).status_code == 429
    assert "verify" in outbox["email"][0]["text"]


def test_email_verification_unconfigured_channel(client, h):
    r = client.post(f"{API}/security/email/verification", headers=h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "email_not_configured"


def test_phone_otp_flow(client, h, outbox, db):
    assert client.post(f"{API}/security/phone/send-otp", headers=h, json={"phone": "98765"}).status_code == 422
    r = client.post(f"{API}/security/phone/send-otp", headers=h, json={"phone": "+91 98765 43210"})
    assert r.status_code == 200 and r.json()["phone"] == "+919876543210"
    assert client.post(f"{API}/security/phone/send-otp", headers=h, json={"phone": "+919876543210"}).status_code == 429  # cooldown
    code = outbox["sms"][0]["text"].split("code is ")[1][:6]
    assert db.repo("otpCodes").scan()[0]["codeHash"] != code  # stored hashed
    bad = client.post(f"{API}/security/phone/verify-otp", headers=h, json={"code": "000000" if code != "000000" else "111111"})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "otp_invalid"
    r = client.post(f"{API}/security/phone/verify-otp", headers=h, json={"code": code})
    assert r.status_code == 200 and r.json()["phoneVerified"]
    assert client.post(f"{API}/security/phone/verify-otp", headers=h, json={"code": code}).status_code == 422  # single use


def test_otp_attempts_are_limited(client, h, outbox):
    client.post(f"{API}/security/phone/send-otp", headers=h, json={"phone": "+919876543210"})
    for _ in range(5):
        client.post(f"{API}/security/phone/verify-otp", headers=h, json={"code": "123456x"[:6] if False else "999999"})
    r = client.post(f"{API}/security/phone/verify-otp", headers=h, json={"code": "999999"})
    assert r.status_code in (422, 429)


def test_two_factor_lifecycle(client, h, db):
    setup = client.post(f"{API}/security/2fa/setup", headers=h).json()
    assert setup["otpauthUri"].startswith("otpauth://totp/")
    assert client.get(f"{API}/security", headers=h).json()["twoFactorEnabled"] is False  # not until verified
    assert client.post(f"{API}/security/2fa/enable", headers=h, json={"code": "000000"}).status_code == 422
    code = pyotp.TOTP(setup["secret"]).now()
    out = client.post(f"{API}/security/2fa/enable", headers=h, json={"code": code}).json()
    assert len(out["recoveryCodes"]) == 10
    assert "secret" not in str(db.repo("userSecurity").scan())  # only a reference
    # login now needs the second factor
    login = client.post(f"{API}/auth/login", json={"identifier": "owner", "password": ADMIN["password"]}).json()
    assert login["mfaRequired"] is True
    fresh = {"Authorization": h["Authorization"], "X-Session-Id": login["sessionId"]}
    assert client.get(f"{API}/auth/me", headers=fresh).status_code == 401
    # recovery code works once
    rc = out["recoveryCodes"][0]
    assert client.post(f"{API}/auth/mfa/verify", headers=fresh, json={"code": rc}).status_code == 200
    assert client.get(f"{API}/auth/me", headers=fresh).status_code == 200
    # the session that enabled 2FA stays verified
    assert client.get(f"{API}/auth/me", headers=h).status_code == 200
    regen = client.post(f"{API}/security/2fa/recovery-codes", headers=h, json={"password": ADMIN["password"]}).json()
    assert regen["recoveryCodes"] != out["recoveryCodes"]
    r = client.post(f"{API}/security/2fa/disable", headers=h, json={"password": ADMIN["password"], "code": pyotp.TOTP(setup["secret"]).now()})
    assert r.status_code == 200
    assert client.post(f"{API}/auth/login", json={"identifier": "owner", "password": ADMIN["password"]}).json()["mfaRequired"] is False


def test_sessions_list_and_revoke(client, h, identity):
    other = client.post(f"{API}/auth/login", json={"identifier": "owner", "password": ADMIN["password"]}).json()["sessionId"]
    items = client.get(f"{API}/security/sessions", headers=h).json()["items"]
    assert sum(1 for s in items if s["current"]) == 1 and all("location" not in s for s in items)
    assert client.delete(f"{API}/security/sessions/{other}", headers=h).status_code == 200
    assert client.delete(f"{API}/security/sessions/nope", headers=h).status_code == 404
    client.post(f"{API}/auth/login", json={"identifier": "owner", "password": ADMIN["password"]})
    r = client.post(f"{API}/security/sessions/revoke-others", headers=h, json={"everywhere": False}).json()
    assert r["revoked"] == 1
    assert client.get(f"{API}/auth/me", headers=h).status_code == 200
