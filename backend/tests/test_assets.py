from datetime import UTC, datetime, timedelta

from tests.conftest import API, headers_for

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
PDF = b"%PDF-1.4\n%fake"


def upload(client, h, kind="feed", data=PNG, name="a.png", related=""):
    return client.post(
        f"{API}/assets",
        headers=h,
        data={"kind": kind, "related": related},
        files={"file": (name, data, "application/octet-stream")},
    )


def user(identity, db, role, email):
    u = identity.create_user(email=email, password="Xx!12345678901")
    db.repo("users").upsert(u.uid, {"role": role, "status": "active"})
    return headers_for(u.uid)


def test_upload_detects_type_from_bytes(client, admin_headers, uploads):
    r = upload(client, admin_headers)
    assert r.status_code == 200 and r.json()["mimeType"] == "image/png" and r.json()["public"] is True
    assert r.json()["url"].startswith("http")
    bad = upload(client, admin_headers, data=b"<svg onload=alert(1)>", name="x.png")
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "unsupported_file"
    wrong_kind = upload(client, admin_headers, kind="avatar", data=PDF, name="x.pdf")
    assert wrong_kind.status_code == 422


def test_attachments_are_private_and_streamed(client, admin_headers, uploads):
    a = upload(client, admin_headers, kind="attachment", data=PDF, name="report.pdf").json()
    assert a["public"] is False and a["url"] == ""
    r = client.get(f"{API}/assets/{a['id']}/content", headers=admin_headers)
    assert r.status_code == 200 and r.content == PDF and r.headers["content-type"] == "application/pdf"
    assert client.get(f"{API}/assets/{a['id']}/content").status_code == 401


def test_permissions_by_kind(client, admin_headers, identity, db, uploads):
    analyst = user(identity, db, "analyst", "a@example.com")
    assert upload(client, analyst).status_code == 403
    editor = user(identity, db, "editor", "e@example.com")
    assert upload(client, editor).status_code == 200
    assert upload(client, editor, kind="branding").status_code == 403
    mine = upload(client, admin_headers).json()
    support = user(identity, db, "support_agent", "s@example.com")
    assert (
        client.delete(f"{API}/assets/{mine['id']}", headers=support).status_code == 404
    )  # can't even see it
    assert client.delete(f"{API}/assets/{mine['id']}", headers=editor).status_code == 200


def test_list_by_related_and_cleanup_orphans(client, admin_headers, db, uploads):
    kept = upload(client, admin_headers, related="feed:abc").json()
    orphan = upload(client, admin_headers).json()
    fresh = upload(client, admin_headers).json()
    items = client.get(f"{API}/assets", params={"related": "feed:abc"}, headers=admin_headers).json()["items"]
    assert [i["id"] for i in items] == [kept["id"]]
    # Backdate the orphan
    from app.repositories.postgresql.repository import documents

    with db.engine.begin() as c:
        c.execute(
            documents.update()
            .where(documents.c.id == orphan["id"])
            .values(created_at=datetime.now(UTC) - timedelta(days=2))
        )
    r = client.post(f"{API}/assets/cleanup", headers=admin_headers).json()
    assert r["removed"] == 1
    assert (
        db.repo("assets").get(orphan["id"]) is None
        and db.repo("assets").get(fresh["id"])
        and db.repo("assets").get(kept["id"])
    )
