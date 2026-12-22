"""OpenAI and OpenAI-compatible providers (xAI, NVIDIA NIM, OpenRouter): Chat Completions
(`POST {base}/chat/completions`), Images (`POST {base}/images/generations`) and
`GET {base}/models`, all with `Authorization: Bearer <key>`."""

from __future__ import annotations

import base64
import time

from app.core.exceptions import ProviderError
from app.integrations.ai import base
from app.integrations.ai.base import ImageResult, Message, TextResult


class OpenAICompatProvider:
    def __init__(self, provider_id: str, label: str, base_url: str, api_key: str, *, supports_images: bool,
                 extra_headers: dict[str, str] | None = None, max_tokens_field: str = "max_tokens"):
        self.id = provider_id
        self.label = label
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.supports_images = supports_images
        self.extra_headers = extra_headers or {}
        self.max_tokens_field = max_tokens_field

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json", **self.extra_headers}

    def generate_text(self, model, system, messages, max_tokens, temperature) -> TextResult:
        body: dict = {
            "model": model,
            "messages": ([{"role": "system", "content": system}] if system else [])
            + [{"role": m.role, "content": m.content} for m in messages],
            self.max_tokens_field: max_tokens,
        }
        if temperature is not None:
            body["temperature"] = temperature
        start = time.perf_counter()
        r = base.request("POST", f"{self.base_url}/chat/completions", provider=self.label, headers=self._headers(), json=body)
        data = r.json()
        choices = data.get("choices") or []
        if not choices:
            raise ProviderError(f"{self.label} returned no output.", code="ai_empty_response")
        choice = choices[0]
        content = (choice.get("message") or {}).get("content") or ""
        if isinstance(content, list):  # some compatible servers return content parts
            content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
        usage = data.get("usage") or {}
        return TextResult(text=content, input_tokens=int(usage.get("prompt_tokens") or 0),
                          output_tokens=int(usage.get("completion_tokens") or 0), latency_ms=base.elapsed_ms(start),
                          finish_reason=str(choice.get("finish_reason") or ""), model=str(data.get("model") or model))

    def generate_image(self, model, prompt, size) -> ImageResult:
        if not self.supports_images:
            raise ProviderError(f"{self.label} doesn't generate images here.", code="ai_capability_unsupported")
        body: dict = {"model": model, "prompt": prompt, "n": 1}
        if self.id == "openai":
            body["size"] = size  # gpt-image models always return base64
        else:
            body["response_format"] = "b64_json"
        start = time.perf_counter()
        r = base.request("POST", f"{self.base_url}/images/generations", provider=self.label, headers=self._headers(), json=body)
        items = (r.json() or {}).get("data") or []
        if not items:
            raise ProviderError(f"{self.label} returned no image.", code="ai_empty_response")
        item = items[0]
        if item.get("b64_json"):
            raw = base64.b64decode(item["b64_json"])
        elif item.get("url"):
            raw = base.request("GET", item["url"], provider=self.label).content
        else:
            raise ProviderError(f"{self.label} returned no image data.", code="ai_empty_response")
        mime = "image/jpeg" if raw[:3] == b"\xff\xd8\xff" else "image/webp" if raw[8:12] == b"WEBP" else "image/png"
        return ImageResult(data=raw, mime=mime, latency_ms=base.elapsed_ms(start), model=model)

    def list_models(self) -> list[str]:
        r = base.request("GET", f"{self.base_url}/models", provider=self.label, headers=self._headers())
        return sorted({str(m.get("id")) for m in (r.json() or {}).get("data", []) if m.get("id")})

    def test(self, model) -> TextResult:
        return self.generate_text(model, "", [Message("user", "Reply with the single word: ready")], 16, None)
