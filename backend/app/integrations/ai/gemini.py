"""Google Gemini, server-side.

- Gemini API (Google AI): `POST https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent`
  with an API key in the `x-goog-api-key` header (kept out of URLs and logs).
- Vertex AI (no key): `https://{location}-aiplatform.googleapis.com/v1/projects/{project}/locations/{location}/publishers/google/models/{model}:generateContent`
  with an OAuth token from Application Default Credentials.
Images use a Gemini image model through generateContent with `responseModalities: ["IMAGE"]`.

Firebase AI Logic is the browser/mobile SDK for the same models. The console calls Gemini
server-side instead, so keys, budgets and observability stay on the server.
"""

from __future__ import annotations

import base64
import time

from app.core.exceptions import ProviderError
from app.integrations.ai import base
from app.integrations.ai.base import ImageResult, Message, TextResult

API = "https://generativelanguage.googleapis.com/v1beta"


class GeminiProvider:
    id = "gemini"
    label = "Google Gemini"

    def __init__(self, api_key: str = "", *, vertex_project: str = "", vertex_location: str = "us-central1"):
        self.api_key = api_key
        self.vertex_project = vertex_project
        self.vertex_location = vertex_location or "us-central1"

    def _url(self, model: str, method: str = "generateContent") -> str:
        if self.vertex_project:
            loc = self.vertex_location
            host = "aiplatform.googleapis.com" if loc == "global" else f"{loc}-aiplatform.googleapis.com"
            return f"https://{host}/v1/projects/{self.vertex_project}/locations/{loc}/publishers/google/models/{model}:{method}"
        return f"{API}/models/{model}:{method}"

    def _headers(self) -> dict[str, str]:
        if self.vertex_project:
            import google.auth
            from google.auth.transport.requests import Request

            creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
            creds.refresh(Request())
            return {"Authorization": f"Bearer {creds.token}", "Content-Type": "application/json"}
        return {"x-goog-api-key": self.api_key, "Content-Type": "application/json"}

    def generate_text(self, model, system, messages, max_tokens, temperature) -> TextResult:
        body: dict = {
            "contents": [{"role": "model" if m.role == "assistant" else "user", "parts": [{"text": m.content}]}
                         for m in messages],
            "generationConfig": {"maxOutputTokens": max_tokens},
        }
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        if temperature is not None:
            body["generationConfig"]["temperature"] = temperature
        start = time.perf_counter()
        r = base.request("POST", self._url(model), provider=self.label, headers=self._headers(), json=body)
        data = r.json()
        if (data.get("promptFeedback") or {}).get("blockReason"):
            raise ProviderError("Gemini blocked this prompt.", code="ai_refused")
        candidates = data.get("candidates") or []
        if not candidates:
            raise ProviderError("Gemini returned no output.", code="ai_empty_response")
        parts = (candidates[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        usage = data.get("usageMetadata") or {}
        return TextResult(text=text, input_tokens=int(usage.get("promptTokenCount") or 0),
                          output_tokens=int(usage.get("candidatesTokenCount") or 0) + int(usage.get("thoughtsTokenCount") or 0),
                          latency_ms=base.elapsed_ms(start), finish_reason=str(candidates[0].get("finishReason") or ""),
                          model=str(data.get("modelVersion") or model))

    def generate_image(self, model, prompt, size) -> ImageResult:
        aspect = "16:9" if size.startswith(("1536", "1792")) else "1:1"
        body = {"contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": aspect}}}
        start = time.perf_counter()
        r = base.request("POST", self._url(model), provider=self.label, headers=self._headers(), json=body)
        for cand in r.json().get("candidates") or []:
            for part in (cand.get("content") or {}).get("parts") or []:
                inline = part.get("inlineData") or part.get("inline_data")
                if inline and inline.get("data"):
                    return ImageResult(data=base64.b64decode(inline["data"]), mime=inline.get("mimeType", "image/png"),
                                       latency_ms=base.elapsed_ms(start), model=model)
        raise ProviderError("Gemini returned no image.", code="ai_empty_response")

    def list_models(self) -> list[str]:
        if self.vertex_project:
            return []  # Vertex publisher models are not listed per project; enter the model ID.
        r = base.request("GET", f"{API}/models", provider=self.label, headers=self._headers(), params={"pageSize": 200})
        return sorted(m["name"].removeprefix("models/") for m in r.json().get("models", []) if m.get("name"))

    def test(self, model) -> TextResult:
        return self.generate_text(model, "", [Message("user", "Reply with the single word: ready")], 32, None)
