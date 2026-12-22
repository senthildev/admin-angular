"""Send one message on a channel. Shared contract for other modules (verification emails,
OTPs, alerts): `send_email` / `send_sms` raise NotConfigured when the channel isn't set up.

Each function returns the provider's message id (used to match delivery callbacks).
"""

from __future__ import annotations

from app.core.exceptions import ValidationFailed
from app.integrations.email import smtp
from app.integrations.sms import msg91
from app.integrations.sms import twilio as twilio_sms
from app.integrations.voice import twilio as twilio_voice
from app.integrations.whatsapp import meta
from app.repositories.base import Database
from app.schemas.channels import PHONE_RE
from app.services.channels import config

#: Absolute base for delivery callbacks (set from the request on config save / campaign send).
CALLBACK_BASE_KEY = "callbackBase"


def _callback(doc: dict) -> str:
    base = doc.get(CALLBACK_BASE_KEY, "")
    if not base:
        return ""
    q = f"?token={doc['callbackToken']}" if doc.get("callbackToken") else ""
    return f"{base}/webhooks/channels/{doc['provider']}{q}"


def _phone(to: str) -> str:
    p = "".join(ch for ch in (to or "") if ch.isdigit() or ch == "+")
    if not PHONE_RE.match(p):
        raise ValidationFailed("Phone numbers must be in international format, e.g. +919876543210.", code="invalid_phone")
    return p


def send_email(db: Database, to: str, subject: str, html: str, text: str = "") -> str:
    doc, fields, sec = config.credentials(db, "email")
    if "@" not in (to or ""):
        raise ValidationFailed("A valid email address is required.", code="invalid_email")
    return smtp.send(fields, sec.get("password", ""), to=to, subject=subject, html=html, text=text)


def send_sms(db: Database, to: str, text: str, *, template_id: str = "", variables: dict | None = None) -> str:
    doc, fields, sec = config.credentials(db, "sms")
    phone = _phone(to)
    if doc["provider"] == "msg91":
        return msg91.send(fields, sec["authKey"], to=phone, text=text, template_id=template_id, variables=variables)
    return twilio_sms.send(fields, sec["authToken"], to=phone, text=text, status_callback=_callback(doc))


def send_whatsapp(db: Database, to: str, *, template: str, language: str, params: list[str]) -> str:
    doc, fields, sec = config.credentials(db, "whatsapp")
    return meta.send_template(fields, sec["accessToken"], to=_phone(to), template=template, language=language, params=params)


def send_voice(db: Database, to: str, text: str) -> str:
    doc, fields, sec = config.credentials(db, "voice")
    return twilio_voice.call(fields, sec["authToken"], to=_phone(to), text=text, status_callback=_callback(doc))


def test_connection(db: Database, channel: str) -> str:
    doc, fields, sec = config.credentials(db, channel, require_enabled=False)
    provider = doc["provider"]
    if channel == "email":
        return smtp.test_connection(fields, sec.get("password", ""))
    if channel == "sms":
        return msg91.test_connection(fields, sec["authKey"]) if provider == "msg91" else twilio_sms.test_connection(fields, sec["authToken"])
    if channel == "whatsapp":
        return meta.test_connection(fields, sec["accessToken"])
    return twilio_sms.test_connection(fields, sec["authToken"])  # same Twilio account check
