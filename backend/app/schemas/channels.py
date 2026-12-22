"""Channel configuration, templates and campaigns."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Literal

from pydantic import EmailStr, Field, field_validator, model_validator

from app.schemas.common import ApiModel

ChannelType = Literal["email", "sms", "whatsapp", "voice"]
CHANNELS: tuple[str, ...] = ("email", "sms", "whatsapp", "voice")
VARIABLES = ("name", "firstName", "email", "phone")
VAR_RE = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")
PHONE_RE = re.compile(r"^\+[1-9][0-9]{6,14}$")

#: provider -> (non-secret fields, secret fields, required non-secret, required secrets)
PROVIDERS: dict[str, dict[str, dict[str, tuple[str, ...]]]] = {
    "email": {"smtp": {"fields": ("host", "port", "username", "encryption", "senderName", "senderEmail", "replyTo"),
                       "secrets": ("password",), "required": ("host", "port", "senderEmail"), "requiredSecrets": ()}},
    "sms": {
        "msg91": {"fields": ("senderId", "defaultTemplateId", "dltEntityId"), "secrets": ("authKey",),
                  "required": ("senderId", "defaultTemplateId"), "requiredSecrets": ("authKey",)},
        "twilio": {"fields": ("accountSid", "fromNumber", "messagingServiceSid"), "secrets": ("authToken",),
                   "required": ("accountSid",), "requiredSecrets": ("authToken",)},
    },
    "whatsapp": {"meta": {"fields": ("phoneNumberId", "businessAccountId", "apiVersion", "defaultLanguage"),
                          "secrets": ("accessToken", "appSecret"), "required": ("phoneNumberId",),
                          "requiredSecrets": ("accessToken",)}},
    "voice": {"twilio": {"fields": ("accountSid", "callerId", "language", "voice"), "secrets": ("authToken",),
                         "required": ("accountSid", "callerId"), "requiredSecrets": ("authToken",)}},
}


class ChannelConfigIn(ApiModel):
    provider: str = Field(max_length=20)
    enabled: bool = True
    fields: dict[str, str | int] = Field(default_factory=dict)
    #: Only secrets being set or replaced; omitted ones are kept.
    secrets: dict[str, str] = Field(default_factory=dict)
    costPerMessage: float = Field(0, ge=0, le=1000)
    ratePerSecond: float = Field(5, gt=0, le=100)


class ChannelTestIn(ApiModel):
    action: Literal["connection", "send"] = "connection"
    to: str = Field("", max_length=200)


def find_variables(*texts: str) -> set[str]:
    return {m.group(1) for t in texts for m in VAR_RE.finditer(t or "")}


class WhatsAppBinding(ApiModel):
    name: str = Field(min_length=1, max_length=120, pattern=r"^[a-z0-9_]+$")
    language: str = Field("en", max_length=10)
    #: Template body parameters in order, each a variable name ({{1}} ← params[0]).
    params: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("params")
    @classmethod
    def _vars(cls, v: list[str]) -> list[str]:
        bad = [p for p in v if p not in VARIABLES]
        if bad:
            raise ValueError(f"Unknown variables: {', '.join(bad)}")
        return v


class TemplateIn(ApiModel):
    channel: ChannelType
    name: str = Field(min_length=1, max_length=80)
    subject: str = Field("", max_length=200)
    body: str = Field(min_length=1, max_length=5000)
    dltTemplateId: str = Field("", max_length=60)
    whatsapp: WhatsAppBinding | None = None

    @model_validator(mode="after")
    def _check(self) -> TemplateIn:
        unknown = find_variables(self.subject, self.body) - set(VARIABLES)
        if unknown:
            raise ValueError(f"Unknown variables: {', '.join(sorted(unknown))}. Use {', '.join('{{' + v + '}}' for v in VARIABLES)}.")
        if self.channel == "email" and not self.subject:
            raise ValueError("Email templates need a subject.")
        if self.channel == "whatsapp" and not self.whatsapp:
            raise ValueError("WhatsApp templates must be bound to an approved WhatsApp template.")
        if self.channel == "sms" and len(self.body) > 1000:
            raise ValueError("SMS messages are limited to 1,000 characters.")
        return self


class ChannelMessage(ApiModel):
    """The message for one channel in a campaign: a saved template, or inline content."""

    templateId: str = Field("", max_length=64)
    subject: str = Field("", max_length=200)
    body: str = Field("", max_length=5000)
    dltTemplateId: str = Field("", max_length=60)
    whatsapp: WhatsAppBinding | None = None


class Audience(ApiModel):
    mode: Literal["all", "filtered", "specific"] = "all"
    role: str = Field("", max_length=40)
    search: str = Field("", max_length=80)
    uids: list[str] = Field(default_factory=list, max_length=500)


class CampaignIn(ApiModel):
    title: str = Field(min_length=1, max_length=120)
    channels: list[ChannelType] = Field(min_length=1, max_length=4)
    audience: Audience = Field(default_factory=Audience)
    messages: dict[ChannelType, ChannelMessage]
    scheduledAt: datetime | None = None

    @model_validator(mode="after")
    def _check(self) -> CampaignIn:
        self.channels = list(dict.fromkeys(self.channels))
        missing = [c for c in self.channels if c not in self.messages]
        if missing:
            raise ValueError(f"Add a message for: {', '.join(missing)}.")
        return self


class TestSendIn(ApiModel):
    channels: list[ChannelType] = Field(min_length=1, max_length=4)
    messages: dict[ChannelType, ChannelMessage]
    #: Overrides for the test recipient; defaults to the signed-in admin's own email/phone.
    email: EmailStr | None = None
    phone: str = Field("", max_length=20)
