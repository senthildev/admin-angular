"""Unified composer and message history (campaigns and deliveries)."""

from fastapi import APIRouter, Depends, Query, Request

from app.api.routes.channels import callback_base
from app.core.deps import db_dep
from app.core.security import Principal, require
from app.repositories.base import Database
from app.schemas.channels import Audience, CampaignIn, TestSendIn
from app.schemas.common import ApiModel, page_response
from app.services.channels import campaigns

router = APIRouter(prefix="/messages", tags=["messages"])


class EstimateIn(ApiModel):
    channels: list[str]
    audience: Audience


@router.post("/estimate")
def estimate(body: EstimateIn, db: Database = Depends(db_dep), _: Principal = Depends(require("channel.create"))) -> dict:
    chans = [c for c in dict.fromkeys(body.channels) if c in ("email", "sms", "whatsapp", "voice")]
    return campaigns.estimate(db, body.audience, chans)


@router.get("/recipients")
def recipients(search: str = Query("", max_length=80), role: str = Query("", max_length=40), db: Database = Depends(db_dep),
               _: Principal = Depends(require("channel.create"))) -> dict:
    """Recipient picker: matching users with which channels they can receive."""
    res = campaigns.resolve_audience(db, Audience(mode="filtered", search=search, role=role), ["email", "sms"])
    users = {u["id"]: u for c in res["recipients"].values() for u in c}
    items = [{"uid": u["id"], "name": u.get("displayName") or u.get("username") or "", "email": u.get("email", ""),
              "phone": u.get("phone", ""), "role": u.get("role", "user")} for u in list(users.values())[:50]]
    return {"items": items}


@router.post("/preview")
def preview(body: TestSendIn, db: Database = Depends(db_dep), principal: Principal = Depends(require("channel.create"))) -> dict:
    me = db.repo("users").get(principal.uid) or {"displayName": principal.name, "email": principal.email}
    return campaigns.preview(db, body, me)


@router.post("/test")
def test_send(body: TestSendIn, db: Database = Depends(db_dep), principal: Principal = Depends(require("channel.create"))) -> dict:
    return {"results": campaigns.test_send(db, principal, body)}


@router.post("", status_code=201)
def create(body: CampaignIn, request: Request, db: Database = Depends(db_dep),
           principal: Principal = Depends(require("channel.create"))) -> dict:
    return campaigns.create(db, principal, body, callback_base(request))


@router.get("")
def history(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
            status: str = Query("", pattern="^(|queued|scheduled|sending|completed|failed|cancelled)$"),
            channel: str = Query("", pattern="^(|email|sms|whatsapp|voice)$"), search: str = Query("", max_length=80),
            db: Database = Depends(db_dep), _: Principal = Depends(require("channel.view"))) -> dict:
    return page_response(campaigns.list_campaigns(db, page=page, size=page_size, status=status, channel=channel, search=search))


@router.get("/{campaign_id}")
def detail(campaign_id: str, db: Database = Depends(db_dep), _: Principal = Depends(require("channel.view"))) -> dict:
    return campaigns.detail(db, campaign_id)


@router.get("/{campaign_id}/deliveries")
def deliveries(campaign_id: str, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
               status: str = Query("", pattern="^(|queued|sending|sent|delivered|failed)$"),
               channel: str = Query("", pattern="^(|email|sms|whatsapp|voice)$"),
               db: Database = Depends(db_dep), _: Principal = Depends(require("channel.view"))) -> dict:
    campaigns.detail(db, campaign_id)
    return page_response(campaigns.list_deliveries(db, campaign_id, page=page, size=page_size, status=status, channel=channel))


@router.post("/{campaign_id}/cancel")
def cancel(campaign_id: str, db: Database = Depends(db_dep), principal: Principal = Depends(require("channel.create"))) -> dict:
    return campaigns.cancel(db, principal, campaign_id)
