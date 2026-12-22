"""Channel module: configuration, providers (all mocked), templates, campaigns, webhooks."""

import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app.integrations.sms import twilio as twilio_sms
from app.services import tasks
from app.services.channels import campaigns
from app.services.channels import http as channel_http
from tests.conftest import API

SID = "AC" + "a" * 32
TOKEN = "twilio-auth-token-123456"


class FakeSMTP:
    sent: list = []
    fail_login = False

    def __init__(self, host, port, timeout=None, context=None):
        self.host, self.port = host, port

    def ehlo(self):
        pass

    def starttls(self, context=None):
        pass

    def login(self, user, password):
        import smtplib
        if FakeSMTP.fail_login or password != "smtp-pass":
            raise smtplib.SMTPAuthenticationError(535, b"bad")

    def send_message(self, msg):
        FakeSMTP.sent.append(msg)

    def quit(self):
        pass


@pytest.fixture(autouse=True)
def fakes(monkeypatch):
    import smtplib

    FakeSMTP.sent = []
    FakeSMTP.fail_login = False
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSMTP)
    calls: list[httpx.Request] = []
    state = {"fail_to": set()}

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        url = str(request.url)
        if "api.twilio.com" in url and url.endswith("Messages.json"):
            to = dict(httpx.QueryParams(request.content.decode())).get("To")
            if to in state["fail_to"]:
                return httpx.Response(400, json={"message": "Invalid number"})
            return httpx.Response(201, json={"sid": f"SM{len(calls):030d}"})
        if "api.twilio.com" in url and url.endswith("Calls.json"):
            return httpx.Response(201, json={"sid": f"CA{len(calls):030d}"})
        if "api.twilio.com" in url:
            return httpx.Response(200, json={"friendly_name": "Acme"})
        if "graph.facebook.com" in url and url.endswith("/messages"):
            return httpx.Response(200, json={"messages": [{"id": f"wamid.{len(calls)}"}]})
        if "graph.facebook.com" in url:
            return httpx.Response(200, json={"verified_name": "Acme", "display_phone_number": "+91 98765 43210"})
        if "msg91.com" in url:
            return httpx.Response(200, json={"type": "success", "message": f"req{len(calls)}"})
        return httpx.Response(404)

    monkeypatch.setattr(channel_http, "transport", httpx.MockTransport(handler))
    queued: list = []
    monkeypatch.setattr(tasks, "enqueue", lambda name, payload, delay_seconds=0: queued.append((name, payload, delay_seconds)) or "test")
    monkeypatch.setattr(campaigns.time, "sleep", lambda s: None)
    return {"calls": calls, "queued": queued, "state": state}


def configure_email(client, h, **extra):
    body = {"provider": "smtp", "enabled": True, "fields": {"host": "smtp.example.com", "port": 587, "username": "mailer",
            "encryption": "starttls", "senderName": "Acme", "senderEmail": "noreply@acme.test"},
            "secrets": {"password": "smtp-pass"}, "costPerMessage": 0.1, **extra}
    return client.put(f"{API}/channels/email", json=body, headers=h)


def configure_sms(client, h):
    return client.put(f"{API}/channels/sms", json={"provider": "twilio", "enabled": True,
                      "fields": {"accountSid": SID, "fromNumber": "+15005550006"}, "secrets": {"authToken": TOKEN},
                      "costPerMessage": 0.5}, headers=h)


def add_users(db):
    users = db.repo("users")
    users.upsert("a1", {"displayName": "Asha Rao", "email": "asha@example.com", "phone": "+919876543210", "status": "active", "role": "user", "searchTokens": ["as", "ash", "asha"]})
    users.upsert("b2", {"displayName": "Bala", "email": "bala@example.com", "status": "active", "role": "user"})  # no phone
    users.upsert("c3", {"displayName": "Chitra", "email": "chitra@example.com", "phone": "+919800000003", "preferences": {"marketingOptOut": True}})
    users.upsert("d4", {"displayName": "Dev", "email": "dev@example.com", "phone": "+919800000004", "status": "inactive"})
    users.upsert("e5", {"displayName": "Esha", "email": "esha@example.com", "phone": "+919800000005", "preferences": {"optOut": {"sms": True}}})


