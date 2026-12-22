"""Admin Panel API (Cloud Run `admin-panel-api`).

Admin API at API_PREFIX (/admin/api/v1): <your-site>/admin/api/** (same origin as the console).
"""

from __future__ import annotations

import logging
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.router import api_router
from app.core.config import Settings, get_settings
from app.core.exceptions import error_body, install_error_handlers
from app.core.logging import configure_logging, request_id_var
from app.services.rate_limit import memory_limiter

logger = logging.getLogger("admin.api")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    if settings.is_production and not settings.secrets_encryption_key and settings.secret_store == "database":
        # Not fatal: every secret read/write refuses to run without the key (services/secrets.py).
        logger.warning("SECRETS_ENCRYPTION_KEY is not set; provider credentials can't be stored or read.")

    docs = settings.environment != "production"
    app = FastAPI(
        title="Admin Panel API",
        version="2.0.0",
        description="Admin API (`/admin/api/v1`). Authenticate with "
                    "`Authorization: Bearer <Firebase ID token>`; console requests also send `X-Session-Id`. "
                    "Errors use the `{error: {code, message, requestId}}` envelope.",
        openapi_url=f"{settings.api_prefix}/openapi.json" if docs else None,
        docs_url=f"{settings.api_prefix}/docs" if docs else None,
        redoc_url=None,
    )
    install_error_handlers(app)

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
        token = request_id_var.set(rid)
        started = time.perf_counter()
        try:
            path = request.url.path
            if path.startswith("/admin/") and settings.admin_hosts:
                host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(",")[0]
                if host.strip().lower() not in settings.admin_hosts:
                    return JSONResponse(error_body("not_found", "Not found."), status_code=404)
            length = int(request.headers.get("content-length") or 0)
            if length > settings.max_body_bytes:
                return JSONResponse(error_body("payload_too_large", "The request is too large."), status_code=413)
            ip = (request.headers.get("x-forwarded-for", "").split(",")[0].strip()
                  or (request.client.host if request.client else "-"))
            if not memory_limiter.allow(f"ip:{ip}", settings.rate_limit_per_minute):
                return JSONResponse(error_body("rate_limited", "Too many requests. Slow down a little."),
                                    status_code=429, headers={"Retry-After": "30"})
            response = await call_next(request)
            response.headers["X-Request-Id"] = rid
            response.headers.setdefault("Cache-Control", "no-store")
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
            logger.info("request", extra={"method": request.method, "path": request.url.path,
                                          "status": response.status_code,
                                          "latencyMs": round((time.perf_counter() - started) * 1000, 1),
                                          "uid": getattr(request.state, "uid", None)})
            return response
        finally:
            request_id_var.reset(token)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Session-Id", "X-Request-Id", "Idempotency-Key", "X-Client"],
        expose_headers=["X-Request-Id"],
        max_age=3600,
    )
    app.include_router(api_router, prefix=settings.api_prefix)
    return app


app = create_app()
