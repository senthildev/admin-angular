"""Append-only audit log (`auditLogs`). Records who did what to which resource. Never stores
secrets, passwords, OTPs or tokens; `metadata` must already be safe to show admins."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from app.core.logging import request_id_var
from app.repositories.base import Database

if TYPE_CHECKING:
    from app.core.security import Principal

logger = logging.getLogger("admin.audit")

COLLECTION = "auditLogs"
_REDACT = ("password", "secret", "token", "otp", "code", "key", "authorization")


def _safe(meta: dict | None) -> dict:
    out: dict[str, Any] = {}
    for k, v in (meta or {}).items():
        if any(r in k.lower() for r in _REDACT):
            out[k] = "[redacted]"
        elif isinstance(v, dict):
            out[k] = _safe(v)
        else:
            out[k] = v
    return out


def record(db: Database, actor: Principal | None, action: str, *, resource_type: str, resource_id: str = "",
           summary: str = "", metadata: dict | None = None, severity: str = "info", ip: str = "",
           user_agent: str = "") -> None:
    try:
        db.repo(COLLECTION).create({
            "actorUid": actor.uid if actor else "",
            "actorEmail": actor.email if actor else "",
            "action": action,
            "resourceType": resource_type,
            "resourceId": resource_id,
            "summary": summary,
            "severity": severity,
            "metadata": _safe(metadata),
            "requestId": request_id_var.get(),
            "ip": ip or (actor.ip if actor else ""),
            "userAgent": (user_agent or (actor.user_agent if actor else ""))[:300],
        })
    except Exception:  # auditing must never break the operation itself, but must be visible
        logger.exception("audit write failed", extra={"action": action, "resource": resource_type})
