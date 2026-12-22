"""Meta WhatsApp Cloud API. Business-initiated messages must use approved templates.
https://developers.facebook.com/docs/whatsapp/cloud-api"""

from __future__ import annotations

import hashlib
import hmac

from app.core.exceptions import ProviderError
from app.services.channels.http import provider_message, request

GRAPH = "https://graph.facebook.com"


def _base(cfg: dict) -> str:
    return f"{GRAPH}/{cfg.get('apiVersion') or 'v21.0'}"


def test_connection(cfg: dict, access_token: str) -> str:
    r = request("GET", f"{_base(cfg)}/{cfg['phoneNumberId']}", provider="WhatsApp",
                headers={"Authorization": f"Bearer {access_token}"}, params={"fields": "display_phone_number,verified_name"})
    if r.status_code >= 400:
        raise ProviderError(f"WhatsApp Cloud API: {provider_message(r)}", code="whatsapp_auth_failed")
    d = r.json()
    return f"Connected to {d.get('verified_name', 'WhatsApp Business')} ({d.get('display_phone_number', cfg['phoneNumberId'])})"


def send_template(cfg: dict, access_token: str, *, to: str, template: str, language: str, params: list[str]) -> str:
    components = [{"type": "body", "parameters": [{"type": "text", "text": p} for p in params]}] if params else []
    body = {"messaging_product": "whatsapp", "to": "".join(c for c in to if c.isdigit()), "type": "template",
            "template": {"name": template, "language": {"code": language or cfg.get("defaultLanguage") or "en"},
                         "components": components}}
    r = request("POST", f"{_base(cfg)}/{cfg['phoneNumberId']}/messages", provider="WhatsApp",
                headers={"Authorization": f"Bearer {access_token}"}, json=body)
    if r.status_code >= 400:
        raise ProviderError(f"WhatsApp: {provider_message(r)}", code="whatsapp_send_failed")
    return r.json()["messages"][0]["id"]


def valid_signature(app_secret: str, body: bytes, header: str) -> bool:
    """X-Hub-Signature-256: sha256=<hex HMAC of the raw body with the app secret>."""
    if not header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header[7:])
