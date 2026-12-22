"""Common AI provider interface.

Every adapter turns provider errors into ProviderError / NotConfigured with a safe message,
retries 429 and 5xx with exponential backoff, and never logs prompts or keys.
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from app.core.exceptions import ProviderError

TIMEOUT = httpx.Timeout(60.0, connect=10.0)
MAX_ATTEMPTS = 3

#: Tests replace these: an httpx transport (MockTransport) and a no-op sleep.
transport: httpx.BaseTransport | None = None
sleep = time.sleep


@dataclass
class TextResult:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    finish_reason: str = ""
    model: str = ""


@dataclass
class ImageResult:
    data: bytes
    mime: str = "image/png"
    latency_ms: int = 0
    model: str = ""


@dataclass
class Message:
    role: str  # "user" | "assistant"
    content: str


@dataclass
class ProviderOptions:
    """Provider-specific settings that are not secret (e.g. Vertex project/location)."""

    extra: dict[str, Any] = field(default_factory=dict)


class AIProvider(Protocol):
    id: str

    def generate_text(self, model: str, system: str, messages: list[Message], max_tokens: int,
                      temperature: float | None) -> TextResult: ...

    def generate_image(self, model: str, prompt: str, size: str) -> ImageResult: ...

    def list_models(self) -> list[str]: ...

    def test(self, model: str) -> TextResult: ...


def client() -> httpx.Client:
    return httpx.Client(timeout=TIMEOUT, transport=transport) if transport else httpx.Client(timeout=TIMEOUT)


def request(method: str, url: str, *, provider: str, **kwargs: Any) -> httpx.Response:
    """HTTP call with retries on 429/5xx and connection errors."""
    last: Exception | None = None
    for attempt in range(MAX_ATTEMPTS):
        try:
            with client() as c:
                r = c.request(method, url, **kwargs)
        except httpx.HTTPError as exc:
            last = exc
        else:
            if r.status_code == 429 or r.status_code >= 500:
                last = ProviderError(f"{provider} is busy or unavailable (HTTP {r.status_code}).",
                                     code="ai_provider_unavailable")
                retry_after = r.headers.get("retry-after", "")
                if attempt < MAX_ATTEMPTS - 1:
                    delay = float(retry_after) if retry_after.isdigit() else min(2 ** attempt + random.random(), 20)
                    sleep(delay)
                continue
            if r.status_code in (401, 403):
                raise ProviderError(f"{provider} rejected the API key (HTTP {r.status_code}).", code="ai_auth_failed")
            if r.status_code >= 400:
                raise ProviderError(f"{provider} rejected the request: {_error_message(r)}", code="ai_bad_request")
            return r
        if attempt < MAX_ATTEMPTS - 1:
            sleep(min(2 ** attempt + random.random(), 20))
    if isinstance(last, ProviderError):
        raise last
    raise ProviderError(f"{provider} could not be reached.", code="ai_provider_unreachable") from last


def _error_message(r: httpx.Response) -> str:
    try:
        body = r.json()
    except ValueError:
        return f"HTTP {r.status_code}"
    err = body.get("error") if isinstance(body, dict) else None
    if isinstance(err, dict):
        return str(err.get("message", ""))[:300] or f"HTTP {r.status_code}"
    if isinstance(err, str):
        return err[:300]
    return f"HTTP {r.status_code}"


def elapsed_ms(start: float) -> int:
    return int((time.perf_counter() - start) * 1000)