def test_config_secrets_are_masked_and_never_returned(client, admin_headers, db):
    r = configure_email(client, admin_headers)
    assert r.status_code == 200
    out = r.json()
    assert out["configured"] and out["secrets"] == {"password": "••••pass"}  # last 4 only
    raw = json.dumps(client.get(f"{API}/channels", headers=admin_headers).json())
    assert "smtp-pass" not in raw
    doc = db.repo("channelConfigurations").get("email")
    assert "smtp-pass" not in json.dumps(doc, default=str)
    # Saving again without the secret keeps it.
    configure_email(client, admin_headers, secrets={})
    assert client.post(f"{API}/channels/email/test", json={"action": "connection"}, headers=admin_headers).json()["ok"]


def test_config_validation(client, admin_headers):
    r = client.put(f"{API}/channels/email", json={"provider": "smtp", "fields": {"host": "bad host!", "port": 587, "senderEmail": "x@y.z"}}, headers=admin_headers)
    assert r.status_code == 422
    r = client.put(f"{API}/channels/sms", json={"provider": "twilio", "fields": {"accountSid": "nope"}}, headers=admin_headers)
    assert r.status_code == 422
    r = client.put(f"{API}/channels/sms", json={"provider": "carrier-pigeon"}, headers=admin_headers)
    assert r.status_code == 422


def test_smtp_test_reports_bad_credentials(client, admin_headers):
    configure_email(client, admin_headers, secrets={"password": "wrong"})
    out = client.post(f"{API}/channels/email/test", json={"action": "connection"}, headers=admin_headers).json()
    assert out["ok"] is False and "rejected" in out["detail"]


def test_test_email_and_sms(client, admin_headers, fakes):
    configure_email(client, admin_headers)
    out = client.post(f"{API}/channels/email/test", json={"action": "send", "to": "me@example.com"}, headers=admin_headers).json()
    assert out["ok"] and FakeSMTP.sent[-1]["To"] == "me@example.com"
    configure_sms(client, admin_headers)
    out = client.post(f"{API}/channels/sms/test", json={"action": "send", "to": "+919876543210"}, headers=admin_headers).json()
    assert out["ok"], out
    assert any("Messages.json" in str(c.url) for c in fakes["calls"])


def test_sender_raises_not_configured(db):
    from app.core.exceptions import NotConfigured
    from app.services.channels import sender
    with pytest.raises(NotConfigured):
        sender.send_email(db, "a@b.co", "s", "<p>x</p>")
    with pytest.raises(NotConfigured):
        sender.send_sms(db, "+919876543210", "hi")


def test_templates_allow_only_known_variables(client, admin_headers):
    ok = client.post(f"{API}/channels/templates", json={"channel": "email", "name": "Welcome", "subject": "Hi {{firstName}}",
                                                        "body": "Hello {{name}}, your email is {{email}}."}, headers=admin_headers)
    assert ok.status_code == 201
    bad = client.post(f"{API}/channels/templates", json={"channel": "sms", "name": "X", "body": "Hi {{password}}"}, headers=admin_headers)
    assert bad.status_code == 422
    wa = client.post(f"{API}/channels/templates", json={"channel": "whatsapp", "name": "WA", "body": "Hi"}, headers=admin_headers)
    assert wa.status_code == 422  # must bind an approved template
    prev = client.post(f"{API}/channels/templates/preview?channel=email", json={"templateId": ok.json()["id"]}, headers=admin_headers).json()
    assert prev["subject"].startswith("Hi ") and "<p" in prev["html"]


def test_personalisation_escapes_html():
    from app.services.channels.templates import to_html
    html = to_html("Hi {{name}}", {"name": "<script>x</script>"})
    assert "<script>" not in html and "&lt;script&gt;" in html


