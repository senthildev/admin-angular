import base64
import hashlib
import hmac
import json
import time

import httpx
import pytest

from app.integrations.payments import base as pay_base
from app.integrations.payments import paytm
from app.repositories.base import Filter
from tests.conftest import ADMIN, API, headers_for

RZP = {
    "public": {"keyId": "rzp_test_123"},
    "secrets": {"keySecret": "rzp-secret", "webhookSecret": "whsec-rzp"},
}


class Provider:
    """Records gateway calls and answers like the real APIs."""

    def __init__(self):
        self.calls: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        url = str(request.url)
        if "razorpay.com/v1/orders" in url:
            body = json.loads(request.content)
            return httpx.Response(
                200, json={"id": "order_RZP1", "amount": body["amount"], "currency": body["currency"]}
            )
        if "razorpay.com/v1/payments" in url and url.endswith("/refund"):
            return httpx.Response(200, json={"id": "rfnd_1", "status": "pending"})
        if "razorpay.com/v1/payments" in url:
            ok = (
                request.headers.get("authorization")
                == "Basic " + base64.b64encode(b"rzp_test_123:rzp-secret").decode()
            )
            return httpx.Response(
                200 if ok else 401, json={"items": []} if ok else {"error": {"description": "bad key"}}
            )
        if "api.stripe.com/v1/balance" in url:
            return httpx.Response(200, json={"available": []})
        if "api.stripe.com/v1/checkout/sessions" in url:
            return httpx.Response(
                200, json={"id": "cs_test_1", "url": "https://checkout.stripe.com/c/pay/cs_test_1"}
            )
        return httpx.Response(404, json={"error": {"message": "unexpected call"}})


@pytest.fixture
def provider():
    p = Provider()
    pay_base.set_transport(httpx.MockTransport(p))
    yield p
    pay_base.set_transport(None)


def setup_razorpay(client, h, enable=True):
    r = client.put(
        f"{API}/payments/settings/razorpay",
        headers=h,
        json={**RZP, "currencies": ["INR"], "defaultCurrency": "INR"},
    )
    assert r.status_code == 200, r.text
    if enable:
        assert (
            client.put(f"{API}/payments/settings/razorpay", headers=h, json={"enabled": True}).status_code
            == 200
        )


def rzp_webhook(client, payload: dict, secret="whsec-rzp", event_id="evt_1"):
    body = json.dumps(payload).encode()
    sig = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return client.post(
        f"{API}/webhooks/payments/razorpay",
        content=body,
        headers={
            "X-Razorpay-Signature": sig,
            "X-Razorpay-Event-Id": event_id,
            "Content-Type": "application/json",
        },
    )


def captured(tx_id, amount, event="payment.captured"):
    return {
        "event": event,
        "payload": {
            "payment": {
                "entity": {
                    "id": "pay_1",
                    "order_id": "order_RZP1",
                    "amount": amount,
                    "currency": "INR",
                    "method": "upi",
                    "status": "captured",
                    "notes": {"transaction_id": tx_id},
                }
            }
        },
    }


def test_gateway_settings_store_secrets_masked(client, admin_headers, db):
    items = client.get(f"{API}/payments/settings", headers=admin_headers).json()["items"]
    assert [g["gateway"] for g in items] == ["razorpay", "paytm", "phonepe", "stripe"]
    assert all(g["status"] == "unconfigured" for g in items)
    assert items[0]["webhookUrl"].endswith("/admin/api/v1/webhooks/payments/razorpay")
    r = client.put(
        f"{API}/payments/settings/razorpay", headers=admin_headers, json={"public": {"keyId": "rzp_test_123"}}
    )
    assert r.json()["status"] == "incomplete"
    bad = client.put(f"{API}/payments/settings/razorpay", headers=admin_headers, json={"enabled": True})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "gateway_incomplete"
    setup_razorpay(client, admin_headers)
    view = client.get(f"{API}/payments/settings", headers=admin_headers).json()["items"][0]
    assert view["status"] == "enabled" and view["secrets"]["keySecret"] == {"set": True, "hint": "••••cret"}
    assert "rzp-secret" not in json.dumps(
        client.get(f"{API}/payments/settings", headers=admin_headers).json()
    )
    assert "rzp-secret" not in json.dumps(db.repo("paymentGateways").get("razorpay"), default=str)
    # Empty secret values keep the stored one.
    client.put(
        f"{API}/payments/settings/razorpay", headers=admin_headers, json={"secrets": {"keySecret": ""}}
    )
    assert client.get(f"{API}/payments/settings", headers=admin_headers).json()["items"][0]["secrets"][
        "keySecret"
    ]["set"]


