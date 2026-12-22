"""Website settings, branding and theme. Colours are validated hex values only, so a theme can
never inject CSS or script."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import Field, HttpUrl, field_validator, model_validator

from app.schemas.common import ApiModel

HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
TOKEN_KEYS = ("primary", "secondary", "accent", "background", "surface", "text", "textMuted", "border",
              "success", "warning", "error")


def _luminance(hex_color: str) -> float:
    rgb = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a: str, b: str) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return round((la + 0.05) / (lb + 0.05), 2)


class ThemeTokens(ApiModel):
    primary: str
    secondary: str
    accent: str
    background: str
    surface: str
    text: str
    textMuted: str
    border: str
    success: str
    warning: str
    error: str

    @field_validator(*TOKEN_KEYS)
    @classmethod
    def _hex(cls, v: str) -> str:
        if not HEX.match(v):
            raise ValueError("Use a 6-digit hex colour such as #FF3D00.")
        return v.upper()

    @model_validator(mode="after")
    def _contrast(self) -> ThemeTokens:
        # Body text must stay readable on cards and the page (WCAG AA 4.5:1).
        for bg in ("surface", "background"):
            if contrast(self.text, getattr(self, bg)) < 4.5:
                raise ValueError(f"Main text needs at least 4.5:1 contrast on {bg}.")
        if contrast(self.textMuted, self.surface) < 3:
            raise ValueError("Secondary text needs at least 3:1 contrast on surface.")
        return self


class Theme(ApiModel):
    preset: Literal["default", "orange", "blue", "green", "purple", "slate", "custom"] = "default"
    defaultMode: Literal["light", "dark", "system"] = "light"
    light: ThemeTokens
    dark: ThemeTokens


class FooterLink(ApiModel):
    label: str = Field(min_length=1, max_length=40)
    url: HttpUrl | str = Field(max_length=300)

    @field_validator("url")
    @classmethod
    def _safe_url(cls, v):
        s = str(v)
        if not (s.startswith("https://") or s.startswith("http://") or s.startswith("/")):
            raise ValueError("Links must start with https://, http:// or /.")
        return s


class Branding(ApiModel):
    name: str = Field(min_length=1, max_length=80)
    tagline: str = Field("", max_length=160)
    logoUrl: str = Field("", max_length=1000)
    compactLogoUrl: str = Field("", max_length=1000)
    faviconUrl: str = Field("", max_length=1000)
    supportEmail: str = Field("", max_length=200)
    supportPhone: str = Field("", max_length=40)
    publicUrl: str = Field("", max_length=300)
    defaultLanguage: str = Field("en", max_length=10)
    timezone: str = Field("Asia/Kolkata", max_length=60)


class Footer(ApiModel):
    copyrightText: str = Field("All rights reserved.", max_length=160)
    copyrightYear: int = Field(2026, ge=1990, le=2100)
    links: list[FooterLink] = Field(default_factory=list, max_length=8)


class AnalyticsSettings(ApiModel):
    measurementId: str = Field("", max_length=40)
    ga4PropertyId: str = Field("", max_length=30)
    consentRequired: bool = True


class GeneralSettings(ApiModel):
    maintenanceMode: bool = False
    allowNotifications: bool = True
    dateFormat: str = Field("dd MMM yyyy", max_length=30)
    currency: str = Field("INR", min_length=3, max_length=3)


class WebsiteSettings(ApiModel):
    branding: Branding
    theme: Theme
    footer: Footer = Field(default_factory=Footer)
    analytics: AnalyticsSettings = Field(default_factory=AnalyticsSettings)
    general: GeneralSettings = Field(default_factory=GeneralSettings)
