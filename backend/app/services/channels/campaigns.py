"""Campaigns (`messageCampaigns`) and per-recipient deliveries (`messageDeliveries`).

Flow: create → (scheduled) → task `channels.send_campaign` materialises deliveries
idempotently (id = campaignId_channel_uid) → sends queued ones in batches at the channel's rate
→ failed ones are retried with backoff (max ATTEMPTS) → final status and counts. Re-running the
task never sends a delivery twice: only `queued` (or retryable `failed`) deliveries are sent, and
each is marked `sending` before the provider call.
"""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime

from app.core.exceptions import AppError, Conflict, NotFound, ValidationFailed
from app.core.security import Principal
from app.repositories.base import Database, Filter, ListQuery, now
from app.schemas.channels import Audience, CampaignIn, ChannelMessage, TestSendIn
from app.services import audit, notifications, tasks
from app.services.channels import config, sender
from app.services.channels import templates as tpl
from app.services.users import search_tokens

logger = logging.getLogger("admin.channels")

CAMPAIGNS = "messageCampaigns"
DELIVERIES = "messageDeliveries"
ATTEMPTS = 3
BATCH = 100
MAX_AUDIENCE = 10_000
RETRY_DELAYS = (60, 300)  # seconds before attempt 2 and 3
INACTIVE = ("inactive", "suspended", "deleted")


# -- audience ---------------------------------------------------------------------------------
def _candidates(db: Database, audience: Audience) -> list[dict]:
    users = db.repo("users")
    if audience.mode == "specific":
        if not audience.uids:
            raise ValidationFailed("Choose at least one recipient.")
        return users.get_many(audience.uids)
    filters: list[Filter] = []
    if audience.mode == "filtered":
        if audience.role:
            filters.append(Filter("role", "==", audience.role))
        term = search_tokens(audience.search.strip().lower())
        if audience.search.strip() and term:
            filters.append(Filter("searchTokens", "array_contains", max(term, key=len)))
    return users.scan(filters, limit=MAX_AUDIENCE)


def _opted_out(user: dict, channel: str) -> bool:
    prefs = user.get("preferences") or {}
    opt = prefs.get("optOut") or {}
    return bool(prefs.get("marketingOptOut") or (isinstance(opt, dict) and opt.get(channel)))


def _address(user: dict, channel: str) -> str:
    return (user.get("email") if channel == "email" else user.get("phone")) or ""


def resolve_audience(db: Database, audience: Audience, channels: list[str]) -> dict:
    """Eligible recipients per channel, with exclusion counts."""
    users = _candidates(db, audience)
    per: dict[str, list[dict]] = {c: [] for c in channels}
    excluded = {c: {"inactive": 0, "noAddress": 0, "optedOut": 0} for c in channels}
    for u in users:
        for c in channels:
            if u.get("status") in INACTIVE:
                excluded[c]["inactive"] += 1
            elif not _address(u, c):
                excluded[c]["noAddress"] += 1
            elif _opted_out(u, c):
                excluded[c]["optedOut"] += 1
            else:
                per[c].append(u)
    return {"total": len(users), "recipients": per, "excluded": excluded}


def estimate(db: Database, audience: Audience, channels: list[str]) -> dict:
    res = resolve_audience(db, audience, channels)
    out = []
    total_cost = 0.0
    for c in channels:
        doc = config.get(db, c)
        n = len(res["recipients"][c])
        cost = round(n * float(doc.get("costPerMessage") or 0), 2)
        total_cost += cost
        out.append({"channel": c, "recipients": n, "excluded": res["excluded"][c], "estimatedCost": cost,
                    "configured": config.is_configured(doc), "enabled": bool(doc.get("enabled"))})
    sample = next((u for c in channels for u in res["recipients"][c]), None)
    return {"audienceSize": res["total"], "channels": out, "estimatedCost": round(total_cost, 2),
            "sample": tpl.variables_for(sample) if sample else None}


# -- rendering / sending one message ------------------------------------------------------------------
def render_for(db: Database, channel: str, msg: ChannelMessage, user: dict, brand: str = "") -> dict:
    values = tpl.variables_for(user)
    if channel == "email":
        return {"subject": tpl.render(msg.subject, values), "html": tpl.to_html(msg.body, values, brand),
                "text": tpl.render(msg.body, values)}
    if channel == "whatsapp":
        wa = msg.whatsapp
        return {"template": wa.name, "language": wa.language, "params": [values.get(p, "") for p in wa.params],
                "text": tpl.render(msg.body, values) if msg.body else f"WhatsApp template “{wa.name}”"}
    return {"text": tpl.render(msg.body, values)}