def test_connection_test_uses_basic_auth(client, admin_headers, provider):
    setup_razorpay(client, admin_headers, enable=False)
    r = client.post(f"{API}/payments/settings/razorpay/test", headers=admin_headers).json()
    assert r == {"ok": True, "supported": True, "message": "Connected to Razorpay."}
    paytm_r = client.post(f"{API}/payments/settings/paytm/test", headers=admin_headers)
    assert paytm_r.status_code == 409  # not configured


def test_subscription_checkout_activates_only_on_verified_webhook(client, admin_headers, provider, db):
    setup_razorpay(client, admin_headers)
    out = client.post(
        f"{API}/subscriptions/checkout",
        headers=admin_headers,
        json={"planId": "pro_pack", "interval": "monthly", "gateway": "razorpay"},
    ).json()
    assert (
        out["kind"] == "razorpay_js"
        and out["params"]["order_id"] == "order_RZP1"
        and out["params"]["amount"] == 299900
    )
    assert "rzp-secret" not in json.dumps(out)
    tx = db.repo("paymentTransactions").get(out["transactionId"])
    assert tx["status"] == "pending" and tx["purpose"] == "subscription"
    assert (
        client.get(f"{API}/subscriptions/current", headers=admin_headers).json()["subscription"]["status"]
        == "none"
    )

    # Forged webhook is rejected and changes nothing.
    assert rzp_webhook(client, captured(out["transactionId"], 299900), secret="wrong").status_code == 400
    assert db.repo("paymentTransactions").get(out["transactionId"])["status"] == "pending"

    r = rzp_webhook(client, captured(out["transactionId"], 299900))
    assert r.status_code == 200 and r.json()["status"] == "captured"
    cur = client.get(f"{API}/subscriptions/current", headers=admin_headers).json()
    assert cur["subscription"]["status"] == "active" and cur["subscription"]["planId"] == "pro_pack"
    assert cur["subscription"]["daysRemaining"] in (29, 30)
    # Replays are idempotent.
    assert rzp_webhook(client, captured(out["transactionId"], 299900)).json()["duplicate"] is True
    hist = client.get(f"{API}/subscriptions/history", headers=admin_headers).json()
    assert len(hist["history"]) == 1 and len(hist["invoices"]) == 1
    inv = hist["invoices"][0]
    assert inv["number"].startswith("INV-") and inv["amount"] == 299900
    html = client.get(f"{API}/subscriptions/invoices/{inv['id']}", headers=admin_headers)
    assert html.status_code == 200 and "Pro Pack" in html.text and "PAID" in html.text
    assert db.repo("notifications").count([Filter("type", "==", "subscription")]) == 1


def test_amount_mismatch_is_flagged_and_not_activated(client, admin_headers, provider, db):
    setup_razorpay(client, admin_headers)
    out = client.post(
        f"{API}/subscriptions/checkout",
        headers=admin_headers,
        json={"planId": "pro_pack", "interval": "monthly", "gateway": "razorpay"},
    ).json()
    rzp_webhook(client, captured(out["transactionId"], 100))
    tx = db.repo("paymentTransactions").get(out["transactionId"])
    assert tx["status"] == "captured" and "amount_mismatch" in tx["flags"]
    assert (
        client.get(f"{API}/subscriptions/current", headers=admin_headers).json()["subscription"]["status"]
        == "none"
    )


