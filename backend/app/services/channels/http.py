"""One place to build HTTP clients for channel providers, so tests can inject
`httpx.MockTransport` (set `transport`) and nothing ever reaches a real provider."""

from __future__ import annotations

import httpx

from app.core.exceptions import ProviderError

transport: httpx.BaseTransport | None = None


def client(timeout: float = 15.0) -> httpx.Client:
    return httpx.Client(transport=transport, timeout=timeout)


def request(method: str, url: str, *, provider: str, **kwargs) -> httpx.Response:
    try:
        with client() as c:
            return c.request(method, url, **kwargs)
    except httpx.HTTPError as exc:
        raise ProviderError(f"{provider} could not be reached.", code="provider_unreachable") from exc


def provider_message(resp: httpx.Response) -> str:
    """Short, safe error text from a provider response (never echoes credentials)."""
    try:
        data = resp.json()
    except ValueError:
        return f"HTTP {resp.status_code}"
    if isinstance(data, dict):
        err = data.get("error")
        if isinstance(err, dict):
            return str(err.get("message") or err.get("error_user_msg") or err)[:200]
        for key in ("message", "msg", "detail", "type"):
            if data.get(key):
                return str(data[key])[:200]
    return f"HTTP {resp.status_code}"
