"""Anthropic Claude through the official `anthropic` Python SDK (Messages API).

Current Claude models reject sampling parameters (temperature) and run adaptive thinking by
default, so neither is sent; depth is controlled with `output_config.effort`. For models that
support it, server-side refusal fallbacks are enabled (`fallbacks: "default"`).
"""

from __future__ import annotations

import time

import anthropic

from app.core.exceptions import ProviderError
from app.integrations.ai import base
from app.integrations.ai.base import ImageResult, Message, TextResult

FALLBACK_MODELS = {"claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5"}
#: Models that still accept `temperature` (pre-4.7 generation).
SAMPLING_MODELS = ("claude-sonnet-4-6", "claude-opus-4-6", "claude-haiku-4-5")

#: Tests set an `httpx2.MockTransport` here (the SDK is built on httpx2, not httpx).
http_transport = None


class AnthropicProvider:
    id = "anthropic"
    label = "Anthropic Claude"

    def __init__(self, api_key: str):
        kwargs: dict = {"api_key": api_key, "max_retries": base.MAX_ATTEMPTS - 1, "timeout": 120.0}
        if http_transport is not None:
            kwargs["http_client"] = anthropic.DefaultHttpxClient(transport=http_transport)
        self.client = anthropic.Anthropic(**kwargs)

    def generate_text(self, model, system, messages, max_tokens, temperature) -> TextResult:
        params: dict = {
            "model": model,
            "max_tokens": max_tokens,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "output_config": {"effort": "medium"},
        }
        if system:
            params["system"] = system
        if temperature is not None and model.startswith(SAMPLING_MODELS):
            params["temperature"] = temperature
        start = time.perf_counter()
        try:
            if model in FALLBACK_MODELS:
                response = self.client.beta.messages.create(
                    betas=["server-side-fallback-2026-07-01"], fallbacks="default", **params)
            else:
                response = self.client.messages.create(**params)
        except anthropic.AuthenticationError as exc:
            raise ProviderError("Anthropic rejected the API key.", code="ai_auth_failed") from exc
        except anthropic.PermissionDeniedError as exc:
            raise ProviderError("This Anthropic key can't use that model.", code="ai_auth_failed") from exc
        except anthropic.NotFoundError as exc:
            raise ProviderError(f"Anthropic doesn't know the model '{model}'.", code="ai_bad_request") from exc
        except anthropic.RateLimitError as exc:
            raise ProviderError("Anthropic rate limit reached. Try again shortly.", code="ai_provider_unavailable") from exc
        except anthropic.BadRequestError as exc:
            raise ProviderError(f"Anthropic rejected the request: {exc.message[:300]}", code="ai_bad_request") from exc
        except anthropic.APIStatusError as exc:
            raise ProviderError(f"Anthropic is unavailable (HTTP {exc.status_code}).", code="ai_provider_unavailable") from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderError("Anthropic could not be reached.", code="ai_provider_unreachable") from exc
        if response.stop_reason == "refusal":
            raise ProviderError("Claude declined this request.", code="ai_refused")
        text = "".join(block.text for block in response.content if block.type == "text")
        return TextResult(text=text, input_tokens=response.usage.input_tokens, output_tokens=response.usage.output_tokens,
                          latency_ms=base.elapsed_ms(start), finish_reason=str(response.stop_reason or ""),
                          model=response.model)

    def generate_image(self, model, prompt, size) -> ImageResult:
        raise ProviderError("Claude doesn't generate images. Route image features to another provider.",
                            code="ai_capability_unsupported")

    def list_models(self) -> list[str]:
        try:
            return sorted(m.id for m in self.client.models.list())
        except anthropic.APIError as exc:
            raise ProviderError("Could not list Anthropic models.", code="ai_provider_unavailable") from exc

    def test(self, model) -> TextResult:
        return self.generate_text(model, "", [Message("user", "Reply with the single word: ready")], 64, None)
