"""Every AI call goes through here: routing (feature → provider/model), budget hard stop, PII
redaction, the provider call, cost estimate, the `aiCalls` log, monthly usage counters
(`aiUsage/{yyyy-mm}`) and budget-threshold notifications.

Prompts are not stored unless "log prompts" is enabled (then truncated, after redaction).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime

from app.core.exceptions import AppError, NotConfigured, ValidationFailed
from app.integrations.ai import registry
from app.integrations.ai.base import ImageResult, Message, TextResult
from app.repositories.base import Database
from app.services import notifications
from app.services.ai import config as ai_config

logger = logging.getLogger("admin.ai")

CALLS = "aiCalls"
USAGE = "aiUsage"

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE = re.compile(r"(?<![\w])\+?\d[\d\s().-]{7,}\d(?![\w])")


class BudgetExceeded(AppError):
    status_code, code = 402, "ai_budget_exceeded"


def redact(text: str) -> str:
    return PHONE.sub("[phone]", EMAIL.sub("[email]", text or ""))


def month_key(now: datetime | None = None) -> str:
    return (now or datetime.now(UTC)).strftime("%Y-%m")


@dataclass
class Route:
    provider: str
    model: str
    temperature: float | None


def resolve(cfg: dict, feature: str, capability: str, provider: str = "", model: str = "") -> Route:
    route = cfg["features"].get(feature, {}) if feature else {}
    pid = provider or route.get("provider") or ""
    if not pid:
        # Fall back to the first enabled provider that has this capability.
        pid = next((p for p, spec in registry.CATALOG.items()
                    if cfg["providers"][p]["enabled"] and capability in spec["capabilities"]), "")
    if not pid:
        raise NotConfigured("No AI provider is enabled for this. Set one up in Settings → AI Model.",
                            code="ai_not_configured")
    p = cfg["providers"].get(pid)
    if not p or not p.get("enabled"):
        raise NotConfigured(f"{registry.CATALOG[pid]['label']} is not enabled.", code="ai_not_configured")
    if capability not in registry.CATALOG[pid]["capabilities"]:
        raise ValidationFailed(f"{registry.CATALOG[pid]['label']} can't do {capability} generation.",
                               code="ai_capability_unsupported")
    chosen = model or (route.get("model") if route.get("provider") == pid else "") or \
        (p["textModel"] if capability == "text" else p["imageModel"])
    if not chosen:
        raise NotConfigured("Choose a model first.", code="ai_not_configured")
    return Route(pid, chosen, route.get("temperature"))


def price(cfg: dict, provider: str, model: str, *, input_tokens: int = 0, output_tokens: int = 0,
          images: int = 0) -> tuple[float, bool]:
    p = cfg["pricing"].get(f"{provider}:{model}")
    if not p:
        return 0.0, False
    cost = input_tokens / 1e6 * p.get("inputPer1M", 0) + output_tokens / 1e6 * p.get("outputPer1M", 0) \
        + images * p.get("perImage", 0)
    return round(cost, 6), True


def month_to_date(db: Database) -> dict:
    doc = db.repo(USAGE).get(month_key()) or {}
    return {"month": month_key(), "cost": round(float(doc.get("cost", 0) or 0), 4), "calls": int(doc.get("calls", 0) or 0),
            "notified": doc.get("notified", [])}


def _check_hard_stop(db: Database, cfg: dict) -> None:
    b = cfg["budget"]
    if b.get("hardStop") and b.get("monthlyLimit", 0) > 0 and month_to_date(db)["cost"] >= b["monthlyLimit"]:
        raise BudgetExceeded("The monthly AI budget has been reached. Raise it in Settings → AI Model → Budget alert.")


def _after_spend(db: Database, cfg: dict) -> None:
    b = cfg["budget"]
    limit = float(b.get("monthlyLimit") or 0)
    if limit <= 0:
        return
    usage = month_to_date(db)
    pct = usage["cost"] / limit * 100
    notified = set(usage["notified"])
    for t in sorted(int(x) for x in b.get("thresholds", [])):
        if pct >= t and t not in notified:
            notifications.notify(db, title=f"AI spend reached {t}% of the monthly budget",
                                 body=f"${usage['cost']:.2f} of ${limit:.2f} used in {usage['month']}.",
                                 type="ai", route="/settings/ai", permission="ai.view")
            notified.add(t)
            db.repo(USAGE).upsert(usage["month"], {"notified": sorted(notified)})


def _log(db: Database, cfg: dict, *, feature: str, provider: str, model: str, uid: str, status: str,
         input_tokens: int = 0, output_tokens: int = 0, images: int = 0, latency_ms: int = 0, error_code: str = "",
         prompt: str = "") -> dict:
    cost, priced = price(cfg, provider, model, input_tokens=input_tokens, output_tokens=output_tokens, images=images)
    doc = {"feature": feature or "test", "provider": provider, "model": model, "uid": uid, "status": status,
           "inputTokens": input_tokens, "outputTokens": output_tokens, "images": images, "estimatedCost": cost,
           "priced": priced, "latencyMs": latency_ms, "errorCode": error_code, "month": month_key()}
    if cfg["safety"].get("logPrompts") and prompt:
        doc["prompt"] = redact(prompt)[:2000]
    try:
        db.repo(CALLS).create(doc)
        repo = db.repo(USAGE)
        repo.increment(month_key(), "calls", 1)
        if cost:
            repo.increment(month_key(), "cost", cost)
    except Exception:  # observability must not break the feature
        logger.exception("ai call log failed")
    return doc


def run_text(db: Database, *, uid: str, feature: str, system: str, prompt: str, provider: str = "",
             model: str = "", max_tokens: int | None = None, temperature: float | None = None) -> tuple[TextResult, dict]:
    cfg = ai_config.get(db)
    route = resolve(cfg, feature, "text", provider, model)
    _check_hard_stop(db, cfg)
    if cfg["safety"].get("redactPii"):
        prompt, system = redact(prompt), redact(system)
    limit = min(max_tokens or cfg["safety"]["maxTokens"], cfg["safety"]["maxTokens"])
    try:
        client = registry.build(route.provider, ai_config.api_key(db, cfg, route.provider),
                                cfg["providers"][route.provider]["options"])
        result = client.generate_text(route.model, system, [Message("user", prompt)], limit,
                                      temperature if temperature is not None else route.temperature)
    except AppError as exc:
        _log(db, cfg, feature=feature, provider=route.provider, model=route.model, uid=uid, status="error",
             error_code=exc.code, prompt=prompt)
        raise
    call = _log(db, cfg, feature=feature, provider=route.provider, model=route.model, uid=uid, status="ok",
                input_tokens=result.input_tokens, output_tokens=result.output_tokens, latency_ms=result.latency_ms,
                prompt=prompt)
    _after_spend(db, cfg)
    return result, {**call, "provider": route.provider, "model": result.model or route.model}


def run_image(db: Database, *, uid: str, feature: str, prompt: str, size: str, provider: str = "",
              model: str = "") -> tuple[ImageResult, dict]:
    cfg = ai_config.get(db)
    route = resolve(cfg, feature, "image", provider, model)
    _check_hard_stop(db, cfg)
    if cfg["safety"].get("redactPii"):
        prompt = redact(prompt)
    try:
        client = registry.build(route.provider, ai_config.api_key(db, cfg, route.provider),
                                cfg["providers"][route.provider]["options"])
        result = client.generate_image(route.model, prompt, size)
    except AppError as exc:
        _log(db, cfg, feature=feature, provider=route.provider, model=route.model, uid=uid, status="error",
             error_code=exc.code, prompt=prompt)
        raise
    call = _log(db, cfg, feature=feature, provider=route.provider, model=route.model, uid=uid, status="ok",
                images=1, latency_ms=result.latency_ms, prompt=prompt)
    _after_spend(db, cfg)
    return result, {**call, "provider": route.provider, "model": route.model}
