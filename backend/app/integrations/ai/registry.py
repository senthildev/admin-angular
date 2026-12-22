"""Provider catalog and factory. Model IDs here are editable defaults (admins can type any
model ID or pick from the provider's live model list)."""

from __future__ import annotations

from app.core.exceptions import NotConfigured
from app.integrations.ai.anthropic_provider import AnthropicProvider
from app.integrations.ai.base import AIProvider
from app.integrations.ai.gemini import GeminiProvider
from app.integrations.ai.openai_compat import OpenAICompatProvider

CATALOG: dict[str, dict] = {
    "gemini": {
        "label": "Google Gemini (Firebase AI Logic models)", "capabilities": ["text", "image"],
        "defaultTextModel": "gemini-3.8-flash", "defaultImageModel": "gemini-2.5-flash-image",
        "keyHelp": "Create a key in Google AI Studio, or leave the key empty and set a Vertex AI project to use the server's service account.",
        "docs": "https://ai.google.dev/api", "supportsVertex": True,
    },
    "openai": {
        "label": "OpenAI", "capabilities": ["text", "image"], "baseUrl": "https://api.openai.com/v1",
        "defaultTextModel": "gpt-5", "defaultImageModel": "gpt-image-1",
        "keyHelp": "platform.openai.com → API keys.", "docs": "https://platform.openai.com/docs/api-reference",
    },
    "anthropic": {
        "label": "Anthropic Claude", "capabilities": ["text"],
        "defaultTextModel": "claude-opus-5-5", "defaultImageModel": "",
        "keyHelp": "console.anthropic.com → API keys.", "docs": "https://platform.claude.com/docs",
    },
    "xai": {
        "label": "xAI Grok", "capabilities": ["text", "image"], "baseUrl": "https://api.x.ai/v1",
        "defaultTextModel": "grok-4.7", "defaultImageModel": "grok-imagine-image-2.0",
        "keyHelp": "console.x.ai → API keys.", "docs": "https://docs.x.ai/docs/api-reference",
    },
    "nvidia": {
        "label": "NVIDIA NIM", "capabilities": ["text"], "baseUrl": "https://integrate.api.nvidia.com/v1",
        "defaultTextModel": "meta/llama-3.3-70b-instruct", "defaultImageModel": "",
        "keyHelp": "build.nvidia.com → Get API key (or the URL of a self-hosted NIM endpoint).",
        "docs": "https://docs.api.nvidia.com/nim/reference", "customBaseUrl": True,
    },
    "openrouter": {
        "label": "OpenRouter", "capabilities": ["text"], "baseUrl": "https://openrouter.ai/api/v1",
        "defaultTextModel": "openrouter/auto", "defaultImageModel": "",
        "keyHelp": "openrouter.ai → Keys.", "docs": "https://openrouter.ai/docs/api-reference",
    },
}

PROVIDER_IDS = list(CATALOG)


def build(provider_id: str, api_key: str, options: dict | None = None) -> AIProvider:
    options = options or {}
    spec = CATALOG.get(provider_id)
    if spec is None:
        raise NotConfigured(f"Unknown AI provider '{provider_id}'.")
    if provider_id == "gemini":
        if not api_key and not options.get("vertexProject"):
            raise NotConfigured("Add a Gemini API key or a Vertex AI project first.", code="ai_not_configured")
        return GeminiProvider(api_key, vertex_project=options.get("vertexProject", ""),
                              vertex_location=options.get("vertexLocation", "us-central1"))
    if not api_key:
        raise NotConfigured(f"Add an API key for {spec['label']} first.", code="ai_not_configured")
    if provider_id == "anthropic":
        return AnthropicProvider(api_key)
    headers = {}
    if provider_id == "openrouter":
        headers = {"X-Title": options.get("appName") or "Admin Panel"}
        if options.get("siteUrl"):
            headers["HTTP-Referer"] = options["siteUrl"]
    return OpenAICompatProvider(
        provider_id, spec["label"], options.get("baseUrl") or spec["baseUrl"], api_key,
        supports_images="image" in spec["capabilities"], extra_headers=headers,
        max_tokens_field="max_completion_tokens" if provider_id == "openai" else "max_tokens",
    )
