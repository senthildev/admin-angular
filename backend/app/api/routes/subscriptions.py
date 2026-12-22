"""Subscription & billing for this installation."""

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse

from app.api.routes.payments import public_base
from app.core.deps import db_dep
from app.core.exceptions import Forbidden
from app.core.security import Principal, require
from app.repositories.base import Database
from app.schemas.subscriptions import CancelIn, CheckoutIn, PlanCreate, PlanPatch
from app.services import audit
from app.services.subscriptions import service

router = APIRouter(prefix="/subscriptions", tags=["subscriptions"])


@router.get("/plans")
def plans(
    all: bool = Query(False),
    principal: Principal = Depends(require("subscription.view")),
    db: Database = Depends(db_dep),
) -> dict:
    if all and not principal.can("subscription.manage_settings"):
        raise Forbidden("You don't have permission to manage plans.")
    return {"items": service.list_plans(db, include_inactive=all)}


@router.post("/plans", status_code=201)
def create_plan(
    body: PlanCreate,
    principal: Principal = Depends(require("subscription.manage_settings")),
    db: Database = Depends(db_dep),
) -> dict:
    plan = service.create_plan(db, body.model_dump(mode="json"))
    audit.record(
        db,
        principal,
        "subscription.plan_created",
        resource_type="subscriptionPlans",
        resource_id=plan["id"],
        summary=f"Created plan {plan['name']}",
    )
    return plan


@router.patch("/plans/{plan_id}")
def update_plan(
    plan_id: str,
    body: PlanPatch,
    principal: Principal = Depends(require("subscription.manage_settings")),
    db: Database = Depends(db_dep),
) -> dict:
    plan = service.update_plan(db, plan_id, body.model_dump(mode="json", exclude_none=True))
    audit.record(
        db,
        principal,
        "subscription.plan_updated",
        resource_type="subscriptionPlans",
        resource_id=plan_id,
        summary=f"Updated plan {plan.get('name')}",
    )
    return plan


@router.delete("/plans/{plan_id}")
def delete_plan(
    plan_id: str,
    principal: Principal = Depends(require("subscription.manage_settings")),
    db: Database = Depends(db_dep),
) -> dict:
    service.delete_plan(db, plan_id)
    audit.record(
        db,
        principal,
        "subscription.plan_deleted",
        resource_type="subscriptionPlans",
        resource_id=plan_id,
        summary=f"Deleted plan {plan_id}",
        severity="warning",
    )
    return {"ok": True}


@router.get("/current")
def current(_: Principal = Depends(require("subscription.view")), db: Database = Depends(db_dep)) -> dict:
    return service.current(db)


@router.get("/history")
def history(_: Principal = Depends(require("subscription.view")), db: Database = Depends(db_dep)) -> dict:
    return {
        "history": service.history(db),
        "payments": service.payment_history(db),
        "invoices": service.invoices(db),
    }


@router.get("/invoices/{invoice_id}", response_class=HTMLResponse)
def invoice(
    invoice_id: str, _: Principal = Depends(require("subscription.view")), db: Database = Depends(db_dep)
) -> HTMLResponse:
    return HTMLResponse(
        service.invoice_html(db, invoice_id),
        headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"},
    )


@router.post("/checkout")
def checkout(
    body: CheckoutIn,
    request: Request,
    principal: Principal = Depends(require("subscription.edit")),
    db: Database = Depends(db_dep),
) -> dict:
    return service.checkout(
        db,
        principal,
        plan_id=body.planId,
        interval=body.interval,
        gateway=body.gateway,
        return_url=f"{public_base(request)}/admin/settings/subscription",
    )


@router.post("/cancel")
def cancel(
    body: CancelIn,
    principal: Principal = Depends(require("subscription.edit")),
    db: Database = Depends(db_dep),
) -> dict:
    return service.set_cancel(db, principal, body.cancel)
