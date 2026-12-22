from datetime import timedelta

import httpx
import pytest

from app.integrations.payments import base as pay_base
from app.repositories.base import now
from app.services.subscriptions import service
from tests.conftest import API, headers_for
from tests.test_payments import Provider, captured, rzp_webhook, setup_razorpay


@pytest.fixture
def provider():
    p = Provider()
    pay_base.set_transport(httpx.MockTransport(p))
    yield p
    pay_base.set_transport(None)


def test_seeded_plans_come_from_the_database(client, admin_headers):
    items = client.get(f"{API}/subscriptions/plans", headers=admin_headers).json()["items"]
    assert [p["name"] for p in items] == ["Starter Basic", "Pro Pack", "Enterprise Plus"]
    assert items[1]["prices"]["half_yearly"] == 16499 and items[1]["highlight"] is True


def test_plan_crud_and_validation(client, admin_headers):
    base = {"name": "Team", "prices": {"monthly": 499}, "features": ["A"], "currency": "INR"}
    assert (
        client.post(
            f"{API}/subscriptions/plans", headers=admin_headers, json={**base, "id": "Bad Id"}
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"{API}/subscriptions/plans", headers=admin_headers, json={**base, "id": "team", "prices": {}}
        ).status_code
        == 422
    )
    created = client.post(f"{API}/subscriptions/plans", headers=admin_headers, json={**base, "id": "team"})
    assert created.status_code == 201 and created.json()["prices"] == {"monthly": 499.0}
    assert (
        client.post(
            f"{API}/subscriptions/plans", headers=admin_headers, json={**base, "id": "team"}
        ).status_code
        == 409
    )
    upd = client.patch(
        f"{API}/subscriptions/plans/team",
        headers=admin_headers,
        json={"active": False, "prices": {"monthly": 599, "annual": 5999}},
    )
    assert upd.json()["active"] is False and upd.json()["prices"]["annual"] == 5999
    active = [
        p["id"] for p in client.get(f"{API}/subscriptions/plans", headers=admin_headers).json()["items"]
    ]
    assert "team" not in active
    every = [
        p["id"]
        for p in client.get(f"{API}/subscriptions/plans", headers=admin_headers, params={"all": True}).json()[
            "items"
        ]
    ]
    assert "team" in every
    assert client.delete(f"{API}/subscriptions/plans/team", headers=admin_headers).json() == {"ok": True}


def test_plan_management_requires_permission(client, admin_headers, identity, db):
    u = identity.create_user(email="sup@example.com", password="Supp0rt-Passw0rd!")
    db.repo("users").upsert(u.uid, {"role": "support_agent", "status": "active"})
    h = headers_for(u.uid)
    assert client.get(f"{API}/subscriptions/current", headers=h).status_code == 200
    assert client.get(f"{API}/subscriptions/plans", headers=h, params={"all": True}).status_code == 403
    assert (
        client.post(
            f"{API}/subscriptions/plans", headers=h, json={"id": "x1", "name": "X", "prices": {"monthly": 1}}
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"{API}/subscriptions/checkout",
            headers=h,
            json={"planId": "pro_pack", "interval": "monthly", "gateway": "razorpay"},
        ).status_code
        == 403
    )


def test_current_without_gateway_explains_payments_disabled(client, admin_headers):
    cur = client.get(f"{API}/subscriptions/current", headers=admin_headers).json()
    assert (
        cur["subscription"]["status"] == "none" and cur["paymentsEnabled"] is False and cur["gateways"] == []
    )
    assert cur["usage"][0]["key"] == "admins" and cur["usage"][0]["used"] == 1


def _activate(client, h, plan="pro_pack", interval="monthly", amount=299900, event_id="evt_1"):
    out = client.post(
        f"{API}/subscriptions/checkout",
        headers=h,
        json={"planId": plan, "interval": interval, "gateway": "razorpay"},
    ).json()
    rzp_webhook(client, captured(out["transactionId"], amount), event_id=event_id)
    return out["transactionId"]


def test_renewal_extends_period_and_cancel_resume(client, admin_headers, provider, db):
    setup_razorpay(client, admin_headers)
    _activate(client, admin_headers)
    first = client.get(f"{API}/subscriptions/current", headers=admin_headers).json()["subscription"]
    _activate(client, admin_headers, event_id="evt_2")
    second = client.get(f"{API}/subscriptions/current", headers=admin_headers).json()["subscription"]
    assert second["renewsAt"] > first["renewsAt"]
    hist = client.get(f"{API}/subscriptions/history", headers=admin_headers).json()["history"]
    assert {h["action"] for h in hist} == {"subscribe", "renew"}
    c = client.post(f"{API}/subscriptions/cancel", headers=admin_headers, json={"cancel": True}).json()
    assert c["subscription"]["cancelAtPeriodEnd"] is True and c["subscription"]["status"] == "active"
    r = client.post(f"{API}/subscriptions/cancel", headers=admin_headers, json={"cancel": False}).json()
    assert r["subscription"]["cancelAtPeriodEnd"] is False


def test_effective_status_after_period_end(db):
    past = now() - timedelta(days=1)
    assert service._effective({"planId": "p", "status": "active", "renewsAt": past})["status"] == "past_due"
    assert (
        service._effective({"planId": "p", "status": "active", "renewsAt": past, "cancelAtPeriodEnd": True})[
            "status"
        ]
        == "expired"
    )
    assert service._effective({})["status"] == "none"


def test_cancel_without_subscription(client, admin_headers):
    r = client.post(f"{API}/subscriptions/cancel", headers=admin_headers, json={"cancel": True})
    assert r.status_code == 409 and r.json()["error"]["code"] == "no_active_subscription"


def test_invoice_html_escapes_content(client, admin_headers, provider, db):
    setup_razorpay(client, admin_headers)
    client.patch(
        f"{API}/subscriptions/plans/pro_pack", headers=admin_headers, json={"name": "<script>x</script>"}
    )
    _activate(client, admin_headers)
    inv = client.get(f"{API}/subscriptions/history", headers=admin_headers).json()["invoices"][0]
    page = client.get(f"{API}/subscriptions/invoices/{inv['id']}", headers=admin_headers)
    assert "<script>" not in page.text and "&lt;script&gt;" in page.text
    assert "default-src 'none'" in page.headers["content-security-policy"]
