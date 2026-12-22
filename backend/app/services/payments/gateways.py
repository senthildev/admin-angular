"""Gateway configuration (`paymentGateways/{gateway}`). Public identifiers live in the
document; secrets are stored with app/services/secrets and only a masked hint is kept here."""

from __future__ import annotations

from app.core.exceptions import NotFound, ValidationFailed
from app.integrations.payments import ADAPTERS, GATEWAYS
from app.integrations.payments.base import GatewayConfig, TestResult
from app.repositories.base import Database, now
from app.services import secrets

COLLECTION = "paymentGateways"

FIELDS: dict[str, dict] = {
    "razorpay": {
        "label": "Razorpay",
        "public": {"keyId": "Key ID"},
        "secrets": {"keySecret": "Key secret", "webhookSecret": "Webhook secret"},
        "currencies": ["INR", "USD", "EUR", "GBP", "AED", "SGD"],
        "testable": True,
    },
    "paytm": {
        "label": "Paytm",
        "public": {"merchantId": "Merchant ID (MID)", "website": "Website name"},
        "secrets": {"merchantKey": "Merchant key"},
        "currencies": ["INR"],
        "testable": False,
    },
    "phonepe": {
        "label": "PhonePe",
        "public": {
            "clientId": "Client ID",
            "clientVersion": "Client version",
            "webhookUsername": "Webhook username",
        },
        "secrets": {"clientSecret": "Client secret", "webhookPassword": "Webhook password"},
        "currencies": ["INR"],
        "testable": True,
    },
    "stripe": {
        "label": "Stripe",
        "public": {"publishableKey": "Publishable key"},
        "secrets": {"secretKey": "Secret key", "webhookSecret": "Webhook signing secret"},
        "currencies": ["USD", "EUR", "GBP", "INR", "AUD", "CAD", "SGD", "AED"],
        "testable": True,
    },
}


def _check(gateway: str) -> dict:
    if gateway not in GATEWAYS:
        raise NotFound("Unknown payment gateway.")
    return FIELDS[gateway]


def _status(gateway: str, doc: dict) -> str:
    spec = FIELDS[gateway]
    complete = all((doc.get("public") or {}).get(k) for k in spec["public"]) and all(
        (doc.get("secretRefs") or {}).get(k, {}).get("ref") for k in spec["secrets"]
    )
    if not complete:
        return "unconfigured" if not doc.get("public") and not doc.get("secretRefs") else "incomplete"
    return "enabled" if doc.get("enabled") else "configured"


def view(gateway: str, doc: dict | None, webhook_url: str) -> dict:
    spec = _check(gateway)
    doc = doc or {}
    return {
        "gateway": gateway,
        "label": spec["label"],
        "enabled": bool(doc.get("enabled")),
        "mode": doc.get("mode", "test"),
        "public": {k: (doc.get("public") or {}).get(k, "") for k in spec["public"]},
        "secrets": {
            k: {
                "set": bool((doc.get("secretRefs") or {}).get(k, {}).get("ref")),
                "hint": (doc.get("secretRefs") or {}).get(k, {}).get("hint", ""),
            }
            for k in spec["secrets"]
        },
        "fields": {"public": spec["public"], "secrets": spec["secrets"]},
        "supportedCurrencies": spec["currencies"],
        "currencies": doc.get("currencies") or spec["currencies"][:1],
        "defaultCurrency": doc.get("defaultCurrency") or spec["currencies"][0],
        "status": _status(gateway, doc),
        "testable": spec["testable"],
        "lastTest": doc.get("lastTest"),
        "webhookUrl": webhook_url,
        "updatedAt": doc.get("updatedAt"),
    }


def list_all(db: Database, webhook_base: str) -> list[dict]:
    docs = {d["id"]: d for d in db.repo(COLLECTION).scan(limit=10)}
    return [view(g, docs.get(g), f"{webhook_base}/{g}") for g in GATEWAYS]


def update(db: Database, gateway: str, data: dict) -> dict:
    spec = _check(gateway)
    repo = db.repo(COLLECTION)
    doc = repo.get(gateway) or {}
    patch: dict = {}
    if "enabled" in data:
        patch["enabled"] = bool(data["enabled"])
    if "mode" in data:
        if data["mode"] not in ("test", "live"):
            raise ValidationFailed("Mode must be test or live.")
        patch["mode"] = data["mode"]
    if "public" in data:
        public = dict(doc.get("public") or {})
        for k, v in (data["public"] or {}).items():
            if k not in spec["public"]:
                raise ValidationFailed(f"Unknown field {k}.")
            public[k] = str(v).strip()[:200]
        patch["public"] = public
    if data.get("secrets"):
        refs = dict(doc.get("secretRefs") or {})
        for k, v in data["secrets"].items():
            if k not in spec["secrets"]:
                raise ValidationFailed(f"Unknown secret {k}.")
            if v:  # empty = keep the stored value
                refs[k] = secrets.put(db, f"payment-{gateway}-{k}", str(v).strip())
        patch["secretRefs"] = refs
    if "currencies" in data:
        cur = [c.upper() for c in data["currencies"] or []]
        bad = [c for c in cur if c not in spec["currencies"]]
        if bad or not cur:
            raise ValidationFailed(f"{spec['label']} supports {', '.join(spec['currencies'])}.")
        patch["currencies"] = cur
    if "defaultCurrency" in data:
        patch["defaultCurrency"] = str(data["defaultCurrency"]).upper()
    merged = {**doc, **patch}
    if (
        merged.get("defaultCurrency")
        and merged.get("currencies")
        and merged["defaultCurrency"] not in merged["currencies"]
    ):
        raise ValidationFailed("The default currency must be one of the enabled currencies.")
    if merged.get("enabled") and _status(gateway, {**merged, "enabled": True}) != "enabled":
        raise ValidationFailed(
            "Fill in every credential before enabling this gateway.", code="gateway_incomplete"
        )
    return repo.upsert(gateway, patch)


def config(db: Database, gateway: str) -> GatewayConfig:
    _check(gateway)
    doc = db.repo(COLLECTION).get(gateway) or {}
    resolved = {
        k: secrets.get(db, r["ref"]) for k, r in (doc.get("secretRefs") or {}).items() if r.get("ref")
    }
    return GatewayConfig(gateway, doc.get("mode", "test"), dict(doc.get("public") or {}), resolved)


def test(db: Database, gateway: str) -> TestResult:
    result = ADAPTERS[gateway].test(config(db, gateway))
    db.repo(COLLECTION).upsert(
        gateway,
        {
            "lastTest": {
                "ok": result.ok,
                "supported": result.supported,
                "message": result.message,
                "at": now(),
            }
        },
    )
    return result


def enabled(db: Database) -> list[dict]:
    return [
        d for d in db.repo(COLLECTION).scan(limit=10) if d.get("enabled") and _status(d["id"], d) == "enabled"
    ]
