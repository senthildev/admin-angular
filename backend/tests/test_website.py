import pytest
from tests.conftest import API, install_console


@pytest.fixture(autouse=True)
def reset_limiter():
    from app.services.rate_limit import memory_limiter
    memory_limiter._hits.clear()
    yield
    memory_limiter._hits.clear()


def _h(client):
    h = install_console(client)
    h.pop("uid")
    return h


def test_get_save_and_public_projection(client):
    h = _h(client)
    s = client.get(f"{API}/settings/website", headers=h).json()
    s.pop("updatedAt", None)
    s["branding"]["name"] = "Acme Console"
    s["footer"]["links"] = [{"label": "Privacy", "url": "https://acme.test/privacy"}]
    s["analytics"]["ga4PropertyId"] = "123456789"
    s["theme"]["light"]["primary"] = "#2563eb"
    r = client.put(f"{API}/settings/website", headers=h, json=s)
    assert r.status_code == 200 and r.json()["theme"]["light"]["primary"] == "#2563EB"
    pub = client.get(f"{API}/site/public").json()
    assert pub["branding"]["name"] == "Acme Console" and "ga4PropertyId" not in pub["analytics"]


def test_rejects_bad_colours_and_low_contrast(client):
    h = _h(client)
    s = client.get(f"{API}/settings/website", headers=h).json()
    s.pop("updatedAt", None)
    s["theme"]["light"]["primary"] = "red; background:url(x)"
    assert client.put(f"{API}/settings/website", headers=h, json=s).status_code == 422
    s["theme"]["light"]["primary"] = "#FF3D00"
    s["theme"]["light"]["text"] = "#F5F6F8"  # unreadable on the light surface
    assert client.put(f"{API}/settings/website", headers=h, json=s).status_code == 422
    s["theme"]["light"]["text"] = "#1D2939"
    s["footer"]["links"] = [{"label": "x", "url": "javascript:alert(1)"}]
    assert client.put(f"{API}/settings/website", headers=h, json=s).status_code == 422


def test_theme_change_needs_manage_settings(client, db, identity):
    _h(client)
    db.repo("roles").create({"name": "Web", "permissions": ["website_settings.view", "website_settings.edit", "dashboard.view"], "rank": 20}, "web")
    u = identity.create_user(email="w@example.com", password="x")
    db.repo("users").upsert(u.uid, {"role": "web", "status": "active"})
    h = {"Authorization": f"Bearer token:{u.uid}"}
    s = client.get(f"{API}/settings/website", headers=h).json()
    s.pop("updatedAt", None)
    s["branding"]["tagline"] = "Hello"
    assert client.put(f"{API}/settings/website", headers=h, json=s).status_code == 200
    s["theme"]["preset"] = "blue"
    r = client.put(f"{API}/settings/website", headers=h, json=s)
    assert r.status_code == 403


def test_presets_and_branding_upload(client, uploads):
    h = _h(client)
    p = client.get(f"{API}/settings/website/presets", headers=h).json()["presets"]
    assert set(p) == {"default", "orange", "blue", "green", "purple", "slate"}
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 50
    r = client.post(f"{API}/settings/website/assets", headers=h, data={"slot": "favicon"}, files={"file": ("f.png", png, "image/png")})
    assert r.status_code == 200 and r.json()["slot"] == "favicon" and r.json()["url"]
