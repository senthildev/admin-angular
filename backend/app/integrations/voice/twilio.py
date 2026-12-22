"""Twilio Programmable Voice: automated calls that read a message with text-to-speech."""

from __future__ import annotations

from xml.sax.saxutils import escape, quoteattr

from app.core.exceptions import ProviderError
from app.services.channels.http import provider_message, request

BASE = "https://api.twilio.com/2010-04-01"


def twiml(text: str, *, voice: str, language: str) -> str:
    return (f"<Response><Say voice={quoteattr(voice or 'alice')} language={quoteattr(language or 'en-IN')}>"
            f"{escape(text)}</Say></Response>")


def call(cfg: dict, auth_token: str, *, to: str, text: str, status_callback: str = "") -> str:
    sid = cfg["accountSid"]
    data = {"To": to, "From": cfg["callerId"], "Twiml": twiml(text, voice=cfg.get("voice", ""), language=cfg.get("language", ""))}
    if status_callback:
        data["StatusCallback"] = status_callback
        data["StatusCallbackEvent"] = "completed"
    r = request("POST", f"{BASE}/Accounts/{sid}/Calls.json", provider="Twilio Voice", auth=(sid, auth_token), data=data)
    if r.status_code >= 400:
        raise ProviderError(f"Twilio Voice: {provider_message(r)}", code="twilio_call_failed")
    return r.json()["sid"]
