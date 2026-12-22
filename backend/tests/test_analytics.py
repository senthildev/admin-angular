from datetime import date

import pytest

from app.services import analytics
from tests.conftest import API, install_console


@pytest.fixture(autouse=True)
def reset_limiter():
    from app.services.rate_limit import memory_limiter
    memory_limiter._hits.clear()
    yield
    memory_limiter._hits.clear()


class FakeRunner:
    calls = 0

    def run(self, property_id, dimensions, metrics, start, end, limit=100, order_by=None):
        FakeRunner.calls += 1
        if dimensions == ["date"]:
            return [{"date": "20261020", "activeUsers": 5, "sessions": 7, "screenPageViews": 20}]
        if not dimensions:
            base = 100 if start >= date.today().replace(day=1) or (end - start).days < 400 else 0
            return [{"activeUsers": base, "newUsers": 40, "sessions": 150, "screenPageViews": 500,
                     "engagementRate": 0.6, "averageSessionDuration": 80.0}]
        return [{dimensions[0]: "/home", metrics[0]: 42, metrics[-1]: 10}]


@pytest.fixture
def h(client):
    h = install_console(client)
    h.pop("uid")
    return h


def _configure(client, h):
    s = client.get(f"{API}/settings/website", headers=h).json()
    s.pop("updatedAt", None)
    s["analytics"]["ga4PropertyId"] = "123456789"
    assert client.put(f"{API}/settings/website", headers=h, json=s).status_code == 200


def test_not_configured_is_explicit(client, h, db):
    r = client.get(f"{API}/analytics/overview?range=7d", headers=h).json()
    assert r["configured"] is False and "reason" in r and "totals" not in r
    assert analytics.overview(db, date.today(), date.today()) is None


def test_reports_and_cache(client, h, monkeypatch, db):
    monkeypatch.setattr(analytics, "runner_factory", FakeRunner)
    _configure(client, h)
    FakeRunner.calls = 0
    r = client.get(f"{API}/analytics/overview?range=30d", headers=h).json()
    assert r["configured"] and r["totals"]["activeUsers"] == 100 and r["lastRefreshedAt"]
    assert r["series"][0]["date"] == "2026-10-20"
    calls = FakeRunner.calls
    assert client.get(f"{API}/analytics/overview?range=30d", headers=h).json()["cached"] is True
    assert FakeRunner.calls == calls
    assert client.get(f"{API}/analytics/overview?range=30d&refresh=true", headers=h).json()["cached"] is False
    pages = client.get(f"{API}/analytics/pages?range=7d", headers=h).json()
    assert pages["rows"][0]["pagePath"] == "/home"
    assert analytics.overview(db, *analytics.parse_range("30d"))["visits"] == 150


def test_ga4_failure_is_unavailable_not_zero(client, h, monkeypatch):
    class Boom:
        def run(self, *a, **k):
            raise RuntimeError("permission denied")

    monkeypatch.setattr(analytics, "runner_factory", Boom)
    _configure(client, h)
    r = client.get(f"{API}/analytics/traffic?range=7d", headers=h).json()
    assert r["available"] is False and "rows" not in r


def test_range_validation(client, h):
    assert client.get(f"{API}/analytics/overview?range=1y", headers=h).status_code == 422
    assert client.get(f"{API}/analytics/overview?range=custom&start=2026-05-01&end=2026-01-01", headers=h).status_code == 422


def test_dashboard_uses_analytics_when_configured(client, h, monkeypatch):
    """The dashboard reads the overview contract (visits/series) and traffic rows correctly."""
    monkeypatch.setattr(analytics, "runner_factory", FakeRunner)
    _configure(client, h)
    s = client.get(f"{API}/dashboard/summary", headers=h).json()
    assert s["analyticsConfigured"] is True and s["totalVisits"] == 150
    c = client.get(f"{API}/dashboard/charts", params={"range": "7d"}, headers=h).json()
    assert isinstance(c["visits"], list) and len(c["visits"]) == 7
    assert c["trafficSources"] and set(c["trafficSources"][0]) == {"source", "sessions"}
