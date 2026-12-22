"""AI configuration (`aiConfigs/default`, server-only). API keys live in the secret store;
the config holds only `keyRef` and a masked `keyHint`."""

from __future__ import annotations

import copy

from app.integrations.ai.registry import CATALOG, PROVIDER_IDS
from app.repositories.base import Database
from app.services import secrets

DOC = ("aiConfigs", "default")

FEATURES: dict[str, dict] = {
    "feed_content": {"label": "Feed content writing", "capability": "text", "temperature": 0.7},
    "banner_image": {"label": "Feed banner images", "capability": "image"},
    "avatar_image": {"label": "Avatar images", "capability": "image"},
    "website_summary": {"label": "Website analytics summary", "capability": "text", "temperature": 0.3},
    "payment_summary": {"label": "Payment summary", "capability": "text", "temperature": 0.3},
    "feeds_summary": {"label": "Feeds performance summary", "capability": "text", "temperature": 0.3},
    "user_behaviour_summary": {"label": "User behaviour summary", "capability": "text", "temperature": 0.3},
    "threat_detection": {"label": "Threat detection triage", "capability": "text", "temperature": 0.1},
}

#: USD list prices per 1M tokens (Anthropic, cached 2026-10-06). Other providers' prices change
#: often and per contract, so they start unpriced: admins enter them in Model Config.
DEFAULT_PRICING: dict[str, dict] = {
    "anthropic:claude-opus-5-5": {"inputPer1M": 4.0, "outputPer1M": 20.0, "perImage": 0},
    "anthropic:claude-sonnet-5-5": {"inputPer1M": 2.0, "outputPer1M": 10.0, "perImage": 0},
    "anthropic:claude-haiku-5-5": {"inputPer1M": 0.10, "outputPer1M": 0.50, "perImage": 0},
    "anthropic:claude-fable-5-1": {"inputPer1M": 10.0, "outputPer1M": 50.0, "perImage": 0},
}


def defaults() -> dict:
    return {
        "providers": {
            pid: {"enabled": False, "keyRef": "", "keyHint": "", "textModel": spec["defaultTextModel"],
                  "imageModel": spec["defaultImageModel"],
                  "options": {"vertexProject": "", "vertexLocation": "", "baseUrl": "", "siteUrl": "", "appName": ""}}
            for pid, spec in CATALOG.items()
        },
        "features": {fid: {"provider": "", "model": "", "temperature": spec.get("temperature")}
                     for fid, spec in FEATURES.items()},
        "pricing": copy.deepcopy(DEFAULT_PRICING),
        "safety": {"maxTokens": 2000, "redactPii": True, "logPrompts": False, "dataSharingAcknowledged": False},
        "budget": {"monthlyLimit": 0, "currency": "USD", "thresholds": [50, 80, 100], "hardStop": False},
    }


def get(db: Database) -> dict:
    stored = db.repo(DOC[0]).get(DOC[1]) or {}
    cfg = defaults()
    for pid in PROVIDER_IDS:
        p = (stored.get("providers") or {}).get(pid) or {}
        cfg["providers"][pid].update({k: v for k, v in p.items() if k != "options"})
        cfg["providers"][pid]["options"].update(p.get("options") or {})
    for fid in FEATURES:
        cfg["features"][fid].update((stored.get("features") or {}).get(fid) or {})
    cfg["pricing"].update(stored.get("pricing") or {})
    cfg["safety"].update(stored.get("safety") or {})
    cfg["budget"].update(stored.get("budget") or {})
    cfg["updatedAt"] = stored.get("updatedAt")
    return cfg


def public(cfg: dict) -> dict:
    """Config for the browser: key references removed, hints kept."""
    out = copy.deepcopy(cfg)
    for p in out["providers"].values():
        p["configured"] = bool(p.pop("keyRef", "")) or bool(p["options"].get("vertexProject"))
    return out


def save(db: Database, data: dict) -> dict:
    current = get(db)
    patch: dict = {}
    if "providers" in data:
        providers = current["providers"]
        for pid, p in data["providers"].items():
            providers[pid].update({k: v for k, v in p.items() if k in ("enabled", "textModel", "imageModel")})
            providers[pid]["options"].update(p.get("options") or {})
        patch["providers"] = providers
    if "features" in data:
        features = current["features"]
        for fid, route in data["features"].items():
            features[fid].update(route)
        patch["features"] = features
    if "pricing" in data:
        patch["pricing"] = data["pricing"]
    if "safety" in data:
        patch["safety"] = {**current["safety"], **data["safety"]}
    if "budget" in data:
        patch["budget"] = {**current["budget"], **data["budget"]}
    db.repo(DOC[0]).upsert(DOC[1], patch)
    return get(db)


def set_key(db: Database, provider_id: str, api_key: str) -> dict:
    cfg = get(db)
    ref = cfg["providers"][provider_id].get("keyRef") or f"ai-{provider_id}"
    stored = secrets.put(db, ref, api_key.strip())
    providers = cfg["providers"]
    providers[provider_id].update(keyRef=stored["ref"], keyHint=stored["hint"])
    db.repo(DOC[0]).upsert(DOC[1], {"providers": providers})
    return get(db)


def clear_key(db: Database, provider_id: str) -> dict:
    cfg = get(db)
    providers = cfg["providers"]
    secrets.delete(db, providers[provider_id].get("keyRef", ""))
    providers[provider_id].update(keyRef="", keyHint="", enabled=False)
    db.repo(DOC[0]).upsert(DOC[1], {"providers": providers})
    return get(db)


def api_key(db: Database, cfg: dict, provider_id: str) -> str:
    ref = cfg["providers"][provider_id].get("keyRef", "")
    return secrets.get(db, ref) if ref else ""
