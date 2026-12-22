"""Channel configuration (`channelConfigurations/{email|sms|whatsapp|voice}`).

Documents hold non-secret fields plus `secretRefs` ({name: ref}) and `secretHints` ({name: "••••1234"}).
Secret values live in the secret store and are never returned by the API.
"""

from __future__ import annotations

import re
import secrets as pysecrets

from app.core.exceptions import NotConfigured, ValidationFailed
from app.repositories.base import Database
from app.schemas.channels import CHANNELS, PHONE_RE, PROVIDERS, ChannelConfigIn
from app.services import secrets

COLLECTION = "channelConfigurations"
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _validate_fields(channel: str, provider: str, fields: dict) -> dict:
    spec = PROVIDERS[channel][provider]
    unknown = sorted(set(fields) - set(spec["fields"]))
    if unknown:
        raise ValidationFailed("Unknown configuration fields.", details={"unknown": unknown})
    out = {k: (v.strip() if isinstance(v, str) else v) for k, v in fields.items()}
    for k, v in out.items():
        if isinstance(v, str) and len(v) > 300:
            raise ValidationFailed(f"{k} is too long.")
    if channel == "email":
        try:
            port = int(out.get("port") or 0)
        except (TypeError, ValueError) as exc:
            raise ValidationFailed("Port must be a number.") from exc
        if out.get("port") is not None and not 1 <= port <= 65535:
            raise ValidationFailed("Port must be between 1 and 65535.")
        if "port" in out:
            out["port"] = port
        if out.get("encryption", "starttls") not in ("none", "starttls", "ssl"):
            raise ValidationFailed("Encryption must be none, starttls or ssl.")
        for key in ("senderEmail", "replyTo"):
            if out.get(key) and not EMAIL_RE.match(str(out[key])):
                raise ValidationFailed(f"{key} must be an email address.")
        if out.get("host") and not re.fullmatch(r"[A-Za-z0-9.-]+", str(out["host"])):
            raise ValidationFailed("Host must be a hostname such as smtp.example.com.")
    for key in ("fromNumber", "callerId"):
        if out.get(key) and not PHONE_RE.match(str(out[key])):
            raise ValidationFailed(f"{key} must be in international format, e.g. +919876543210.")
    for key in ("accountSid",):
        if out.get(key) and not re.fullmatch(r"AC[0-9a-fA-F]{32}", str(out[key])):
            raise ValidationFailed("Twilio Account SIDs look like AC followed by 32 hex characters.")
    return out


def get(db: Database, channel: str) -> dict:
    if channel not in CHANNELS:
        raise ValidationFailed("Unknown channel.")
    return db.repo(COLLECTION).get(channel) or {"id": channel, "provider": "", "enabled": False, "fields": {},
                                                 "secretRefs": {}, "secretHints": {}}


def is_configured(doc: dict) -> bool:
    provider = doc.get("provider")
    channel = doc.get("id")
    if not provider or channel not in PROVIDERS or provider not in PROVIDERS[channel]:
        return False
    spec = PROVIDERS[channel][provider]
    fields = doc.get("fields") or {}
    refs = doc.get("secretRefs") or {}
    return all(fields.get(k) not in (None, "") for k in spec["required"]) and all(refs.get(k) for k in spec["requiredSecrets"])


def public_view(doc: dict, callback_base: str = "") -> dict:
    channel = doc["id"]
    view = {
        "channel": channel, "provider": doc.get("provider", ""), "enabled": bool(doc.get("enabled")),
        "configured": is_configured(doc), "fields": doc.get("fields") or {}, "secrets": doc.get("secretHints") or {},
        "costPerMessage": doc.get("costPerMessage", 0), "ratePerSecond": doc.get("ratePerSecond", 5),
        "lastTest": doc.get("lastTest"), "updatedAt": doc.get("updatedAt"),
    }
    if callback_base and doc.get("provider"):
        q = f"?token={doc['callbackToken']}" if doc.get("callbackToken") else ""
        view["callbackUrl"] = f"{callback_base}/webhooks/channels/{doc['provider']}{q}"
        if channel == "whatsapp":
            view["verifyToken"] = doc.get("callbackToken", "")
    return view


def save(db: Database, channel: str, body: ChannelConfigIn) -> dict:
    if channel not in PROVIDERS or body.provider not in PROVIDERS[channel]:
        raise ValidationFailed(f"Unknown provider for {channel}.")
    spec = PROVIDERS[channel][body.provider]
    current = get(db, channel)
    same_provider = current.get("provider") == body.provider
    refs = dict(current.get("secretRefs") or {}) if same_provider else {}
    hints = dict(current.get("secretHints") or {}) if same_provider else {}
    if not same_provider:
        for ref in (current.get("secretRefs") or {}).values():
            secrets.delete(db, ref)
    for name, value in body.secrets.items():
        if name not in spec["secrets"]:
            raise ValidationFailed(f"Unknown secret {name}.")
        if not value:
            continue
        if len(value) > 4000:
            raise ValidationFailed(f"{name} is too long.")
        stored = secrets.put(db, refs.get(name) or secrets.new_ref(f"channel-{channel}-{name}"), value)
        refs[name], hints[name] = stored["ref"], stored["hint"]
    doc = {
        "provider": body.provider, "enabled": body.enabled,
        "fields": _validate_fields(channel, body.provider, body.fields), "secretRefs": refs, "secretHints": hints,
        "costPerMessage": body.costPerMessage, "ratePerSecond": body.ratePerSecond,
        # Random token embedded in callback URLs (MSG91) / used as the Meta webhook verify token.
        "callbackToken": current.get("callbackToken") or pysecrets.token_urlsafe(18),
    }
    return db.repo(COLLECTION).upsert(channel, doc)


def credentials(db: Database, channel: str, *, require_enabled: bool = True) -> tuple[dict, dict, dict[str, str]]:
    """(config doc, fields, decrypted secrets) or NotConfigured."""
    doc = get(db, channel)
    if not is_configured(doc):
        raise NotConfigured(f"The {channel} channel is not configured yet.", code="channel_not_configured")
    if require_enabled and not doc.get("enabled"):
        raise NotConfigured(f"The {channel} channel is disabled.", code="channel_disabled")
    values = {name: secrets.get(db, ref) for name, ref in (doc.get("secretRefs") or {}).items() if ref}
    return doc, doc.get("fields") or {}, values
