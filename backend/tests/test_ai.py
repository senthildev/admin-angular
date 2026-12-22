"""AI model layer. Providers are mocked at the HTTP layer (httpx / httpx2 MockTransport):
no real AI API is called."""

import base64
import json
from datetime import UTC, datetime, timedelta

import httpx
import httpx2
import pytest

from app.integrations.ai import anthropic_provider, base
from app.repositories.base import Filter
from tests.conftest import API, headers_for

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(base, "sleep", lambda s: None)


class Recorder:
    """Records requests and replays queued responses."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests: list = []

    def __call__(self, request):
        self.requests.append(request)
        status, body = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        return (httpx2.Response if isinstance(request, httpx2.Request) else httpx.Response)(status, json=body)


def chat(text="Hello", prompt_tokens=100, completion_tokens=50):
    return 200, {"model": "gpt-test", "choices": [{"message": {"content": text}, "finish_reason": "stop"}],
                 "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens}}


def use(monkeypatch, recorder):
    monkeypatch.setattr(base, "transport", httpx.MockTransport(recorder))


def enable(client, h, provider="openai", key="sk-test-123456789", **extra):
    assert client.put(f"{API}/ai/providers/{provider}/key", json={"apiKey": key}, headers=h).status_code == 200
    cfg = {"providers": {provider: {"enabled": True, **extra}}}
    r = client.put(f"{API}/ai/config", json=cfg, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def test_keys_are_stored_masked_and_never_returned(client, admin_headers, db):
    out = client.put(f"{API}/ai/providers/openai/key", json={"apiKey": "sk-live-abcdefgh1234"}, headers=admin_headers).json()
    assert out["keyHint"] == "••••1234" and out["configured"] is True
    cfg = client.get(f"{API}/ai/config", headers=admin_headers)
    assert "sk-live" not in cfg.text and "keyRef" not in cfg.text
    assert db.repo("secrets").get("ai-openai")["ciphertext"]  # encrypted at rest
    providers = client.get(f"{API}/ai/providers", headers=admin_headers).json()["providers"]
    assert next(p for p in providers if p["id"] == "openai")["status"] == "configured"


def test_not_configured_is_a_clear_error(client, admin_headers):
    r = client.post(f"{API}/ai/test", json={"provider": "openai", "model": "gpt-test", "prompt": "hi"}, headers=admin_headers)
    assert r.status_code == 409 and r.json()["error"]["code"] == "ai_not_configured"


def test_openai_call_is_logged_priced_and_observable(client, admin_headers, monkeypatch, db):
    rec = Recorder(chat("ready", 1_000_000, 500_000))
    use(monkeypatch, rec)
    enable(client, admin_headers)
    client.put(f"{API}/ai/config", json={"pricing": {"openai:gpt-test": {"inputPer1M": 1.0, "outputPer1M": 4.0}}},
               headers=admin_headers)
    r = client.post(f"{API}/ai/test", json={"provider": "openai", "model": "gpt-test", "prompt": "Say ready", "temperature": 0.2},
                    headers=admin_headers)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["text"] == "ready" and out["estimatedCost"] == 3.0 and out["priced"] is True
    sent = rec.requests[0]
    assert str(sent.url) == "https://api.openai.com/v1/chat/completions"
    assert sent.headers["authorization"] == "Bearer sk-test-123456789"
    body = json.loads(sent.content)
    assert body["max_completion_tokens"] == 512 and body["temperature"] == 0.2
    call = db.repo("aiCalls").scan(limit=5)[0]
    assert call["status"] == "ok" and "prompt" not in call  # prompts are not logged by default
    obs = client.get(f"{API}/ai/observability?range=7d", headers=admin_headers).json()
    assert obs["totals"]["calls"] == 1 and obs["totals"]["cost"] == 3.0
    assert obs["byProvider"][0]["name"] == "openai" and obs["monthToDate"]["cost"] == 3.0


def test_retries_on_429_then_succeeds(client, admin_headers, monkeypatch):
    rec = Recorder((429, {"error": {"message": "slow down"}}), chat("ok"))
    use(monkeypatch, rec)
    enable(client, admin_headers)
    r = client.post(f"{API}/ai/test", json={"provider": "openai", "model": "gpt-test", "prompt": "x"}, headers=admin_headers)
    assert r.status_code == 200 and len(rec.requests) == 2


def test_auth_failure_is_reported_and_logged(client, admin_headers, monkeypatch, db):
    use(monkeypatch, Recorder((401, {"error": {"message": "bad key"}})))
    enable(client, admin_headers)
    r = client.post(f"{API}/ai/test", json={"provider": "openai", "model": "gpt-test", "prompt": "x"}, headers=admin_headers)
    assert r.status_code == 502 and r.json()["error"]["code"] == "ai_auth_failed"
    assert db.repo("aiCalls").scan(limit=5)[0]["errorCode"] == "ai_auth_failed"


def test_pii_is_redacted_before_sending(client, admin_headers, monkeypatch):
    rec = Recorder(chat())
    use(monkeypatch, rec)
    enable(client, admin_headers)
    client.post(f"{API}/ai/test", json={"provider": "openai", "model": "m", "prompt": "Mail asha@example.com or +91 98765 43210"},
                headers=admin_headers)
    sent = rec.requests[0].content.decode()
    assert "asha@example.com" not in sent and "98765" not in sent and "[email]" in sent and "[phone]" in sent


def test_anthropic_uses_sdk_without_sampling_params_and_with_fallbacks(client, admin_headers, monkeypatch):
    seen = []

    def handler(request: httpx2.Request):
        seen.append(request)
        return httpx2.Response(200, json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
            "content": [{"type": "text", "text": "ready"}], "stop_reason": "end_turn", "stop_sequence": None,
            "usage": {"input_tokens": 12, "output_tokens": 3}})

    monkeypatch.setattr(anthropic_provider, "http_transport", httpx2.MockTransport(handler))
    enable(client, admin_headers, "anthropic", "sk-ant-test-1234567")
    r = client.post(f"{API}/ai/test", json={"provider": "anthropic", "model": "claude-opus-5-5", "prompt": "hi",
                                            "temperature": 0.7}, headers=admin_headers)
    assert r.status_code == 200, r.text
    assert r.json()["text"] == "ready" and r.json()["inputTokens"] == 12
    body = json.loads(seen[0].content)
    assert "temperature" not in body and body["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in seen[0].headers.get("anthropic-beta", "")
    auth = seen[0].headers.get("x-api-key") or seen[0].headers.get("authorization", "").removeprefix("Bearer ")
    assert auth == "sk-ant-test-1234567"
    # Default pricing for Claude models is built in.
    assert r.json()["priced"] is True


def test_anthropic_refusal_is_an_error(client, admin_headers, monkeypatch):
    def handler(request):
        return httpx2.Response(200, json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-haiku-5-5", "content": [],
            "stop_reason": "refusal", "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 0}})

    monkeypatch.setattr(anthropic_provider, "http_transport", httpx2.MockTransport(handler))
    enable(client, admin_headers, "anthropic", "sk-ant-test-1234567")
    r = client.post(f"{API}/ai/test", json={"provider": "anthropic", "model": "claude-haiku-5-5", "prompt": "hi"},
                    headers=admin_headers)
    assert r.json()["error"]["code"] == "ai_refused"


def test_gemini_key_goes_in_header_not_url(client, admin_headers, monkeypatch):
    rec = Recorder((200, {"candidates": [{"content": {"parts": [{"text": "hola"}]}, "finishReason": "STOP"}],
                          "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 2}}))
    use(monkeypatch, rec)
    enable(client, admin_headers, "gemini", "AIza-test-key-123")
    r = client.post(f"{API}/ai/test", json={"provider": "gemini", "model": "gemini-3.8-flash", "prompt": "hi", "system": "Be brief"},
                    headers=admin_headers)
    assert r.json()["text"] == "hola" and r.json()["outputTokens"] == 2
    req = rec.requests[0]
    assert "key=" not in str(req.url) and req.headers["x-goog-api-key"] == "AIza-test-key-123"
    assert json.loads(req.content)["systemInstruction"]["parts"][0]["text"] == "Be brief"


def test_budget_thresholds_notify_once_and_hard_stop_blocks(client, admin_headers, monkeypatch, db):
    use(monkeypatch, Recorder(chat("x", 1_000_000, 0)))
    enable(client, admin_headers)
    client.put(f"{API}/ai/config", json={"pricing": {"openai:m": {"inputPer1M": 6.0, "outputPer1M": 0}}}, headers=admin_headers)
    b = client.put(f"{API}/ai/budget", json={"monthlyLimit": 10, "thresholds": [50, 100], "hardStop": True}, headers=admin_headers)
    assert b.json()["monthlyLimit"] == 10
    payload = {"provider": "openai", "model": "m", "prompt": "x"}
    assert client.post(f"{API}/ai/test", json=payload, headers=admin_headers).status_code == 200  # $6 → 60%
    notes = db.repo("notifications").scan([Filter("type", "==", "ai")])
    assert len(notes) == 1 and "50%" in notes[0]["title"]
    assert client.post(f"{API}/ai/test", json=payload, headers=admin_headers).status_code == 200  # $12 → 120%
    assert len(db.repo("notifications").scan([Filter("type", "==", "ai")])) == 2
    r = client.post(f"{API}/ai/test", json=payload, headers=admin_headers)
    assert r.status_code == 402 and r.json()["error"]["code"] == "ai_budget_exceeded"
    budget = client.get(f"{API}/ai/budget", headers=admin_headers).json()
    assert budget["blocked"] is True and budget["percentUsed"] == 120.0


def test_feed_content_is_sanitized_and_routed(client, admin_headers, monkeypatch):
    rec = Recorder(chat('```html\n<h2>Intro</h2><p onclick="x()">Hi</p><script>alert(1)</script>\n```'))
    use(monkeypatch, rec)
    enable(client, admin_headers)
    client.put(f"{API}/ai/config", json={"features": {"feed_content": {"provider": "openai", "model": "writer-1"}}},
               headers=admin_headers)
    r = client.post(f"{API}/ai/generate/text", json={"title": "Launch", "prompt": "We launched", "length": "short"},
                    headers=admin_headers)
    out = r.json()
    assert out["model"] in ("writer-1", "gpt-test") and "<script>" not in out["text"] and "onclick" not in out["text"]
    assert "<h2>Intro</h2>" in out["text"]
    assert json.loads(rec.requests[0].content)["model"] == "writer-1"


def test_generate_permissions(client, admin_headers, identity, db, monkeypatch):
    use(monkeypatch, Recorder(chat()))
    enable(client, admin_headers)
    editor = identity.create_user(email="ed@example.com", password="x" * 12)
    analyst = identity.create_user(email="an@example.com", password="x" * 12)
    db.repo("users").upsert(editor.uid, {"role": "editor"})
    db.repo("users").upsert(analyst.uid, {"role": "analyst"})
    body = {"title": "T", "prompt": "p"}
    assert client.post(f"{API}/ai/generate/text", json=body, headers=headers_for(editor.uid)).status_code == 200
    assert client.post(f"{API}/ai/generate/text", json=body, headers=headers_for(analyst.uid)).status_code == 403
    assert client.put(f"{API}/ai/config", json={}, headers=headers_for(editor.uid)).status_code == 403


def test_generate_image_stores_public_asset(client, admin_headers, monkeypatch, uploads):
    rec = Recorder((200, {"data": [{"b64_json": base64.b64encode(PNG).decode()}]}))
    use(monkeypatch, rec)
    enable(client, admin_headers, imageModel="gpt-image-1")
    r = client.post(f"{API}/ai/generate/image", json={"kind": "banner", "prompt": "A city skyline"}, headers=admin_headers)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["url"].startswith("https://firebasestorage.googleapis.com/") and out["assetId"]
    assert json.loads(rec.requests[0].content)["size"] == "1536x1024"
    assert list(uploads.objects.values()) == [PNG]


def test_image_capability_is_checked(client, admin_headers):
    r = client.put(f"{API}/ai/config", json={"features": {"banner_image": {"provider": "anthropic"}}}, headers=admin_headers)
    assert r.status_code == 422 and r.json()["error"]["code"] == "ai_capability_unsupported"


def test_payment_insights_use_aggregates_only(client, admin_headers, monkeypatch, db):
    db.repo("paymentTransactions").create({"gateway": "razorpay", "status": "captured", "amount": 50000, "currency": "INR",
                                           "user": {"name": "Asha Rao", "email": "asha@example.com"}})
    rec = Recorder(chat('{"summary": "Revenue is steady.", "findings": ["1 capture"], "recommendations": ["Add more"]}'))
    use(monkeypatch, rec)
    enable(client, admin_headers)
    r = client.post(f"{API}/ai/insights/payments", headers=admin_headers)
    assert r.status_code == 200, r.text
    assert r.json()["summary"] == "Revenue is steady." and r.json()["findings"] == ["1 capture"]
    sent = rec.requests[0].content.decode()
    assert "Asha" not in sent and "asha@example.com" not in sent and "razorpay" in sent
    latest = client.get(f"{API}/ai/insights", headers=admin_headers).json()
    assert latest["payments"]["summary"] == "Revenue is steady." and latest["users"] is None


def test_threat_scan_rules_only(client, admin_headers, db):
    for _ in range(12):
        db.repo("auditLogs").create({"action": "auth.login_failed", "ip": "203.0.113.7", "summary": "Failed sign-in for owner",
                                     "severity": "warning", "actorUid": ""})
    r = client.post(f"{API}/ai/threats/scan", headers=admin_headers)
    assert r.status_code == 200, r.text
    scan = r.json()
    assert scan["mode"] == "rules" and scan["triageError"]  # no provider configured: still works
    found = client.get(f"{API}/ai/threats", headers=admin_headers).json()["findings"]
    rules = {f["rule"]: f for f in found}
    assert rules["brute_force_ip"]["severity"] == "high"
    assert rules["brute_force_ip"]["evidence"]["ip"] == "203.0.113.x"
    assert len(db.repo("notifications").scan([Filter("type", "==", "security")])) >= 1
    client.post(f"{API}/ai/threats/scan", headers=admin_headers)
    assert len(client.get(f"{API}/ai/threats", headers=admin_headers).json()["findings"]) == len(found)  # no duplicates
    fid = rules["brute_force_ip"]["id"]
    assert client.patch(f"{API}/ai/threats/{fid}", json={"status": "resolved"}, headers=admin_headers).json()["status"] == "resolved"
    client.post(f"{API}/ai/threats/scan", headers=admin_headers)
    assert db.repo("securityFindings").get(fid)["status"] == "resolved"  # rescans keep the decision


def test_threat_scan_with_ai_triage(client, admin_headers, monkeypatch, db):
    for _ in range(11):
        db.repo("auditLogs").create({"action": "auth.login_failed", "ip": "198.51.100.4", "summary": "Failed sign-in for x"})
    rec = Recorder(chat('{"summary": "Brute force from one IP.", "priorities": ["Block 198.51.100.x"]}'))
    use(monkeypatch, rec)
    enable(client, admin_headers)
    scan = client.post(f"{API}/ai/threats/scan", headers=admin_headers).json()
    assert scan["mode"] == "ai" and scan["triage"]["priorities"] == ["Block 198.51.100.x"]
    assert "198.51.100.4" not in rec.requests[0].content.decode()  # only masked IPs reach the model


def test_new_device_login_is_flagged(db):
    from app.services.ai import threats
    old = datetime.now(UTC) - timedelta(days=5)
    db.repo("sessions").create({"uid": "u1", "browser": "Chrome", "os": "macOS"})
    db.repo("sessions").update(db.repo("sessions").scan()[0]["id"], {})
    # Make the first session look old by writing its created_at directly through the repository table.
    from app.repositories.postgresql.repository import documents
    with db.engine.begin() as conn:
        conn.execute(documents.update().where(documents.c.collection == "sessions").values(created_at=old))
    db.repo("sessions").create({"uid": "u1", "browser": "Firefox", "os": "Windows", "ip": "192.0.2.10"})
    findings, coverage = threats.detect(db)
    new = [f for f in findings if f["rule"] == "new_device_login"]
    assert len(new) == 1 and new[0]["evidence"]["ip"] == "192.0.2.x"
    assert "not available" in coverage["httpErrorBursts"]
