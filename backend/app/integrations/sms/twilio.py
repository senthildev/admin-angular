"""Twilio Programmable Messaging (SMS) and the shared request-signature check."""

from __future__ import annotations

import base64
import hashlib
import hmac

from app.core.exceptions import ProviderError
from app.services.channels.http import provider_message, request

BASE = "https://api.twilio.com/2010-04-01"


def test_connection(cfg: dict, auth_token: str) -> str:
    sid = cfg["accountSid"]
    r = request("GET", f"{BASE}/Accounts/{sid}.json", provider="Twilio", auth=(sid, auth_token))
    if r.status_code >= 400:
        raise ProviderError(f"Twilio rejected the credentials: {provider_message(r)}", code="twilio_auth_failed")
    return f"Twilio account {r.json().get('friendly_name', sid)} is reachable"


def send(cfg: dict, auth_token: str, *, to: str, text: str, status_callback: str = "") -> str:
    sid = cfg["accountSid"]
    data = {"To": to, "Body": text}
    if cfg.get("messagingServiceSid"):
        data["MessagingServiceSid"] = cfg["messagingServiceSid"]
    else:
        data["From"] = cfg.get("fromNumber") or cfg.get("senderId", "")
    if status_callback:
        data["StatusCallback"] = status_callback
    r = request("POST", f"{BASE}/Accounts/{sid}/Messages.json", provider="Twilio", auth=(sid, auth_token), data=data)
    if r.status_code >= 400:
        raise ProviderError(f"Twilio: {provider_message(r)}", code="twilio_send_failed")
    return r.json()["sid"]


def signature(auth_token: str, url: str, params: dict[str, str]) -> str:
    """X-Twilio-Signature: base64(HMAC-SHA1(token, url + sorted key+value pairs))."""
    payload = url + "".join(f"{k}{params[k]}" for k in sorted(params))
    return base64.b64encode(hmac.new(auth_token.encode(), payload.encode(), hashlib.sha1).digest()).decode()


def valid_signature(auth_token: str, url: str, params: dict[str, str], header: str) -> bool:
    return bool(header) and hmac.compare_digest(signature(auth_token, url, params), header)
