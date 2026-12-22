"""Request models for the AI module."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from app.schemas.common import ApiModel

ProviderId = Literal["gemini", "openai", "anthropic", "xai", "nvidia", "openrouter"]
FeatureId = Literal["feed_content", "banner_image", "avatar_image", "website_summary", "payment_summary",
                    "feeds_summary", "user_behaviour_summary", "threat_detection"]


class ProviderOptionsIn(ApiModel):
    vertexProject: str = Field("", max_length=100, pattern=r"^[a-z0-9-]*$")
    vertexLocation: str = Field("", max_length=40, pattern=r"^[a-z0-9-]*$")
    baseUrl: str = Field("", max_length=300, pattern=r"^(https://.*)?$")
    siteUrl: str = Field("", max_length=300)
    appName: str = Field("", max_length=60)


class ProviderIn(ApiModel):
    enabled: bool = False
    textModel: str = Field("", max_length=150)
    imageModel: str = Field("", max_length=150)
    options: ProviderOptionsIn = Field(default_factory=ProviderOptionsIn)


class RouteIn(ApiModel):
    provider: ProviderId | Literal[""] = ""
    model: str = Field("", max_length=150)
    temperature: float | None = Field(None, ge=0, le=2)


class PriceIn(ApiModel):
    inputPer1M: float = Field(0, ge=0, le=10_000)
    outputPer1M: float = Field(0, ge=0, le=10_000)
    perImage: float = Field(0, ge=0, le=100)


class SafetyIn(ApiModel):
    maxTokens: int = Field(2000, ge=64, le=64_000)
    redactPii: bool = True
    logPrompts: bool = False
    dataSharingAcknowledged: bool = False


class ConfigIn(ApiModel):
    providers: dict[ProviderId, ProviderIn] = Field(default_factory=dict)
    features: dict[FeatureId, RouteIn] = Field(default_factory=dict)
    pricing: dict[str, PriceIn] = Field(default_factory=dict, max_length=200)
    safety: SafetyIn = Field(default_factory=SafetyIn)


class KeyIn(ApiModel):
    apiKey: str = Field(min_length=8, max_length=500)


class BudgetIn(ApiModel):
    monthlyLimit: float = Field(0, ge=0, le=1_000_000)
    thresholds: list[int] = Field(default_factory=lambda: [50, 80, 100], max_length=6)
    hardStop: bool = False


class TestIn(ApiModel):
    provider: ProviderId
    model: str = Field(min_length=1, max_length=150)
    prompt: str = Field(min_length=1, max_length=8000)
    system: str = Field("", max_length=4000)
    maxTokens: int = Field(512, ge=16, le=8000)
    temperature: float | None = Field(None, ge=0, le=2)
    kind: Literal["text", "image"] = "text"


class GenerateTextIn(ApiModel):
    feature: Literal["feed_content"] = "feed_content"
    title: str = Field("", max_length=200)
    type: str = Field("blog", max_length=40)
    tone: str = Field("professional", max_length=40)
    prompt: str = Field("", max_length=4000)
    length: Literal["short", "medium", "long"] = "medium"


class GenerateImageIn(ApiModel):
    kind: Literal["banner", "avatar"]
    prompt: str = Field(min_length=3, max_length=2000)


class FindingStatusIn(ApiModel):
    status: Literal["open", "resolved", "dismissed"]