def deliver(db: Database, channel: str, msg: ChannelMessage, user: dict, brand: str = "") -> str:
    r = render_for(db, channel, msg, user, brand)
    to = _address(user, channel)
    if channel == "email":
        return sender.send_email(db, to, r["subject"], r["html"], r["text"])
    if channel == "sms":
        variables = {"name": tpl.variables_for(user)["name"], "message": r["text"]} if msg.dltTemplateId else None
        return sender.send_sms(db, to, r["text"], template_id=msg.dltTemplateId, variables=variables)
    if channel == "whatsapp":
        return sender.send_whatsapp(db, to, template=r["template"], language=r["language"], params=r["params"])
    return sender.send_voice(db, to, r["text"])


def _brand(db: Database) -> str:
    from app.services import website

    return website.get(db)["branding"]["name"]


def preview(db: Database, body: TestSendIn, user: dict) -> dict:
    out = {}
    for c in body.channels:
        msg = tpl.resolve(db, c, body.messages[c])
        out[c] = render_for(db, c, msg, user, _brand(db))
    return out


def test_send(db: Database, actor: Principal, body: TestSendIn) -> list[dict]:
    me = db.repo("users").get(actor.uid) or {}
    target = {**me, "email": str(body.email or actor.email or me.get("email", "")),
              "phone": body.phone or me.get("phone", "")}
    results = []
    for c in body.channels:
        try:
            msg = tpl.resolve(db, c, body.messages[c])
            if not _address(target, c):
                raise ValidationFailed(f"Add your {'email' if c == 'email' else 'phone number'} to send a test {c}.")
            pid = deliver(db, c, msg, target, _brand(db))
            results.append({"channel": c, "ok": True, "providerMessageId": pid, "to": _address(target, c)})
        except AppError as exc:
            results.append({"channel": c, "ok": False, "error": exc.message, "code": exc.code})
    audit.record(db, actor, "channel.test_send", resource_type="channel", summary="Sent test messages",
                 metadata={"channels": body.channels, "results": [{k: r[k] for k in ("channel", "ok")} for r in results]})
    return results


# -- campaigns ----------------------------------------------------------------------------------------
def create(db: Database, actor: Principal, body: CampaignIn, callback_base: str = "") -> dict:
    messages = {c: tpl.resolve(db, c, body.messages[c]).model_dump(mode="json") for c in body.channels}
    for c in body.channels:
        doc = config.get(db, c)
        if not config.is_configured(doc) or not doc.get("enabled"):
            raise ValidationFailed(f"The {c} channel isn't configured and enabled yet.", code="channel_not_configured")
        if callback_base and doc.get("callbackBase") != callback_base:
            db.repo(config.COLLECTION).update(c, {sender.CALLBACK_BASE_KEY: callback_base})
    est = estimate(db, body.audience, body.channels)
    if not sum(ch["recipients"] for ch in est["channels"]):
        raise ValidationFailed("No eligible recipients for this audience.", code="no_recipients")
    scheduled = body.scheduledAt.astimezone(UTC) if body.scheduledAt else None
    if scheduled and scheduled <= now():
        raise ValidationFailed("Pick a time in the future, or send now.")
    campaign = db.repo(CAMPAIGNS).create({
        "title": body.title, "channels": body.channels, "audience": body.audience.model_dump(mode="json"),
        "messages": messages, "status": "scheduled" if scheduled else "queued", "scheduledAt": scheduled,
        "createdBy": actor.uid, "createdByEmail": actor.email, "recipientCount": sum(c["recipients"] for c in est["channels"]),
        "estimatedCost": est["estimatedCost"], "counts": {"queued": 0, "sent": 0, "delivered": 0, "failed": 0},
        "searchTokens": search_tokens(body.title),
    })
    delay = int((scheduled - now()).total_seconds()) if scheduled else 0
    tasks.enqueue("channels.send_campaign", {"campaignId": campaign["id"]}, delay_seconds=max(0, delay))
    audit.record(db, actor, "channel.campaign_created", resource_type="messageCampaigns", resource_id=campaign["id"],
                 summary=f"Campaign “{body.title}” {'scheduled' if scheduled else 'queued'}",
                 metadata={"channels": body.channels, "recipients": campaign["recipientCount"]})
    return campaign


