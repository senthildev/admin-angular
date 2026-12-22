"""Message templates (`messageTemplates`) and personalisation.

Only allow-listed variables are substituted ({{name}} {{firstName}} {{email}} {{phone}}). Values
are escaped for email HTML, so user data can't inject markup.
"""

from __future__ import annotations

import html

from app.core.exceptions import NotFound, ValidationFailed
from app.repositories.base import Database, Filter, ListQuery
from app.schemas.channels import VAR_RE, VARIABLES, ChannelMessage, TemplateIn

COLLECTION = "messageTemplates"


def variables_for(user: dict) -> dict[str, str]:
    name = (user.get("displayName") or user.get("username") or "").strip()
    return {"name": name or "there", "firstName": (name.split(" ")[0] if name else "there"),
            "email": user.get("email", ""), "phone": user.get("phone", "")}


def render(text: str, values: dict[str, str], *, escape: bool = False) -> str:
    def sub(m):
        key = m.group(1)
        if key not in VARIABLES:
            return m.group(0)
        v = values.get(key, "")
        return html.escape(v) if escape else v

    return VAR_RE.sub(sub, text or "")


def to_html(body: str, values: dict[str, str], brand: str = "") -> str:
    """Plain-text body → simple, safe HTML email."""
    paragraphs = [p for p in render(html.escape(body), values, escape=True).split("\n\n")]
    inner = "".join(f"<p style=\"margin:0 0 14px\">{p.replace(chr(10), '<br>')}</p>" for p in paragraphs)
    footer = f"<p style=\"margin:24px 0 0;color:#505A68;font-size:12px\">{html.escape(brand)}</p>" if brand else ""
    return (f"<div style=\"font-family:Google Sans,Roboto,Arial,sans-serif;font-size:15px;line-height:1.55;color:#202124;"
            f"max-width:600px\">{inner}{footer}</div>")


def list_templates(db: Database, channel: str = "", page: int = 1, size: int = 50):
    filters = [Filter("channel", "==", channel)] if channel else []
    return db.repo(COLLECTION).list(ListQuery(filters=filters, order_by="name", page=page, page_size=size))


def save(db: Database, data: TemplateIn, template_id: str | None = None, uid: str = "") -> dict:
    payload = data.model_dump(mode="json")
    if template_id:
        if not db.repo(COLLECTION).get(template_id):
            raise NotFound("Template not found.")
        return db.repo(COLLECTION).update(template_id, payload)
    return db.repo(COLLECTION).create({**payload, "createdBy": uid})


def resolve(db: Database, channel: str, msg: ChannelMessage) -> ChannelMessage:
    """Inline content, or the saved template's content (the template must match the channel)."""
    if not msg.templateId:
        if channel == "whatsapp" and not msg.whatsapp:
            raise ValidationFailed("WhatsApp messages must use an approved WhatsApp template.")
        if channel != "whatsapp" and not msg.body.strip():
            raise ValidationFailed(f"Write a message for {channel}.")
        if channel == "email" and not msg.subject.strip():
            raise ValidationFailed("Email messages need a subject.")
        unknown = {m.group(1) for m in VAR_RE.finditer(msg.subject + msg.body)} - set(VARIABLES)
        if unknown:
            raise ValidationFailed(f"Unknown variables: {', '.join(sorted(unknown))}.")
        return msg
    t = db.repo(COLLECTION).get(msg.templateId)
    if not t or t.get("channel") != channel:
        raise ValidationFailed(f"Template {msg.templateId} is not a {channel} template.")
    return ChannelMessage(templateId=msg.templateId, subject=t.get("subject", ""), body=t.get("body", ""),
                          dltTemplateId=t.get("dltTemplateId", ""), whatsapp=t.get("whatsapp"))