def test_estimate_excludes_inactive_opted_out_and_missing_numbers(client, admin_headers, db):
    configure_email(client, admin_headers)
    configure_sms(client, admin_headers)
    add_users(db)
    est = client.post(f"{API}/messages/estimate", json={"channels": ["email", "sms"], "audience": {"mode": "all"}}, headers=admin_headers).json()
    sms = next(c for c in est["channels"] if c["channel"] == "sms")
    email = next(c for c in est["channels"] if c["channel"] == "email")
    # admin (no phone), a1 ok, b2 no phone, c3 opted out, d4 inactive, e5 opted out of sms
    assert sms["recipients"] == 1 and sms["excluded"] == {"inactive": 1, "noAddress": 2, "optedOut": 2}
    assert email["recipients"] == 4  # admin, a1, b2, e5
    assert sms["estimatedCost"] == 0.5


def _campaign(client, h, **kw):
    body = {"title": "October update", "channels": ["email", "sms"], "audience": {"mode": "all"},
            "messages": {"email": {"subject": "News for {{firstName}}", "body": "Hello {{name}}"}, "sms": {"body": "Hi {{firstName}}, news!"}}}
    body.update(kw)
    return client.post(f"{API}/messages", json=body, headers=h)


def test_campaign_sends_once_and_is_idempotent(client, admin_headers, db, fakes):
    configure_email(client, admin_headers)
    configure_sms(client, admin_headers)
    add_users(db)
    r = _campaign(client, admin_headers)
    assert r.status_code == 201, r.json()
    cid = r.json()["id"]
    assert fakes["queued"][-1][0] == "channels.send_campaign"
    out = campaigns.run_campaign(db, cid)
    assert out["status"] == "completed" and out["counts"]["sent"] == 5  # 4 email + 1 sms
    assert len(FakeSMTP.sent) == 4 and FakeSMTP.sent[0]["Subject"].startswith("News for ")
    # Re-running (e.g. a Cloud Tasks retry) sends nothing new.
    campaigns.run_campaign(db, cid)
    assert len(FakeSMTP.sent) == 4
    detail = client.get(f"{API}/messages/{cid}", headers=admin_headers).json()
    assert detail["status"] == "completed"
    hist = client.get(f"{API}/messages?channel=sms", headers=admin_headers).json()
    assert hist["items"][0]["id"] == cid
    dels = client.get(f"{API}/messages/{cid}/deliveries?channel=sms", headers=admin_headers).json()
    assert dels["pagination"]["total_items"] == 1


def test_failed_deliveries_retry_then_fail(client, admin_headers, db, fakes):
    configure_sms(client, admin_headers)
    add_users(db)
    fakes["state"]["fail_to"].add("+919876543210")
    cid = _campaign(client, admin_headers, channels=["sms"], messages={"sms": {"body": "Hi"}}).json()["id"]
    first = campaigns.run_campaign(db, cid)
    assert first == {"retrying": 1} and fakes["queued"][-1][2] == 60
    campaigns.run_campaign(db, cid)
    final = campaigns.run_campaign(db, cid)
    assert final["status"] == "failed" and final["counts"]["failed"] == 1
    d = db.repo("messageDeliveries").get(f"{cid}_sms_a1")
    assert d["attempts"] == 3 and "Invalid number" in d["error"]
    notes = db.repo("notifications").scan()
    assert any("had failures" in n["title"] for n in notes)


def test_schedule_and_cancel(client, admin_headers, db, fakes):
    configure_email(client, admin_headers)
    add_users(db)
    when = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
    r = _campaign(client, admin_headers, channels=["email"], messages={"email": {"subject": "S", "body": "B"}}, scheduledAt=when)
    c = r.json()
    assert c["status"] == "scheduled" and 7100 < fakes["queued"][-1][2] <= 7200
    assert campaigns.run_campaign(db, c["id"]) == {"skipped": True, "reason": "not_due"}
    assert client.post(f"{API}/messages/{c['id']}/cancel", headers=admin_headers).json()["status"] == "cancelled"
    assert campaigns.run_campaign(db, c["id"]) == {"skipped": True}
    assert not FakeSMTP.sent
    past = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
    assert _campaign(client, admin_headers, channels=["email"], messages={"email": {"subject": "S", "body": "B"}}, scheduledAt=past).status_code == 422


def test_campaign_requires_configured_channel(client, admin_headers, db):
    add_users(db)
    r = _campaign(client, admin_headers, channels=["sms"], messages={"sms": {"body": "Hi"}})
    assert r.status_code == 422 and r.json()["error"]["code"] == "channel_not_configured"


