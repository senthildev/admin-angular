"""AI model layer: configuration, observability, budget, model testing, content generation,
insights and threat detection."""

from __future__ import annotations

import base64

from fastapi import APIRouter, Depends, Query

from app.core.deps import db_dep
from app.core.exceptions import AppError, Forbidden, NotFound
from app.core.security import Principal, require, require_any
from app.integrations.ai import registry
from app.repositories.base import Database
from app.schemas.ai import (
    BudgetIn,
    ConfigIn,
    FindingStatusIn,
    GenerateImageIn,
    GenerateTextIn,
    KeyIn,
    ProviderId,
    TestIn,
)
from app.services import audit
from app.services.ai import config as ai_config
from app.services.ai import content, gateway, insights, observability, threats

router = APIRouter(prefix="/ai", tags=["ai"])

RANGES = {"7d": 7, "30d": 30, "90d": 90}


@router.get("/config")
def get_config(_: Principal = Depends(require("ai.view")), db: Database = Depends(db_dep)) -> dict:
    cfg = ai_config.get(db)
    return {**ai_config.public(cfg), "catalog": registry.CATALOG, "featureCatalog": ai_config.FEATURES}


@router.put("/config")
def put_config(body: ConfigIn, principal: Principal = Depends(require("ai.manage_settings")),
               db: Database = Depends(db_dep)) -> dict:
    data = body.model_dump(exclude_unset=True)
    for fid, route in (data.get("features") or {}).items():
        pid = route.get("provider")
        cap = ai_config.FEATURES[fid]["capability"]
        if pid and cap not in registry.CATALOG[pid]["capabilities"]:
            raise AppError(f"{registry.CATALOG[pid]['label']} can't be used for {ai_config.FEATURES[fid]['label']}.",
                           code="ai_capability_unsupported", status_code=422)
    cfg = ai_config.save(db, data)
    audit.record(db, principal, "ai.config_updated", resource_type="ai", resource_id="default",
                 summary="Updated AI model configuration", metadata={"sections": sorted(data)})
    return {**ai_config.public(cfg), "catalog": registry.CATALOG, "featureCatalog": ai_config.FEATURES}


@router.put("/providers/{provider_id}/key")
def put_key(provider_id: ProviderId, body: KeyIn, principal: Principal = Depends(require("ai.manage_settings")),
            db: Database = Depends(db_dep)) -> dict:
    cfg = ai_config.set_key(db, provider_id, body.apiKey)
    audit.record(db, principal, "ai.key_set", resource_type="ai", resource_id=provider_id,
                 summary=f"Set the {registry.CATALOG[provider_id]['label']} API key")
    return ai_config.public(cfg)["providers"][provider_id]


@router.delete("/providers/{provider_id}/key")
def delete_key(provider_id: ProviderId, principal: Principal = Depends(require("ai.manage_settings")),
               db: Database = Depends(db_dep)) -> dict:
    cfg = ai_config.clear_key(db, provider_id)
    audit.record(db, principal, "ai.key_removed", resource_type="ai", resource_id=provider_id,
                 summary=f"Removed the {registry.CATALOG[provider_id]['label']} API key", severity="warning")
    return ai_config.public(cfg)["providers"][provider_id]


@router.get("/providers")
def providers(_: Principal = Depends(require("ai.view")), db: Database = Depends(db_dep)) -> dict:
    cfg = ai_config.public(ai_config.get(db))
    out = []
    for pid, spec in registry.CATALOG.items():
        p = cfg["providers"][pid]
        out.append({"id": pid, "label": spec["label"], "capabilities": spec["capabilities"], "enabled": p["enabled"],
                    "configured": p["configured"], "keyHint": p["keyHint"], "textModel": p["textModel"],
                    "imageModel": p["imageModel"],
                    "status": "ready" if p["enabled"] and p["configured"] else "configured" if p["configured"] else "unconfigured"})
    return {"providers": out}


@router.get("/providers/{provider_id}/models")
def provider_models(provider_id: ProviderId, _: Principal = Depends(require("ai.view")),
                    db: Database = Depends(db_dep)) -> dict:
    cfg = ai_config.get(db)
    client = registry.build(provider_id, ai_config.api_key(db, cfg, provider_id), cfg["providers"][provider_id]["options"])
    return {"models": client.list_models()[:500]}


@router.post("/test")
def test_model(body: TestIn, principal: Principal = Depends(require("ai.create")), db: Database = Depends(db_dep)) -> dict:
    if body.kind == "image":
        result, call = gateway.run_image(db, uid=principal.uid, feature="", prompt=body.prompt, size="1024x1024",
                                         provider=body.provider, model=body.model)
        return {"kind": "image", "image": f"data:{result.mime};base64,{base64.b64encode(result.data).decode()}",
                "latencyMs": result.latency_ms, "estimatedCost": call["estimatedCost"], "priced": call["priced"],
                "provider": body.provider, "model": body.model}
    result, call = gateway.run_text(db, uid=principal.uid, feature="", system=body.system, prompt=body.prompt,
                                    provider=body.provider, model=body.model, max_tokens=body.maxTokens,
                                    temperature=body.temperature)
    return {"kind": "text", "text": result.text, "inputTokens": result.input_tokens, "outputTokens": result.output_tokens,
            "latencyMs": result.latency_ms, "finishReason": result.finish_reason, "estimatedCost": call["estimatedCost"],
            "priced": call["priced"], "provider": body.provider, "model": result.model or body.model}


