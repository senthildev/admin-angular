from datetime import UTC, datetime, timedelta

from tests.conftest import API, install_console


def _setup(client):
    h = install_console(client)
    h.pop("uid")
    return h


def test_dashboard_summary_and_charts(client, db):
    h = _setup(client)
    t = datetime.now(UTC)
    db.repo("feeds").create({"type": "event", "title": "Hiring Day", "status": "published", "publishedAt": t,
                             "startAt": t + timedelta(days=3), "searchTokens": ["hi", "hir", "hiring"]})
    db.repo("feeds").create({"type": "blog", "title": "Launch", "status": "scheduled", "scheduledAt": t + timedelta(days=1)})
    s = client.get(f"{API}/dashboard/summary", headers=h).json()
    assert s["totalUsers"] == 1 and s["totalEvents"] == 1 and s["totalBlogs"] == 1
    assert s["totalVisits"] is None and s["analyticsConfigured"] is False and s["activeUsers"] == 1
    c = client.get(f"{API}/dashboard/charts", params={"range": "7d"}, headers=h).json()
    assert len(c["labels"]) == 7 and sum(c["registrations"]) == 1 and sum(c["published"]) == 1 and c["visits"] is None
    assert client.get(f"{API}/dashboard/charts", params={"range": "custom"}, headers=h).status_code == 422
    up = client.get(f"{API}/dashboard/upcoming", headers=h).json()["items"]
    assert [i["kind"] for i in up] == ["scheduled", "event"]
    recent = client.get(f"{API}/dashboard/recent-users", headers=h).json()["items"]
    assert recent[0]["username"] == "owner"


def test_search_groups_are_permission_filtered(client, db):
    h = _setup(client)
    db.repo("feeds").create({"type": "event", "title": "Hiring Day", "status": "draft", "searchTokens": ["hiring"]})
    groups = {g["type"]: g for g in client.get(f"{API}/search", params={"q": "owner"}, headers=h).json()["groups"]}
    assert groups["users"]["items"][0]["route"].startswith("/users/")
    groups = {g["type"]: g for g in client.get(f"{API}/search", params={"q": "hiring"}, headers=h).json()["groups"]}
    assert groups["events"]["items"][0]["title"] == "Hiring Day"
    groups = {g["type"] for g in client.get(f"{API}/search", params={"q": "theme"}, headers=h).json()["groups"]}
    assert "pages" in groups
    assert client.get(f"{API}/search", params={"q": "a"}, headers=h).status_code == 422


def test_notifications_read_flow(client, db):
    h = _setup(client)
    from app.services.notifications import notify
    notify(db, title="Payment received", type="payment", permission="payment.view")
    notify(db, title="Hidden", permission="nope.view")
    assert client.get(f"{API}/notifications/unread-count", headers=h).json()["count"] == 1
    items = client.get(f"{API}/notifications", headers=h).json()["items"]
    assert [i["title"] for i in items] == ["Payment received"]
    assert client.post(f"{API}/notifications/{items[0]['id']}/read", headers=h).json()["ok"]
    assert client.get(f"{API}/notifications/unread-count", headers=h).json()["count"] == 0
    hidden = next(n for n in db.repo("notifications").scan() if n["title"] == "Hidden")
    assert client.post(f"{API}/notifications/{hidden['id']}/read", headers=h).status_code == 404
    notify(db, title="Another", permission="users.view")
    assert client.post(f"{API}/notifications/read-all", headers=h).json()["updated"] == 1


def test_audit_listing_filters(client):
    h = _setup(client)
    page = client.get(f"{API}/audit", params={"action": "auth.login"}, headers=h).json()
    assert page["pagination"]["total_items"] == 1 and page["items"][0]["action"] == "auth.login"
    all_ = client.get(f"{API}/audit", headers=h).json()
    assert all_["pagination"]["total_items"] >= 4
    assert client.get(f"{API}/audit", params={"severity": "bogus"}, headers=h).status_code == 422