def test_test_send_to_self(client, admin_headers, db):
    configure_email(client, admin_headers)
    out = client.post(f"{API}/messages/test", json={"channels": ["email", "sms"], "messages": {
        "email": {"subject": "Hi {{firstName}}", "body": "Body"}, "sms": {"body": "x"}}}, headers=admin_headers).json()
    res = {r["channel"]: r for r in out["results"]}
    assert res["email"]["ok"] and res["email"]["to"] == "owner@example.com"
    assert res["sms"]["ok"] is False  # SMS not configured


def test_twilio_callback_signature_and_forward_only(client, admin_headers, db):
    configure_sms(client, admin_headers)
    add_users(db)
    cid = _campaign(client, admin_headers, channels=["sms"], messages={"sms": {"body": "Hi"}}).json()["id"]
    campaigns.run_campaign(db, cid)
    sid = db.repo("messageDeliveries").get(f"{cid}_sms_a1")["providerMessageId"]
    url = "http://testserver/admin/api/v1/webhooks/channels/twilio"
    params = {"MessageSid": sid, "MessageStatus": "delivered"}
    bad = client.post(url, data=params, headers={"X-Twilio-Signature": "nope"})
    assert bad.status_code == 403
    good = client.post(url, data=params, headers={"X-Twilio-Signature": twilio_sms.signature(TOKEN, url, params)})
    assert good.json() == {"ok": True, "updated": True}
    assert db.repo("messageDeliveries").get(f"{cid}_sms_a1")["status"] == "delivered"
    back = {"MessageSid": sid, "MessageStatus": "sent"}
    again = client.post(url, data=back, headers={"X-Twilio-Signature": twilio_sms.signature(TOKEN, url, back)})
    assert again.json()["updated"] is False  # never moves backwards
    assert client.get(f"{API}/messages/{cid}", headers=admin_headers).json()["counts"]["delivered"] == 1


def test_meta_webhook_verification_and_signature(client, admin_headers, db):
    r = client.put(f"{API}/channels/whatsapp", json={"provider": "meta", "enabled": True, "fields": {"phoneNumberId": "1234567890"},
                   "secrets": {"accessToken": "EAAG-token-123456", "appSecret": "meta-app-secret"}}, headers=admin_headers).json()
    token = r["verifyToken"]
    ok = client.get(f"{API}/webhooks/channels/meta", params={"hub.mode": "subscribe", "hub.verify_token": token, "hub.challenge": "42"})
    assert ok.status_code == 200 and ok.text == "42"
    assert client.get(f"{API}/webhooks/channels/meta", params={"hub.mode": "subscribe", "hub.verify_token": "x", "hub.challenge": "1"}).status_code == 403
    db.repo("messageDeliveries").create({"campaignId": "c1", "channel": "whatsapp", "uid": "a1", "status": "sent", "providerMessageId": "wamid.X"}, "c1_whatsapp_a1")
    body = json.dumps({"entry": [{"changes": [{"value": {"statuses": [{"id": "wamid.X", "status": "delivered"}]}}]}]}).encode()
    sig = "sha256=" + hmac.new(b"meta-app-secret", body, hashlib.sha256).hexdigest()
    assert client.post(f"{API}/webhooks/channels/meta", content=body, headers={"X-Hub-Signature-256": "sha256=bad", "Content-Type": "application/json"}).status_code == 403
    out = client.post(f"{API}/webhooks/channels/meta", content=body, headers={"X-Hub-Signature-256": sig, "Content-Type": "application/json"})
    assert out.json()["updated"] == 1


def test_permissions(client, admin_headers, db, identity):
    from tests.conftest import headers_for
    u = identity.create_user(email="ed@example.com", password="Ed!torPassw0rd")
    db.repo("users").upsert(u.uid, {"role": "editor", "status": "active"})
    h = headers_for(u.uid)
    assert client.get(f"{API}/channels", headers=h).status_code == 403
    db.repo("users").update(u.uid, {"role": "support_agent"})
    from app.services import roles
    roles.invalidate()
    assert client.get(f"{API}/channels", headers=h).status_code == 200
    assert configure_email(client, h).status_code == 403  # needs channel.manage_settings
