"""Delivery callbacks from channel providers. Each request is authenticated the provider's way
before it can change anything; handling is idempotent (status only moves forward)."""

import hmac
import logging

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import PlainTextResponse

from app.core.deps import db_dep
from app.core.exceptions import Forbidden, NotFound
from app.integrations.sms import twilio
from app.integrations.whatsapp import meta
from app.repositories.base import Database
from app.services import secrets
from app.services.channels import campaigns, config

logger = logging.getLogger("admin.webhooks.channels")
router = APIRouter(prefix="/webhooks/channels", tags=["webhooks"])


def _public_url(request: Request) -> str:
    proto = request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0].strip()
    host = request.headers.get("x-forwarded-host", request.headers.get("host", request.url.netloc)).split(",")[0].strip()
    url = f"{proto}://{host}{request.url.path}"
    return f"{url}?{request.url.query}" if request.url.query else url


@router.post("/twilio")
async def twilio_callback(request: Request, db: Database = Depends(db_dep)) -> dict:
    form = {k: str(v) for k, v in (await request.form()).items()}
    signature = request.headers.get("x-twilio-signature", "")
    url = _public_url(request)
    for channel in ("sms", "voice"):
        doc = config.get(db, channel)
        if doc.get("provider") != "twilio" or not (doc.get("secretRefs") or {}).get("authToken"):
            continue
        if twilio.valid_signature(secrets.get(db, doc["secretRefs"]["authToken"]), url, form, signature):
            sid = form.get("MessageSid") or form.get("CallSid", "")
            status = form.get("MessageStatus") or form.get("CallStatus", "")
            updated = campaigns.apply_status(db, sid, status, form.get("ErrorMessage", "") or form.get("ErrorCode", ""))
            return {"ok": True, "updated": updated}
    raise Forbidden("Invalid Twilio signature.", code="invalid_signature")


def _token_ok(db: Database, channel: str, token: str) -> bool:
    expected = config.get(db, channel).get("callbackToken", "")
    return bool(expected) and hmac.compare_digest(expected, token or "")


@router.post("/msg91")
async def msg91_callback(request: Request, token: str = Query("", max_length=100), db: Database = Depends(db_dep)) -> dict:
    if not _token_ok(db, "sms", token):
        raise Forbidden("Invalid callback token.", code="invalid_signature")
    try:
        payload = await request.json()
    except ValueError:
        payload = dict(await request.form())
    reports = payload if isinstance(payload, list) else payload.get("data") or [payload]
    updated = 0
    for r in reports if isinstance(reports, list) else []:
        if not isinstance(r, dict):
            continue
        rid = str(r.get("requestId") or r.get("request_id") or r.get("id") or "")
        for item in r.get("report") or [r]:
            updated += campaigns.apply_status(db, rid, str(item.get("status") or item.get("desc") or ""),
                                              str(item.get("desc") or ""))
    return {"ok": True, "updated": updated}


@router.get("/meta")
def meta_verify(mode: str = Query("", alias="hub.mode"), verify_token: str = Query("", alias="hub.verify_token"),
                challenge: str = Query("", alias="hub.challenge", max_length=200), db: Database = Depends(db_dep)):
    if mode == "subscribe" and _token_ok(db, "whatsapp", verify_token):
        return PlainTextResponse(challenge)
    raise Forbidden("Verification failed.", code="invalid_signature")


@router.post("/meta")
async def meta_callback(request: Request, db: Database = Depends(db_dep)) -> dict:
    doc = config.get(db, "whatsapp")
    ref = (doc.get("secretRefs") or {}).get("appSecret")
    if not ref:
        raise NotFound("WhatsApp callbacks need the app secret configured.")
    body = await request.body()
    if not meta.valid_signature(secrets.get(db, ref), body, request.headers.get("x-hub-signature-256", "")):
        raise Forbidden("Invalid signature.", code="invalid_signature")
    data = await request.json()
    updated = 0
    for entry in data.get("entry", []):
        for change in entry.get("changes", []):
            for s in (change.get("value") or {}).get("statuses", []):
                err = (s.get("errors") or [{}])[0].get("title", "")
                updated += campaigns.apply_status(db, s.get("id", ""), s.get("status", ""), err)
    return {"ok": True, "updated": updated}
