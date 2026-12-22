"""Payment provider webhooks. No user auth: every request must carry a valid provider
signature, and each event is applied at most once."""

import logging

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.core.deps import db_dep
from app.core.exceptions import NotFound, error_body
from app.core.security import client_ip
from app.integrations.payments import ADAPTERS
from app.integrations.payments.base import InvalidSignature
from app.repositories.base import Database
from app.services import audit
from app.services.payments import gateways, transactions
from app.services.rate_limit import memory_limiter

logger = logging.getLogger("admin.webhooks.payments")
router = APIRouter(prefix="/webhooks/payments", tags=["webhooks"])


@router.post("/{gateway}")
async def receive(gateway: str, request: Request, db: Database = Depends(db_dep)):
    if gateway not in ADAPTERS:
        raise NotFound("Unknown gateway.")
    if not memory_limiter.allow(f"webhook:{gateway}:{client_ip(request)}", 600):
        return JSONResponse(error_body("rate_limited", "Slow down."), status_code=429)
    body = await request.body()
    headers = {k.lower(): v for k, v in request.headers.items()}
    try:
        event = ADAPTERS[gateway].verify_webhook(gateways.config(db, gateway), body, headers)
    except InvalidSignature, ValueError, KeyError:
        audit.record(
            db,
            None,
            "payment.webhook_rejected",
            resource_type="payments",
            resource_id=gateway,
            severity="warning",
            summary=f"Rejected {gateway} webhook: invalid signature or payload",
            ip=client_ip(request),
        )
        logger.warning("webhook rejected", extra={"action": gateway})
        return JSONResponse(
            error_body("invalid_signature", "Signature verification failed."), status_code=400
        )
    result = transactions.apply_event(db, gateway, event)
    return {"received": True, **{k: v for k, v in result.items() if k in ("duplicate", "matched", "status")}}