def test_refund_requires_password_and_completes_on_webhook(client, admin_headers, provider, db):
    setup_razorpay(client, admin_headers)
    out = client.post(
        f"{API}/subscriptions/checkout",
        headers=admin_headers,
        json={"planId": "starter_basic", "interval": "monthly", "gateway": "razorpay"},
    ).json()
    tx_id = out["transactionId"]
    early = client.post(
        f"{API}/payments/transactions/{tx_id}/refund",
        headers=admin_headers,
        json={"password": ADMIN["password"]},
    )
    assert early.status_code == 409  # not captured yet
    rzp_webhook(client, captured(tx_id, 99900))
    wrong = client.post(
        f"{API}/payments/transactions/{tx_id}/refund", headers=admin_headers, json={"password": "nope"}
    )
    assert wrong.status_code == 401 and wrong.json()["error"]["code"] == "reauth_failed"
    too_much = client.post(
        f"{API}/payments/transactions/{tx_id}/refund",
        headers=admin_headers,
        json={"password": ADMIN["password"], "amount": 99901},
    )
    assert too_much.status_code == 422
    ok = client.post(
        f"{API}/payments/transactions/{tx_id}/refund",
        headers=admin_headers,
        json={"password": ADMIN["password"], "amount": 40000, "reason": "Duplicate"},
    ).json()
    assert ok["status"] == "pending" and ok["amount"] == 40000
    assert (
        db.repo("paymentTransactions").get(tx_id)["status"] == "captured"
    )  # final state comes from the webhook
    rzp_webhook(
        client,
        {
            "event": "refund.processed",
            "payload": {
                "refund": {
                    "entity": {
                        "id": "rfnd_1",
                        "payment_id": "pay_1",
                        "amount": 40000,
                        "status": "processed",
                        "notes": {"transaction_id": tx_id},
                    }
                }
            },
        },
        event_id="evt_refund",
    )
    detail = client.get(f"{API}/payments/transactions/{tx_id}", headers=admin_headers).json()
    assert detail["status"] == "partially_refunded" and detail["refundedAmount"] == 40000
    assert [e["type"] for e in detail["webhookEvents"]] == ["payment.captured", "refund.processed"]
    assert any(a["action"] == "payment.refund_requested" for a in detail["audit"])
    assert [t["kind"] for t in detail["timeline"]][:3] == ["created", "order", "captured"]


def test_transactions_filters_export_and_permissions(client, admin_headers, provider, db, identity):
    setup_razorpay(client, admin_headers)
    for plan in ("starter_basic", "pro_pack"):
        client.post(
            f"{API}/subscriptions/checkout",
            headers=admin_headers,
            json={"planId": plan, "interval": "monthly", "gateway": "razorpay"},
        )
    page = client.get(
        f"{API}/payments/transactions", headers=admin_headers, params={"status": "pending"}
    ).json()
    assert page["pagination"]["total_items"] == 2
    assert (
        client.get(
            f"{API}/payments/transactions", headers=admin_headers, params={"gateway": "stripe"}
        ).json()["items"]
        == []
    )
    hit = page["items"][0]["id"]
    assert (
        client.get(f"{API}/payments/transactions", headers=admin_headers, params={"q": hit[:12]}).json()[
            "pagination"
        ]["total_items"]
        == 1
    )
    rng = client.get(
        f"{API}/payments/transactions", headers=admin_headers, params={"min_amount": 100000}
    ).json()
    assert [i["amount"] for i in rng["items"]] == [299900]
    assert (
        client.get(
            f"{API}/payments/transactions", headers=admin_headers, params={"sort": "__name__"}
        ).status_code
        == 422
    )
    db.repo("paymentTransactions").update(hit, {"description": "=HYPERLINK(evil)"})
    csv_text = client.get(f"{API}/payments/transactions/export", headers=admin_headers).text
    assert csv_text.splitlines()[0].startswith("id,orderId") and "'=HYPERLINK" in csv_text

    analyst = identity.create_user(email="ana@example.com", password="An@lyst-Passw0rd!")
    db.repo("users").upsert(analyst.uid, {"role": "analyst", "status": "active"})
    editor = identity.create_user(email="ed@example.com", password="Ed1tor-Passw0rd!")
    db.repo("users").upsert(editor.uid, {"role": "editor", "status": "active"})
    ha, he = headers_for(analyst.uid), headers_for(editor.uid)
    assert client.get(f"{API}/payments/transactions", headers=ha).status_code == 200
    assert client.get(f"{API}/payments/transactions/export", headers=ha).status_code == 200
    assert (
        client.post(
            f"{API}/payments/transactions/{hit}/refund", headers=ha, json={"password": "x"}
        ).status_code
        == 403
    )
    assert client.get(f"{API}/payments/settings", headers=ha).status_code == 403
    assert client.get(f"{API}/payments/transactions", headers=he).status_code == 403


