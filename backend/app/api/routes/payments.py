"""Payment gateways, transactions and refunds."""

from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, Query, Request, Response

from app.core.config import get_settings
from app.core.deps import db_dep, identity_dep
from app.core.exceptions import Unauthorized
from app.core.security import Principal, require
from app.integrations.firebase.identity import Identity
from app.repositories.base import Database
from app.schemas.common import page_response
from app.schemas.payments import GatewayUpdate, RefundIn
from app.services import audit
from app.services.payments import gateways, transactions

router = APIRouter(prefix="/payments", tags=["payments"])


def public_base(request: Request) -> str:
    """The site origin as the browser/provider sees it (Hosting forwards the original host)."""
    host = request.headers.get("x-forwarded-host") or request.headers.get("host", "")
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    return f"{proto}://{host.split(',')[0].strip()}"


def webhook_base(request: Request) -> str:
    return f"{public_base(request)}{get_settings().api_prefix}/webhooks/payments"


def _day(d: date | None) -> datetime | None:
    return datetime(d.year, d.month, d.day, tzinfo=UTC) if d else None


def _params(gateway, status, currency, purpose, user, q, from_, to, min_amount, max_amount) -> dict:
    return {
        "gateway": gateway,
        "status": status,
        "currency": currency,
        "purpose": purpose,
        "uid": user,
        "q": q,
        "from": _day(from_),
        "to": _day(to),
        "minAmount": min_amount,
        "maxAmount": max_amount,
    }


@router.get("/summary")
def summary(
    days: int = Query(30, ge=7, le=365),
    _: Principal = Depends(require("payment.view")),
    db: Database = Depends(db_dep),
) -> dict:
    return transactions.summary(db, days)


@router.get("/settings")
def get_settings_(
    request: Request,
    _: Principal = Depends(require("payment.manage_settings")),
    db: Database = Depends(db_dep),
) -> dict:
    return {"items": gateways.list_all(db, webhook_base(request))}


@router.put("/settings/{gateway}")
def put_settings(
    gateway: str,
    body: GatewayUpdate,
    request: Request,
    principal: Principal = Depends(require("payment.manage_settings")),
    db: Database = Depends(db_dep),
) -> dict:
    data = body.model_dump(exclude_none=True)
    doc = gateways.update(db, gateway, data)
    audit.record(
        db,
        principal,
        "payment.gateway_updated",
        resource_type="paymentGateways",
        resource_id=gateway,
        summary=f"Updated {gateway} settings",
        metadata={
            "fields": sorted(k for k in data if k != "secrets"),
            "secretsChanged": sorted(k for k, v in (data.get("secrets") or {}).items() if v),
        },
    )
    return gateways.view(gateway, doc, f"{webhook_base(request)}/{gateway}")


@router.post("/settings/{gateway}/test")
def test_gateway(
    gateway: str,
    principal: Principal = Depends(require("payment.manage_settings")),
    db: Database = Depends(db_dep),
) -> dict:
    result = gateways.test(db, gateway)
    audit.record(
        db,
        principal,
        "payment.gateway_tested",
        resource_type="paymentGateways",
        resource_id=gateway,
        summary=f"Connection test: {'ok' if result.ok else 'failed'}",
    )
    return {"ok": result.ok, "supported": result.supported, "message": result.message}


@router.get("/transactions")
def list_transactions(
    page: int = Query(1, ge=1, le=10_000),
    page_size: int = Query(20, ge=1, le=100),
    gateway: str | None = Query(None, pattern="^(razorpay|paytm|phonepe|stripe)$"),
    status: str | None = Query(None, max_length=30),
    currency: str | None = Query(None, min_length=3, max_length=3),
    purpose: str | None = Query(None, pattern="^(subscription|order)$"),
    user: str | None = Query(None, max_length=128),
    q: str | None = Query(None, max_length=60),
    from_: date | None = Query(None, alias="from"),
    to: date | None = None,
    min_amount: int | None = Query(None, ge=0),
    max_amount: int | None = Query(None, ge=0),
    sort: str = Query("createdAt", pattern="^(createdAt|amount|status)$"),
    dir: str = Query("desc", pattern="^(asc|desc)$"),
    _: Principal = Depends(require("payment.view")),
    db: Database = Depends(db_dep),
) -> dict:
    res = transactions.list_page(
        db,
        _params(gateway, status, currency, purpose, user, q, from_, to, min_amount, max_amount),
        page,
        page_size,
        sort,
        dir == "desc",
    )
    return page_response(res)


@router.get("/transactions/export")
def export(
    gateway: str | None = Query(None, pattern="^(razorpay|paytm|phonepe|stripe)$"),
    status: str | None = None,
    currency: str | None = Query(None, min_length=3, max_length=3),
    purpose: str | None = None,
    user: str | None = None,
    q: str | None = Query(None, max_length=60),
    from_: date | None = Query(None, alias="from"),
    to: date | None = None,
    min_amount: int | None = None,
    max_amount: int | None = None,
    principal: Principal = Depends(require("payment.export")),
    db: Database = Depends(db_dep),
) -> Response:
    data = transactions.export_csv(
        db, _params(gateway, status, currency, purpose, user, q, from_, to, min_amount, max_amount)
    )
    audit.record(
        db, principal, "payment.export", resource_type="payments", summary="Exported transactions (CSV)"
    )
    return Response(
        data,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="transactions-{date.today():%Y%m%d}.csv"'},
    )


@router.get("/transactions/{tx_id}")
def get_transaction(
    tx_id: str, _: Principal = Depends(require("payment.view")), db: Database = Depends(db_dep)
) -> dict:
    return transactions.detail(db, tx_id)


@router.post("/transactions/{tx_id}/refund")
def refund(
    tx_id: str,
    body: RefundIn,
    principal: Principal = Depends(require("payment.edit")),
    db: Database = Depends(db_dep),
    identity: Identity = Depends(identity_dep),
) -> dict:
    # Re-authenticate: refunds move money.
    from datetime import timedelta

    from app.services import rate_limit
    from app.services.auth import _api_key

    rate_limit.db_limit(db, f"reauth:{principal.uid}", limit=10, window=timedelta(minutes=15))
    try:
        if identity.check_password(_api_key(db), principal.email, body.password) != principal.uid:
            raise Unauthorized("Password confirmation failed.", code="reauth_failed")
    except Unauthorized as exc:
        raise Unauthorized("Your password is not correct.", code="reauth_failed") from exc
    return transactions.request_refund(db, principal, tx_id, body.amount, body.reason)