def cancel(db: Database, actor: Principal, campaign_id: str) -> dict:
    c = db.repo(CAMPAIGNS).get(campaign_id)
    if not c:
        raise NotFound("Campaign not found.")
    if c["status"] not in ("scheduled", "queued"):
        raise Conflict("Only queued or scheduled campaigns can be cancelled.", code="not_cancellable")
    out = db.repo(CAMPAIGNS).update(campaign_id, {"status": "cancelled", "cancelledAt": now(), "cancelledBy": actor.uid})
    audit.record(db, actor, "channel.campaign_cancelled", resource_type="messageCampaigns", resource_id=campaign_id,
                 summary=f"Cancelled “{c['title']}”")
    return out


def _delivery_id(campaign_id: str, channel: str, uid: str) -> str:
    return f"{campaign_id}_{channel}_{uid}"


def _materialise(db: Database, campaign: dict) -> None:
    if campaign.get("materialisedAt"):
        return
    aud = Audience.model_validate(campaign["audience"])
    res = resolve_audience(db, aud, campaign["channels"])
    repo = db.repo(DELIVERIES)
    for channel, users in res["recipients"].items():
        for u in users:
            repo.create_if_absent(_delivery_id(campaign["id"], channel, u["id"]), {
                "campaignId": campaign["id"], "channel": channel, "uid": u["id"], "to": _address(u, channel),
                "status": "queued", "attempts": 0, "providerMessageId": "", "error": "",
            })
    db.repo(CAMPAIGNS).update(campaign["id"], {"materialisedAt": now()})


def _refresh_counts(db: Database, campaign_id: str) -> dict:
    repo = db.repo(DELIVERIES)
    base = [Filter("campaignId", "==", campaign_id)]
    counts = {s: repo.count(base + [Filter("status", "==", s)]) for s in ("queued", "sending", "sent", "delivered", "failed")}
    counts["sent"] += counts.pop("sending")
    return counts


@tasks.task("channels.send_campaign")
def send_campaign(payload: dict) -> dict:
    from app.repositories.factory import get_database

    return run_campaign(get_database(), payload["campaignId"])


def run_campaign(db: Database, campaign_id: str, *, sleep=time.sleep) -> dict:
    camps = db.repo(CAMPAIGNS)
    campaign = camps.get(campaign_id)
    if not campaign or campaign["status"] in ("cancelled", "completed"):
        return {"skipped": True}
    if campaign["status"] == "scheduled" and campaign.get("scheduledAt") and campaign["scheduledAt"] > now():
        return {"skipped": True, "reason": "not_due"}
    camps.update(campaign_id, {"status": "sending", "startedAt": campaign.get("startedAt") or now()})
    _materialise(db, campaign)
    brand = _brand(db)
    deliveries = db.repo(DELIVERIES)
    retry_needed = False
    for channel in campaign["channels"]:
        msg = ChannelMessage.model_validate(campaign["messages"][channel])
        rate = float(config.get(db, channel).get("ratePerSecond") or 5)
        while True:
            batch = deliveries.scan([Filter("campaignId", "==", campaign_id), Filter("channel", "==", channel),
                                     Filter("status", "==", "queued")], limit=BATCH)
            if not batch:
                break
            users = {u["id"]: u for u in db.repo("users").get_many(d["uid"] for d in batch)}
            for d in batch:
                if camps.get(campaign_id).get("status") == "cancelled":
                    return {"cancelled": True}
                deliveries.update(d["id"], {"status": "sending", "attempts": int(d.get("attempts", 0)) + 1})
                user = {**users.get(d["uid"], {}), "id": d["uid"]}
                user["email" if channel == "email" else "phone"] = d["to"]
                try:
                    pid = deliver(db, channel, msg, user, brand)
                    deliveries.update(d["id"], {"status": "sent", "providerMessageId": pid, "sentAt": now(), "error": ""})
                except AppError as exc:
                    attempts = int(d.get("attempts", 0)) + 1
                    retryable = exc.code not in ("invalid_phone", "invalid_email", "channel_not_configured", "channel_disabled")
                    deliveries.update(d["id"], {"status": "failed", "error": exc.message[:300], "errorCode": exc.code,
                                                "retryable": retryable and attempts < ATTEMPTS})
                    retry_needed |= retryable and attempts < ATTEMPTS
                sleep(1.0 / rate)
    if retry_needed:
        retry = deliveries.scan([Filter("campaignId", "==", campaign_id), Filter("status", "==", "failed"),
                                 Filter("retryable", "==", True)], limit=MAX_AUDIENCE)
        attempt = max((int(d.get("attempts", 1)) for d in retry), default=1)
        for d in retry:
            deliveries.update(d["id"], {"status": "queued", "retryable": False})
        camps.update(campaign_id, {"counts": _refresh_counts(db, campaign_id), "status": "sending"})
        tasks.enqueue("channels.send_campaign", {"campaignId": campaign_id},
                      delay_seconds=RETRY_DELAYS[min(attempt, len(RETRY_DELAYS)) - 1])
        return {"retrying": len(retry)}
    counts = _refresh_counts(db, campaign_id)
    total = sum(counts.values())
    status = "failed" if total and counts["failed"] == total else "completed"
    camps.update(campaign_id, {"counts": counts, "status": status, "completedAt": now()})
    if counts["failed"]:
        notifications.notify(db, title=f"Campaign “{campaign['title']}” had failures",
                             body=f"{counts['failed']} of {total} messages failed.", type="channel",
                             route=f"/channels?tab=history&campaign={campaign_id}", permission="channel.view")
    return {"status": status, "counts": counts}