@router.get("/observability")
def get_observability(range: str = Query("30d", pattern="^(7d|30d|90d)$"), _: Principal = Depends(require("ai.view")),
                      db: Database = Depends(db_dep)) -> dict:
    return observability.summary(db, RANGES[range])


@router.get("/budget")
def get_budget(_: Principal = Depends(require("ai.view")), db: Database = Depends(db_dep)) -> dict:
    cfg = ai_config.get(db)
    usage = gateway.month_to_date(db)
    limit = float(cfg["budget"].get("monthlyLimit") or 0)
    return {**cfg["budget"], "monthToDate": usage,
            "percentUsed": round(usage["cost"] / limit * 100, 1) if limit else None,
            "blocked": bool(cfg["budget"].get("hardStop") and limit and usage["cost"] >= limit)}


@router.put("/budget")
def put_budget(body: BudgetIn, principal: Principal = Depends(require("ai.manage_settings")),
               db: Database = Depends(db_dep)) -> dict:
    data = body.model_dump()
    data["thresholds"] = sorted({t for t in data["thresholds"] if 1 <= t <= 200})
    ai_config.save(db, {"budget": data})
    audit.record(db, principal, "ai.budget_updated", resource_type="ai", resource_id="budget",
                 summary=f"Set the monthly AI budget to ${data['monthlyLimit']:.2f}", metadata=data)
    return get_budget(principal, db)


@router.post("/generate/text")
def generate_text(body: GenerateTextIn, principal: Principal = Depends(require_any("feeds.create", "ai.create")),
                  db: Database = Depends(db_dep)) -> dict:
    return content.write_feed(db, uid=principal.uid, title=body.title, type=body.type, tone=body.tone,
                              prompt=body.prompt, length=body.length)


@router.post("/generate/image")
def generate_image(body: GenerateImageIn, principal: Principal = Depends(require_any("feeds.create", "ai.create")),
                   db: Database = Depends(db_dep)) -> dict:
    out = content.image(db, uid=principal.uid, kind=body.kind, prompt=body.prompt)
    audit.record(db, principal, "ai.image_generated", resource_type="assets", resource_id=out["assetId"],
                 summary=f"Generated a {body.kind} image")
    return out


@router.get("/insights")
def get_insights(_: Principal = Depends(require("ai.view")), db: Database = Depends(db_dep)) -> dict:
    return insights.latest(db)


@router.post("/insights/{kind}")
def create_insight(kind: str, principal: Principal = Depends(require("ai.create")), db: Database = Depends(db_dep)) -> dict:
    if kind not in insights.KINDS:
        raise NotFound("Unknown insight type.")
    needed = insights.KIND_PERMISSION[kind]
    if not principal.can(needed):
        raise Forbidden("You don't have permission to read this data.", details={"missing": [needed]})
    return insights.generate(db, uid=principal.uid, kind=kind)


@router.post("/threats/scan")
def threat_scan(hours: int = Query(24, ge=1, le=168), ai: bool = True,
                principal: Principal = Depends(require_any("ai.create", "security.edit")),
                db: Database = Depends(db_dep)) -> dict:
    out = threats.scan(db, uid=principal.uid, hours=hours, use_ai=ai)
    audit.record(db, principal, "ai.threat_scan", resource_type="security", resource_id=out["id"],
                 summary=f"Threat scan: {out['findingCount']} findings")
    return out


@router.get("/threats")
def threat_findings(status: str = Query("", pattern="^(|open|resolved|dismissed)$"),
                    _: Principal = Depends(require_any("ai.view", "security.view")), db: Database = Depends(db_dep)) -> dict:
    return {"findings": threats.list_findings(db, status), "lastScan": threats.latest_scan(db)}


@router.patch("/threats/{finding_id}")
def update_finding(finding_id: str, body: FindingStatusIn,
                   principal: Principal = Depends(require_any("ai.create", "security.edit")),
                   db: Database = Depends(db_dep)) -> dict:
    repo = db.repo(threats.FINDINGS)
    if not repo.get(finding_id):
        raise NotFound("Finding not found.")
    out = repo.update(finding_id, {"status": body.status, "resolvedBy": principal.uid})
    audit.record(db, principal, "security.finding_updated", resource_type="security", resource_id=finding_id,
                 summary=f"Marked a security finding {body.status}")
    return out
