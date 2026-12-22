"""MSG91 SMS (India, DLT). Uses the Flow API: each message is an approved DLT template whose
variables are passed as fields. https://docs.msg91.com"""

from __future__ import annotations

from app.core.exceptions import ProviderError
from app.services.channels.http import provider_message, request

BASE = "https://control.msg91.com/api/v5"


def _digits(phone: str) -> str:
    return "".join(ch for ch in phone if ch.isdigit())


def test_connection(cfg: dict, auth_key: str) -> str:
    r = request("GET", f"{BASE}/report/balance", provider="MSG91", headers={"authkey": auth_key}, params={"type": "4"})
    if r.status_code >= 400 or (r.headers.get("content-type", "").startswith("application/json") and r.json().get("type") == "error"):
        raise ProviderError(f"MSG91 rejected the auth key: {provider_message(r)}", code="msg91_auth_failed")
    return "MSG91 auth key accepted"


def send(cfg: dict, auth_key: str, *, to: str, text: str, template_id: str = "", variables: dict | None = None) -> str:
    flow_id = template_id or cfg.get("defaultTemplateId", "")
    if not flow_id:
        raise ProviderError("MSG91 needs an approved DLT template (Flow ID) for this message.", code="msg91_template_missing")
    recipient = {"mobiles": _digits(to), **{k: str(v) for k, v in (variables or {"message": text}).items()}}
    body = {"template_id": flow_id, "short_url": "0", "recipients": [recipient]}
    if cfg.get("senderId"):
        body["sender"] = cfg["senderId"]
    r = request("POST", f"{BASE}/flow", provider="MSG91", headers={"authkey": auth_key, "accept": "application/json"}, json=body)
    data = r.json() if r.content else {}
    if r.status_code >= 400 or data.get("type") == "error":
        raise ProviderError(f"MSG91: {provider_message(r)}", code="msg91_send_failed")
    return str(data.get("message") or data.get("request_id") or "")
