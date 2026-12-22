"""Aggregates over `aiCalls` for the Observability tab."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta

from app.repositories.base import Database, Filter
from app.services.ai.gateway import CALLS, month_to_date
from app.services.ai.util import aware

SCAN_LIMIT = 5000


def _percentile(values: list[int], p: float) -> int:
    if not values:
        return 0
    s = sorted(values)
    k = max(0, min(len(s) - 1, round(p / 100 * (len(s) - 1))))
    return s[k]


def summary(db: Database, days: int) -> dict:
    since = datetime.now(UTC) - timedelta(days=days)
    calls = db.repo(CALLS).scan([Filter("createdAt", ">=", since)], order_by="createdAt", descending=True,
                                limit=SCAN_LIMIT)
    by: dict[str, dict[str, dict]] = {"provider": defaultdict(lambda: {"calls": 0, "cost": 0.0, "tokens": 0}),
                                      "model": defaultdict(lambda: {"calls": 0, "cost": 0.0, "tokens": 0}),
                                      "feature": defaultdict(lambda: {"calls": 0, "cost": 0.0, "tokens": 0})}
    daily: dict[str, dict] = {}
    for i in range(days):
        d = (datetime.now(UTC) - timedelta(days=days - 1 - i)).strftime("%Y-%m-%d")
        daily[d] = {"date": d, "calls": 0, "errors": 0, "cost": 0.0}
    latencies, errors, tokens, cost, unpriced = [], 0, 0, 0.0, 0
    for c in calls:
        t = int(c.get("inputTokens", 0)) + int(c.get("outputTokens", 0))
        cc = float(c.get("estimatedCost", 0) or 0)
        tokens += t
        cost += cc
        if c.get("status") == "error":
            errors += 1
        else:
            latencies.append(int(c.get("latencyMs", 0)))
            if not c.get("priced"):
                unpriced += 1
        for key, name in (("provider", c.get("provider", "")), ("model", f"{c.get('provider')}:{c.get('model')}"),
                          ("feature", c.get("feature", ""))):
            row = by[key][name]
            row["calls"] += 1
            row["cost"] = round(row["cost"] + cc, 6)
            row["tokens"] += t
        created = aware(c.get("createdAt"))
        if created:
            day = created.astimezone(UTC).strftime("%Y-%m-%d")
            if day in daily:
                daily[day]["calls"] += 1
                daily[day]["cost"] = round(daily[day]["cost"] + cc, 6)
                if c.get("status") == "error":
                    daily[day]["errors"] += 1
    n = len(calls)
    recent = [{k: c.get(k) for k in ("id", "createdAt", "feature", "provider", "model", "status", "inputTokens",
                                     "outputTokens", "images", "estimatedCost", "priced", "latencyMs", "errorCode", "uid")}
              for c in calls[:25]]
    return {
        "rangeDays": days,
        "totals": {"calls": n, "errors": errors, "errorRate": round(errors / n * 100, 1) if n else 0.0,
                   "tokens": tokens, "cost": round(cost, 4), "unpricedCalls": unpriced,
                   "latencyP50": _percentile(latencies, 50), "latencyP95": _percentile(latencies, 95)},
        "byProvider": _rows(by["provider"]), "byModel": _rows(by["model"]), "byFeature": _rows(by["feature"]),
        "daily": list(daily.values()), "recent": recent, "truncated": n >= SCAN_LIMIT,
        "monthToDate": month_to_date(db),
    }


def _rows(d: dict) -> list[dict]:
    return sorted(({"name": k, **v} for k, v in d.items()), key=lambda r: (-r["cost"], -r["calls"]))
