"""Channel configuration (email, SMS, WhatsApp, voice) and message templates."""

from fastapi import APIRouter, Depends, Query, Request

from app.core.config import get_settings
from app.core.deps import db_dep
from app.core.exceptions import AppError, NotFound, ValidationFailed
from app.core.security import Principal, require
from app.repositories.base import Database, now
from app.schemas.channels import (
    CHANNELS,
    PROVIDERS,
    VARIABLES,
    ChannelConfigIn,
    ChannelMessage,
    ChannelTestIn,
    TemplateIn,
)
from app.schemas.common import page_response
from app.services import audit
from app.services.channels import campaigns, config, sender
from app.services.channels import templates as tpl

router = APIRouter(prefix="/channels", tags=["channels"])


def callback_base(request: Request) -> str:
    """Public URL of this API as the provider sees it (Hosting forwards host/proto)."""
    proto = request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0].strip()
    host = request.headers.get("x-forwarded-host", request.headers.get("host", request.url.netloc)).split(",")[0].strip()
    return f"{proto}://{host}{get_settings().api_prefix}"


def _check_channel(channel: str) -> None:
    if channel not in CHANNELS:
        raise NotFound("Unknown channel.")


@router.get("")
def list_channels(request: Request, db: Database = Depends(db_dep), _: Principal = Depends(require("channel.view"))) -> dict:
    base = callback_base(request)
    return {
        "items": [config.public_view(config.get(db, c), base) for c in CHANNELS],
        "providers": {c: {p: {"fields": list(s["fields"]), "secrets": list(s["secrets"]), "required": list(s["required"]),
                              "requiredSecrets": list(s["requiredSecrets"])} for p, s in specs.items()}
                      for c, specs in PROVIDERS.items()},
        "variables": list(VARIABLES),
    }


@router.put("/{channel}")
def save_channel(channel: str, body: ChannelConfigIn, request: Request, db: Database = Depends(db_dep),
                 principal: Principal = Depends(require("channel.manage_settings"))) -> dict:
    _check_channel(channel)
    config.save(db, channel, body)
    db.repo(config.COLLECTION).update(channel, {sender.CALLBACK_BASE_KEY: callback_base(request)})
    audit.record(db, principal, "channel.config_saved", resource_type="channelConfigurations", resource_id=channel,
                 summary=f"Updated {channel} channel ({body.provider})",
                 metadata={"provider": body.provider, "enabled": body.enabled, "secretsChanged": sorted(body.secrets)})
    return config.public_view(config.get(db, channel), callback_base(request))


@router.post("/{channel}/test")
def test_channel(channel: str, body: ChannelTestIn, request: Request, db: Database = Depends(db_dep),
                 principal: Principal = Depends(require("channel.manage_settings"))) -> dict:
    _check_channel(channel)
    try:
        if body.action == "connection":
            detail = sender.test_connection(db, channel)
        else:
            to = body.to or (principal.email if channel == "email" else (db.repo("users").get(principal.uid) or {}).get("phone", ""))
            if not to:
                raise ValidationFailed("Enter where to send the test message.")
            detail = _send_test(db, channel, to)
        result = {"ok": True, "detail": detail, "at": now()}
    except AppError as exc:
        result = {"ok": False, "detail": exc.message, "code": exc.code, "at": now()}
    if config.get(db, channel).get("provider"):
        db.repo(config.COLLECTION).update(channel, {"lastTest": result})
    audit.record(db, principal, "channel.tested", resource_type="channelConfigurations", resource_id=channel,
                 summary=f"Tested {channel} ({body.action}): {'ok' if result['ok'] else 'failed'}")
    return result


def _send_test(db: Database, channel: str, to: str) -> str:
    brand = campaigns._brand(db)
    if channel == "email":
        pid = sender.send_email(db, to, f"Test email from {brand}",
                                tpl.to_html("Hi {{firstName}},\n\nThis is a test email from your admin console. "
                                            "Your email channel works.", {"firstName": "there"}, brand),
                                "This is a test email from your admin console. Your email channel works.")
    elif channel == "sms":
        doc = config.get(db, "sms")
        pid = sender.send_sms(db, to, f"Test message from {brand}: your SMS channel works.",
                              template_id=(doc.get("fields") or {}).get("defaultTemplateId", ""))
    elif channel == "whatsapp":
        t = tpl.list_templates(db, "whatsapp", 1, 1).items
        if not t or not t[0].get("whatsapp"):
            raise ValidationFailed("Add an approved WhatsApp template first; WhatsApp only allows templates for business-initiated messages.")
        wa = t[0]["whatsapp"]
        pid = sender.send_whatsapp(db, to, template=wa["name"], language=wa.get("language", "en"),
                                   params=["Test" for _ in wa.get("params", [])])
    else:
        pid = sender.send_voice(db, to, f"Hello. This is a test call from {brand}. Your voice channel works. Goodbye.")
    return f"Sent to {to} (provider id {pid})" if pid else f"Sent to {to}"


# -- templates --------------------------------------------------------------------------------------
@router.get("/templates/list")
def list_templates(channel: str = Query("", pattern="^(|email|sms|whatsapp|voice)$"), page: int = Query(1, ge=1),
                   page_size: int = Query(50, ge=1, le=100), db: Database = Depends(db_dep),
                   _: Principal = Depends(require("channel.view"))) -> dict:
    return page_response(tpl.list_templates(db, channel, page, page_size))


@router.post("/templates", status_code=201)
def create_template(body: TemplateIn, db: Database = Depends(db_dep), principal: Principal = Depends(require("channel.create"))) -> dict:
    t = tpl.save(db, body, uid=principal.uid)
    audit.record(db, principal, "channel.template_created", resource_type="messageTemplates", resource_id=t["id"], summary=body.name)
    return t


@router.put("/templates/{template_id}")
def update_template(template_id: str, body: TemplateIn, db: Database = Depends(db_dep),
                    principal: Principal = Depends(require("channel.edit"))) -> dict:
    t = tpl.save(db, body, template_id)
    audit.record(db, principal, "channel.template_updated", resource_type="messageTemplates", resource_id=template_id, summary=body.name)
    return t


@router.delete("/templates/{template_id}")
def delete_template(template_id: str, db: Database = Depends(db_dep), principal: Principal = Depends(require("channel.delete"))) -> dict:
    if not db.repo(tpl.COLLECTION).get(template_id):
        raise NotFound("Template not found.")
    db.repo(tpl.COLLECTION).delete(template_id)
    audit.record(db, principal, "channel.template_deleted", resource_type="messageTemplates", resource_id=template_id)
    return {"ok": True}


@router.post("/templates/preview")
def preview_template(body: ChannelMessage, channel: str = Query(pattern="^(email|sms|whatsapp|voice)$"),
                     db: Database = Depends(db_dep), principal: Principal = Depends(require("channel.view"))) -> dict:
    me = db.repo("users").get(principal.uid) or {"displayName": principal.name, "email": principal.email}
    msg = tpl.resolve(db, channel, body)
    return campaigns.render_for(db, channel, msg, me, campaigns._brand(db))