def test_summary(client, admin_headers, provider):
    setup_razorpay(client, admin_headers)
    out = client.post(
        f"{API}/subscriptions/checkout",
        headers=admin_headers,
        json={"planId": "pro_pack", "interval": "annual", "gateway": "razorpay"},
    ).json()
    rzp_webhook(client, captured(out["transactionId"], 2999900))
    s = client.get(f"{API}/payments/summary", headers=admin_headers).json()
    assert s["revenue"] == {"INR": 2999900} and s["byStatus"] == {"captured": 1} and s["successRate"] == 100.0
    assert len(s["series"]["labels"]) == 30 and sum(s["series"]["values"]) == 2999900
    assert s["gatewaysEnabled"] == ["razorpay"]


def test_disabled_gateway_and_unknown_gateway(client, admin_headers, provider):
    setup_razorpay(client, admin_headers, enable=False)
    r = client.post(
        f"{API}/subscriptions/checkout",
        headers=admin_headers,
        json={"planId": "pro_pack", "interval": "monthly", "gateway": "razorpay"},
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "gateway_disabled"
    assert client.post(f"{API}/webhooks/payments/bitcoin", content=b"{}").status_code == 404


# -- signature schemes ---------------------------------------------------------------------------


def _stripe_sig(body: bytes, secret: str, ts: int | None = None) -> str:
    ts = ts or int(time.time())
    return f"t={ts},v1=" + hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()


def test_stripe_webhook_signature_and_tolerance(client, admin_headers, provider, db):
    client.put(
        f"{API}/payments/settings/stripe",
        headers=admin_headers,
        json={
            "public": {"publishableKey": "pk_test_1"},
            "secrets": {"secretKey": "sk_test_1", "webhookSecret": "whsec_s"},
            "currencies": ["INR"],
            "defaultCurrency": "INR",
        },
    )
    client.put(f"{API}/payments/settings/stripe", headers=admin_headers, json={"enabled": True})
    out = client.post(
        f"{API}/subscriptions/checkout",
        headers=admin_headers,
        json={"planId": "pro_pack", "interval": "monthly", "gateway": "stripe"},
    ).json()
    assert out["kind"] == "redirect" and out["params"]["url"].startswith("https://checkout.stripe.com/")
    evt = {
        "id": "evt_s1",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_test_1",
                "payment_intent": "pi_1",
                "payment_status": "paid",
                "amount_total": 299900,
                "currency": "inr",
                "client_reference_id": out["transactionId"],
                "metadata": {"transaction_id": out["transactionId"]},
            }
        },
    }
    body = json.dumps(evt).encode()
    url = f"{API}/webhooks/payments/stripe"
    stale = client.post(
        url, content=body, headers={"Stripe-Signature": _stripe_sig(body, "whsec_s", int(time.time()) - 1000)}
    )
    assert stale.status_code == 400
    assert (
        client.post(url, content=body, headers={"Stripe-Signature": _stripe_sig(body, "nope")}).status_code
        == 400
    )
    assert (
        client.post(url, content=body, headers={"Stripe-Signature": _stripe_sig(body, "whsec_s")}).json()[
            "status"
        ]
        == "captured"
    )
    assert (
        client.get(f"{API}/subscriptions/current", headers=admin_headers).json()["subscription"]["gateway"]
        == "stripe"
    )