def list_campaigns(db: Database, *, page: int, size: int, status: str = "", channel: str = "", search: str = ""):
    filters: list[Filter] = []
    if status:
        filters.append(Filter("status", "==", status))
    if channel:
        filters.append(Filter("channels", "array_contains", channel))
    elif search.strip():
        toks = search_tokens(search.strip().lower())
        if toks:
            filters.append(Filter("searchTokens", "array_contains", max(toks, key=len)))
    return db.repo(CAMPAIGNS).list(ListQuery(filters=filters, order_by="createdAt", descending=True, page=page, page_size=size))


def detail(db: Database, campaign_id: str) -> dict:
    c = db.repo(CAMPAIGNS).get(campaign_id)
    if not c:
        raise NotFound("Campaign not found.")
    if c["status"] in ("sending",):
        c["counts"] = _refresh_counts(db, campaign_id)
    return c


def list_deliveries(db: Database, campaign_id: str, *, page: int, size: int, status: str = "", channel: str = ""):
    filters = [Filter("campaignId", "==", campaign_id)]
    if status:
        filters.append(Filter("status", "==", status))
    if channel:
        filters.append(Filter("channel", "==", channel))
    return db.repo(DELIVERIES).list(ListQuery(filters=filters, order_by="createdAt", page=page, page_size=size))


# -- delivery callbacks ----------------------------------------------------------------------------
STATUS_MAP = {
    # Twilio SMS
    "queued": None, "accepted": None, "sending": None, "sent": "sent", "delivered": "delivered", "read": "delivered",
    "undelivered": "failed", "failed": "failed",
    # Twilio voice
    "completed": "delivered", "busy": "failed", "no-answer": "failed", "canceled": "failed",
    # MSG91 (numeric/text reports)
    "1": "delivered", "2": "failed", "16": "failed", "rejected": "failed", "ndnc": "failed",
}
RANK = {"queued": 0, "sending": 1, "sent": 2, "failed": 3, "delivered": 4}


def apply_status(db: Database, provider_message_id: str, raw_status: str, error: str = "") -> bool:
    """Idempotent: a callback can only move a delivery forward (sent → delivered/failed)."""
    status = STATUS_MAP.get((raw_status or "").strip().lower())
    if not provider_message_id or not status:
        return False
    matches = db.repo(DELIVERIES).scan([Filter("providerMessageId", "==", provider_message_id)], limit=2)
    if not matches:
        return False
    d = matches[0]
    if RANK.get(status, 0) <= RANK.get(d.get("status", "queued"), 0):
        return False
    patch = {"status": status, "providerStatus": raw_status[:40], "statusAt": now()}
    if error:
        patch["error"] = error[:300]
    db.repo(DELIVERIES).update(d["id"], patch)
    c = db.repo(CAMPAIGNS).get(d["campaignId"])
    if c and c.get("status") in ("completed", "failed"):
        db.repo(CAMPAIGNS).update(c["id"], {"counts": _refresh_counts(db, c["id"])})
    return True


def utc(dt: datetime | None) -> datetime | None:
    return dt.astimezone(UTC) if dt else None
