from datetime import UTC, datetime, timedelta

from app.repositories.base import Filter
from app.services import feeds
from tests.conftest import API, headers_for

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def make_user(identity, db, role: str, email: str) -> dict:
    u = identity.create_user(email=email, password="Xx!12345678901")
    db.repo("users").upsert(u.uid, {"displayName": role.title(), "role": role, "status": "active"})
    return headers_for(u.uid)


def create(client, h, **over) -> dict:
    body = {"title": "Hello World", "type": "blog", "content": "<p>Hi</p>", **over}
    r = client.post(f"{API}/feeds", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def test_create_generates_unique_slug_and_sanitizes(client, admin_headers):
    a = create(
        client,
        admin_headers,
        content='<p onclick="x()">Hi<script>alert(1)</script><a href="javascript:x">j</a></p>',
    )
    b = create(client, admin_headers)
    assert a["slug"] == "hello-world" and b["slug"] == "hello-world-2"
    assert "script" not in a["content"] and "onclick" not in a["content"] and "javascript" not in a["content"]
    assert a["status"] == "draft" and a["authorName"] == "Olivia Owner"


def test_slug_conflict_on_update(client, admin_headers):
    create(client, admin_headers, title="One")
    b = create(client, admin_headers, title="Two")
    r = client.patch(f"{API}/feeds/{b['id']}", json={"slug": "one"}, headers=admin_headers)
    assert r.status_code == 409 and r.json()["error"]["code"] == "slug_taken"


def test_event_fields_validated_and_kept_only_for_events(client, admin_headers):
    r = client.post(
        f"{API}/feeds",
        headers=admin_headers,
        json={"title": "Meetup", "type": "event", "timezone": "Mars/Base"},
    )
    assert r.status_code == 422
    start = datetime.now(UTC) + timedelta(days=3)
    ev = create(
        client,
        admin_headers,
        title="Meetup",
        type="event",
        startAt=start.isoformat(),
        endAt=(start + timedelta(hours=2)).isoformat(),
        timezone="Asia/Kolkata",
        venue="Chennai",
    )
    assert ev["venue"] == "Chennai"
    blog = create(client, admin_headers, title="Post", venue="ignored")
    assert "venue" not in blog
    bad = client.post(
        f"{API}/feeds",
        headers=admin_headers,
        json={
            "title": "X",
            "type": "event",
            "startAt": start.isoformat(),
            "endAt": (start - timedelta(hours=1)).isoformat(),
        },
    )
    assert bad.status_code == 422


def test_publish_unpublish_archive_and_public_api(client, admin_headers, db):
    f = create(client, admin_headers)
    assert client.get(f"{API}/feeds/public/{f['slug']}").status_code == 404
    r = client.post(f"{API}/feeds/{f['id']}/publish", headers=admin_headers)
    assert r.json()["status"] == "published" and r.json()["publishedAt"]
    pub = client.get(f"{API}/feeds/public/{f['slug']}").json()
    assert pub["title"] == "Hello World" and "authorUid" not in pub and "searchTokens" not in pub
    lst = client.get(f"{API}/feeds/public").json()
    assert lst["pagination"]["total_items"] == 1 and "content" not in lst["items"][0]
    assert db.repo("notifications").count([Filter("permission", "==", "feeds.view")]) == 1
    client.post(f"{API}/feeds/{f['id']}/unpublish", headers=admin_headers)
    assert client.get(f"{API}/feeds/public/{f['slug']}").status_code == 404
    assert client.post(f"{API}/feeds/{f['id']}/archive", headers=admin_headers).json()["status"] == "archived"


def test_schedule_and_publish_due_is_idempotent(client, admin_headers, db):
    f = create(client, admin_headers)
    past = client.post(
        f"{API}/feeds/{f['id']}/schedule",
        headers=admin_headers,
        json={"scheduledAt": (datetime.now(UTC) - timedelta(minutes=1)).isoformat()},
    )
    assert past.status_code == 422
    soon = datetime.now(UTC) + timedelta(seconds=1)
    r = client.post(
        f"{API}/feeds/{f['id']}/schedule", headers=admin_headers, json={"scheduledAt": soon.isoformat()}
    )
    assert r.json()["status"] == "scheduled"
    db.repo("feeds").update(f["id"], {"scheduledAt": datetime.now(UTC) - timedelta(seconds=5)})
    assert feeds.publish_due(db) == 1
    assert feeds.publish_due(db) == 0
    assert db.repo("feeds").get(f["id"])["status"] == "published"


def test_list_filters_search_sort_and_pagination(client, admin_headers):
    for i in range(5):
        create(
            client,
            admin_headers,
            title=f"Post {i} kubernetes" if i % 2 else f"Post {i}",
            type="tech_news" if i % 2 else "blog",
        )
    r = client.get(f"{API}/feeds", params={"type": "tech_news"}, headers=admin_headers).json()
    assert r["pagination"]["total_items"] == 2
    r = client.get(f"{API}/feeds", params={"search": "kuber"}, headers=admin_headers).json()
    assert r["pagination"]["total_items"] == 2
    r = client.get(f"{API}/feeds", params={"page_size": 2, "page": 3}, headers=admin_headers).json()
    assert len(r["items"]) == 1 and r["pagination"]["total_pages"] == 3
    assert client.get(f"{API}/feeds", params={"sort": "drop table"}, headers=admin_headers).status_code == 422
    assert client.get(f"{API}/feeds", params={"status": "weird"}, headers=admin_headers).status_code == 422


def test_bulk_actions(client, admin_headers):
    ids = [create(client, admin_headers, title=f"B{i}")["id"] for i in range(3)]
    r = client.post(
        f"{API}/feeds/bulk", headers=admin_headers, json={"ids": ids[:2], "action": "publish"}
    ).json()
    assert len(r["done"]) == 2
    r = client.post(
        f"{API}/feeds/bulk", headers=admin_headers, json={"ids": [ids[2], "missing"], "action": "delete"}
    ).json()
    assert r["done"] == [ids[2]] and r["failed"][0]["id"] == "missing"


def test_permissions(client, admin_headers, identity, db):
    f = create(client, admin_headers)
    analyst = make_user(identity, db, "analyst", "an@example.com")
    editor = make_user(identity, db, "editor", "ed@example.com")
    assert client.get(f"{API}/feeds", headers=analyst).status_code == 200
    assert client.post(f"{API}/feeds", headers=analyst, json={"title": "x"}).status_code == 403
    assert client.post(f"{API}/feeds/{f['id']}/publish", headers=editor).status_code == 200
    assert client.delete(f"{API}/feeds/{f['id']}", headers=editor).status_code == 403
    assert (
        client.post(
            f"{API}/feeds/bulk", headers=editor, json={"ids": [f["id"]], "action": "delete"}
        ).status_code
        == 403
    )
    assert client.get(f"{API}/feeds").status_code == 401


def test_delete_removes_owned_assets(client, admin_headers, uploads, db):
    up = client.post(
        f"{API}/assets",
        headers=admin_headers,
        data={"kind": "feed"},
        files={"file": ("a.png", PNG, "image/png")},
    ).json()
    f = create(
        client,
        admin_headers,
        featuredImage={"assetId": up["id"], "url": up["url"]},
        content=f'<p><img src="https://x.test/a.png" data-asset-id="{up["id"]}"></p>',
    )
    assert db.repo("assets").get(up["id"])["related"] == f"feed:{f['id']}"
    assert "data-asset-id" in f["content"]
    client.delete(f"{API}/feeds/{f['id']}", headers=admin_headers)
    assert db.repo("assets").get(up["id"]) is None and not uploads.objects


def test_preview_sanitizes(client, admin_headers):
    r = client.post(
        f"{API}/feeds/preview", headers=admin_headers, json={"content": "<h2>T</h2><iframe src='x'></iframe>"}
    ).json()
    assert r["html"] == "<h2>T</h2>"


def test_upcoming_events(client, admin_headers, db):
    soon = datetime.now(UTC) + timedelta(days=1)
    create(client, admin_headers, title="Later", type="event", startAt=(soon + timedelta(days=5)).isoformat())
    create(client, admin_headers, title="Soon", type="event", startAt=soon.isoformat())
    create(
        client,
        admin_headers,
        title="Past",
        type="event",
        startAt=(datetime.now(UTC) - timedelta(days=1)).isoformat(),
    )
    assert [e["title"] for e in feeds.upcoming_events(db)] == ["Soon", "Later"]