def test_paytm_checksum_roundtrip_and_webhook(client, admin_headers, db):
    key = "abcd1234EFGH5678"
    sig = paytm.generate_signature('{"a":1}', key)
    assert paytm.verify_signature('{"a":1}', key, sig) and not paytm.verify_signature('{"a":2}', key, sig)
    client.put(
        f"{API}/payments/settings/paytm",
        headers=admin_headers,
        json={"public": {"merchantId": "MID123", "website": "WEBSTAGING"}, "secrets": {"merchantKey": key}},
    )
    db.repo("paymentTransactions").create(
        {
            "gateway": "paytm",
            "amount": 50000,
            "currency": "INR",
            "status": "pending",
            "purpose": "order",
            "orderId": "txn_paytm1",
            "timeline": [],
            "refunds": [],
            "flags": [],
        },
        "txn_paytm1",
    )
    params = {
        "ORDERID": "txn_paytm1",
        "MID": "MID123",
        "TXNID": "T1",
        "TXNAMOUNT": "500.00",
        "STATUS": "TXN_SUCCESS",
        "CURRENCY": "INR",
        "PAYMENTMODE": "UPI",
        "RESPCODE": "01",
    }
    params["CHECKSUMHASH"] = paytm.generate_signature(paytm.params_string(params), key)
    form = "&".join(f"{k}={httpx.QueryParams({k: v})[k]}" for k, v in params.items())
    r = client.post(
        f"{API}/webhooks/payments/paytm",
        content=form.replace("+", "%2B"),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert r.status_code == 200 and r.json()["status"] == "captured", r.text
    assert db.repo("paymentTransactions").get("txn_paytm1")["capturedAmount"] == 50000
    params["CHECKSUMHASH"] = "tampered"
    bad = "&".join(f"{k}={v}" for k, v in params.items())
    assert client.post(f"{API}/webhooks/payments/paytm", content=bad).status_code == 400


def test_phonepe_callback_authorization(client, admin_headers, db):
    client.put(
        f"{API}/payments/settings/phonepe",
        headers=admin_headers,
        json={
            "public": {"clientId": "C1", "clientVersion": "1", "webhookUsername": "hook"},
            "secrets": {"clientSecret": "cs", "webhookPassword": "pw"},
        },
    )
    db.repo("paymentTransactions").create(
        {
            "gateway": "phonepe",
            "amount": 10000,
            "currency": "INR",
            "status": "pending",
            "purpose": "order",
            "orderId": "OMO1",
            "timeline": [],
            "refunds": [],
            "flags": [],
        },
        "txn_pp1",
    )
    body = json.dumps(
        {
            "event": "checkout.order.completed",
            "payload": {
                "merchantOrderId": "txn_pp1",
                "orderId": "OMO1",
                "state": "COMPLETED",
                "amount": 10000,
                "paymentDetails": [{"transactionId": "TX1", "paymentMode": "UPI_QR"}],
            },
        }
    ).encode()
    good = hashlib.sha256(b"hook:pw").hexdigest()
    url = f"{API}/webhooks/payments/phonepe"
    assert (
        client.post(
            url, content=body, headers={"Authorization": hashlib.sha256(b"hook:wrong").hexdigest()}
        ).status_code
        == 400
    )
    assert client.post(url, content=body, headers={"Authorization": good}).json()["status"] == "captured"
