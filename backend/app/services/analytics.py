"""Website analytics reporting through the Google Analytics 4 Data API (server-side).

The browser's Firebase Analytics SDK only *collects* events; historical reports come from GA4
via this adapter, using Application Default Credentials. The service account running the API
needs the "Viewer" role on the GA4 property (Admin → Property access management).

Every report returns either data or `{"configured": False, "reason": ...}` — missing data is
never reported as zero. Reports are cached in `analyticsCache` (1 hour) with `lastRefreshedAt`.

Contract used by the dashboard: `overview(db, start, end)` → dict of metrics, or None when
reporting isn't configured or unavailable.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any, Protocol

from app.core.config import get_settings
from app.core.exceptions import ValidationFailed
from app.repositories.base import Database, now

logger = logging.getLogger("admin.analytics")

CACHE = "analyticsCache"
CACHE_TTL = timedelta(hours=1)
MAX_DAYS = 400


class ReportRunner(Protocol):
    def run(self, property_id: str, dimensions: list[str], metrics: list[str], start: date, end: date,
            limit: int = 100, order_by: str | None = None) -> list[dict]: ...


class Ga4Runner:
    """google-analytics-data (optional dependency group "analytics")."""

    def __init__(self) -> None:
        from google.analytics.data_v1beta import BetaAnalyticsDataClient

        self.client = BetaAnalyticsDataClient()

    def run(self, property_id, dimensions, metrics, start, end, limit=100, order_by=None):
        from google.analytics.data_v1beta.types import DateRange, Dimension, Metric, OrderBy, RunReportRequest

        req = RunReportRequest(
            property=f"properties/{property_id}",
            dimensions=[Dimension(name=d) for d in dimensions],
            metrics=[Metric(name=m) for m in metrics],
            date_ranges=[DateRange(start_date=start.isoformat(), end_date=end.isoformat())],
            limit=limit,
            order_bys=[OrderBy(metric=OrderBy.MetricOrderBy(metric_name=order_by), desc=True)] if order_by else [],
        )
        resp = self.client.run_report(req)
        rows = []
        for r in resp.rows:
            row: dict[str, Any] = {d: v.value for d, v in zip(dimensions, r.dimension_values, strict=False)}
            for m, v in zip(metrics, r.metric_values, strict=False):
                try:
                    row[m] = float(v.value) if "." in v.value else int(v.value)
                except ValueError:
                    row[m] = 0
            rows.append(row)
        return rows


#: Tests replace this with a fake runner factory.
runner_factory: Callable[[], ReportRunner] = Ga4Runner


def property_id(db: Database) -> str:
    doc = db.repo("systemSettings").get("website") or {}
    return str(((doc.get("analytics") or {}).get("ga4PropertyId")) or get_settings().ga4_property_id or "").strip()


def status(db: Database) -> dict:
    pid = property_id(db)
    if not pid:
        return {"configured": False, "reason": "Add your GA4 property ID in Website Settings → Website Analytics."}
    if not pid.isdigit():
        return {"configured": False, "reason": "The GA4 property ID must be numeric (e.g. 123456789)."}
    return {"configured": True, "propertyId": pid}


def parse_range(range_: str = "30d", start: str = "", end: str = "") -> tuple[date, date]:
    today = date.today()
    if start or end:
        try:
            s, e = date.fromisoformat(start), date.fromisoformat(end or today.isoformat())
        except ValueError as exc:
            raise ValidationFailed("Dates must be YYYY-MM-DD.") from exc
    else:
        days = {"7d": 7, "30d": 30, "90d": 90}.get(range_)
        if not days:
            raise ValidationFailed("Range must be 7d, 30d, 90d or a custom start/end.")
        s, e = today - timedelta(days=days - 1), today
    if s > e:
        raise ValidationFailed("The start date is after the end date.")
    if (e - s).days > MAX_DAYS or e > today + timedelta(days=1):
        raise ValidationFailed(f"Choose a range of at most {MAX_DAYS} days, ending today or earlier.")
    return s, e


def _cached(db: Database, key: str, compute: Callable[[], dict], refresh: bool) -> dict:
    doc_id = hashlib.sha256(key.encode()).hexdigest()[:40]
    repo = db.repo(CACHE)
    hit = None if refresh else repo.get(doc_id)
    if hit and hit.get("expiresAt") and hit["expiresAt"] > now():
        return {**json.loads(hit["payload"]), "lastRefreshedAt": hit.get("lastRefreshedAt"), "cached": True}
    data = compute()
    ts = now()
    repo.upsert(doc_id, {"payload": json.dumps(data, default=str), "lastRefreshedAt": ts, "expiresAt": ts + CACHE_TTL})
    return {**data, "lastRefreshedAt": ts, "cached": False}


def _report(db: Database, kind: str, start: date, end: date, refresh: bool, compute: Callable[[ReportRunner, str], dict]) -> dict:
    st = status(db)
    if not st["configured"]:
        return st
    pid = st["propertyId"]
    try:
        return {"configured": True, "start": start.isoformat(), "end": end.isoformat(),
                **_cached(db, f"{kind}:{pid}:{start}:{end}", lambda: compute(runner_factory(), pid), refresh)}
    except ImportError:
        return {"configured": False, "reason": "Install the analytics extra on the server: uv sync --extra analytics."}
    except Exception as exc:  # noqa: BLE001 - surfaced as "unavailable", never as zeros
        logger.warning("GA4 report failed: %s", type(exc).__name__)
        return {"configured": True, "available": False,
                "reason": "Google Analytics didn't return data. Check that the API's service account has Viewer access to the property."}


OVERVIEW_METRICS = ["activeUsers", "newUsers", "sessions", "screenPageViews", "engagementRate", "averageSessionDuration"]


def _sum(rows: list[dict]) -> dict:
    out = {}
    for m in OVERVIEW_METRICS:
        vals = [r.get(m) for r in rows if r.get(m) is not None]
        out[m] = (sum(vals) / len(vals) if m in ("engagementRate", "averageSessionDuration") else sum(vals)) if vals else None
    return out


def report_overview(db: Database, start: date, end: date, refresh: bool = False) -> dict:
    def compute(r: ReportRunner, pid: str) -> dict:
        totals = r.run(pid, [], OVERVIEW_METRICS, start, end, limit=1)
        span = (end - start).days + 1
        prev = r.run(pid, [], OVERVIEW_METRICS, start - timedelta(days=span), start - timedelta(days=1), limit=1)
        series = r.run(pid, ["date"], ["activeUsers", "sessions", "screenPageViews"], start, end, limit=MAX_DAYS + 1)
        series.sort(key=lambda x: x.get("date", ""))
        cur, before = _sum(totals), _sum(prev)
        change = {m: (round((cur[m] - before[m]) / before[m] * 100, 1) if cur[m] is not None and before[m] else None)
                  for m in OVERVIEW_METRICS}
        return {"available": bool(totals), "totals": cur, "previous": before, "changePct": change,
                "series": [{"date": f"{x['date'][:4]}-{x['date'][4:6]}-{x['date'][6:]}" if len(str(x.get("date", ""))) == 8 else x.get("date"),
                            "activeUsers": x.get("activeUsers"), "sessions": x.get("sessions"),
                            "pageViews": x.get("screenPageViews")} for x in series]}

    return _report(db, "overview", start, end, refresh, compute)


def _table(kind: str, dims: list[str], metrics: list[str], limit: int):
    def fn(db: Database, start: date, end: date, refresh: bool = False) -> dict:
        def compute(r: ReportRunner, pid: str) -> dict:
            rows = r.run(pid, dims, metrics, start, end, limit=limit, order_by=metrics[0])
            return {"available": True, "rows": rows}

        return _report(db, kind, start, end, refresh, compute)

    return fn


report_pages = _table("pages", ["pagePath", "pageTitle"], ["screenPageViews", "activeUsers"], 25)
report_traffic = _table("traffic", ["sessionDefaultChannelGroup"], ["sessions", "activeUsers"], 15)
report_devices = _table("devices", ["deviceCategory"], ["activeUsers", "sessions"], 10)
report_geo = _table("geo", ["country"], ["activeUsers", "sessions"], 20)


def overview(db: Database, start: date, end: date) -> dict | None:
    """Dashboard contract: metrics dict or None (not configured / unavailable)."""
    out = report_overview(db, start, end)
    if not out.get("configured") or out.get("available") is False:
        return None
    t = out["totals"]
    return {"activeUsers": t["activeUsers"], "newUsers": t["newUsers"], "visits": t["sessions"],
            "pageViews": t["screenPageViews"], "engagementRate": t["engagementRate"],
            "changePct": out["changePct"], "series": out["series"], "lastRefreshedAt": out.get("lastRefreshedAt")}
