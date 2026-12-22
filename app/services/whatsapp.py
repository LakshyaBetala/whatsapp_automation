"""Central WhatsApp send service - using the OpenWA Node microservice.

The OpenWA service URL comes from settings (OPENWA_URL env var) so the
backend can run on Railway while the WA service runs elsewhere.
"""
from __future__ import annotations

import base64
import logging
import math
import uuid
from datetime import date, timedelta
from typing import Optional

import httpx

from app.config import settings
from app.db import require_db
from app.services import cloud_api
from app.models import (ADDON_MESSAGES, ADDON_PRICE, OWNER_MESSAGE_TYPES, PLAN_LIMITS,
                        TRIAL_MESSAGE_CAP, Lang, MessageType, Plan, messages_included, plan_limits)

log = logging.getLogger(__name__)


async def _check_usage_and_increment(business_id: str, plan: Plan,
                                     limit: Optional[int] = None) -> dict:
    """Atomically take one message from the month's allowance, then from add-ons.

    Returns {"allowed", "count", "source": plan|addon|none}. consume_message_quota
    (migration 066) spends add-on messages under the same row lock; before that
    migration exists this falls back to increment_usage_if_allowed (no add-ons)."""
    db = require_db()
    limit = PLAN_LIMITS[plan]["messages"] if limit is None else limit
    args = {"p_business_id": business_id, "p_limit": limit}
    try:
        result = db.rpc("consume_message_quota", args).execute()
    except Exception:
        result = db.rpc("increment_usage_if_allowed", args).execute()

    data = result.data
    if isinstance(data, list):
        data = data[0] if data else {}
    if not data:
        log.error("usage check returned no data for %s", business_id)
        return {"allowed": False, "source": "none"}
    data = dict(data)
    data.setdefault("source", "plan" if data.get("allowed") else "none")
    return data


def _quota_row(db, business_id: str) -> dict:
    """The fields the send gate needs. price_version arrives with migration 066;
    without it the shop reads as the monthly price list, i.e. unchanged."""
    for cols in ("plan_expires_on, subscription_status, price_version",
                 "plan_expires_on, subscription_status"):
        try:
            rows = (db.table("businesses").select(cols).eq("id", business_id)
                    .limit(1).execute()).data
            return rows[0] if rows else {}
        except Exception:
            continue
    return {}


def _trial_limit(db, business_id: str, biz: dict) -> int:
    """A yearly-list trial gets TRIAL_MESSAGE_CAP messages in total. The usage
    counter is monthly, so a trial that began last month counts last month too.
    shortcut: assumes the default trial length; an ops-extended trial is still
    capped per two months, so revisit if long trials become common."""
    try:
        start = (date.fromisoformat(str(biz.get("plan_expires_on"))[:10])
                 - timedelta(days=settings.trial_days))
    except (TypeError, ValueError):
        return TRIAL_MESSAGE_CAP
    month = date.today().replace(day=1)
    if start >= month:
        return TRIAL_MESSAGE_CAP
    prev = (month - timedelta(days=1)).replace(day=1)
    try:
        rows = (db.table("usage").select("message_count").eq("business_id", business_id)
                .eq("period_month", prev.isoformat()).limit(1).execute()).data or []
    except Exception:
        rows = []
    used = int(rows[0].get("message_count") or 0) if rows else 0
    return max(0, TRIAL_MESSAGE_CAP - used)


async def _maybe_quota_alert(business_id: str, quota: dict, limit: int,
                             price_version: Optional[str]) -> None:
    """Tell a yearly-list owner once at 80% and once at 100% of the month's
    messages. The counter moves by one under a row lock, so each mark is hit once."""
    if not messages_included(price_version) or quota.get("source") != "plan" or limit <= 0:
        return
    count = int(quota.get("count") or 0)
    if count not in (math.ceil(limit * 0.8), limit):
        return
    extra = f"{ADDON_MESSAGES:,} extra messages cost Rs {ADDON_PRICE} + GST."
    team = "".join(ch for ch in (settings.product_team_number or "") if ch.isdigit())
    ask = f"\nMessage us to add them: https://wa.me/{team}" if team else "\nMessage us to add them."
    if count >= limit:
        text = (f"ASVA: all {limit:,} WhatsApp messages for this month are used, so reminders "
                f"pause until the 1st unless you add more. {extra}{ask}")
    else:
        text = (f"ASVA: {count:,} of your {limit:,} WhatsApp messages this month are used. "
                f"{extra}{ask}")
    try:
        await notify_owner(business_id, text, template_name="quota_alert")
    except Exception:
        log.exception("quota alert failed for %s", business_id)



def wa_auth_headers() -> dict | None:
    """Auth header for wa_service's own HTTP API, or None when unconfigured.

    Every wa_service route can send WhatsApp as that number, log the session out
    or hand out a pairing QR, so the internet-reachable bot host requires this.
    A shop's local wa_service leaves WA_API_KEY empty and is unaffected."""
    key = (settings.wa_api_key or "").strip()
    return {"x-asva-key": key} if key else None


async def send_message(
    *,
    business_id: str,
    to_number: str,
    message_text: str,
    plan: Plan = Plan.starter,
    message_type: MessageType = MessageType.invoice,
    reminder_day: Optional[int] = None,
    client_id: Optional[str] = None,
    bill_id: Optional[str] = None,
    language: Lang = Lang.hi,
    pdf_base64: Optional[str] = None,
    pdf_filename: Optional[str] = None,
    image_base64: Optional[str] = None,
    image_filename: Optional[str] = None,
    image_media_type: Optional[str] = None,
    template_name: str = "openwa_custom",
    channel: str = "shop",
    priority: bool = False,
    cloud_template: Optional[tuple[str, list[str]]] = None,
    metered: bool = False,
    options: Optional[list[str]] = None,
) -> dict:
    """Send a WhatsApp message via OpenWA, or via Meta's Cloud API for a shop
    connected through Embedded Signup (``cloud_template`` = (name, fields); see
    services/cloud_api.py).

    channel: "shop" = the business's own number (customer-facing);
    "platform" = our company number (owner-facing: digest/alerts) -
    falls back to the shop session when PLATFORM_WA_URL is not set.

    Handles:
      1. Subscription gate (suspended businesses: only owner alerts)
      2. Atomic plan-limit check (Postgres ``FOR UPDATE``)
      3. OpenWA HTTP call
      4. ``messages`` table insert (audit)
    """
    db = require_db()

    # ── 0. Subscription gate - the server-side "license check" ────────
    from app.services import subscription as subs
    biz = _quota_row(db, business_id)
    if biz:
        # live_status = 'active' for everyone during the free pilot, so nobody is
        # suspended while the pilot runs.
        status = subs.live_status(biz.get("plan_expires_on"))
        if status == "suspended" and message_type != MessageType.owner_alert:
            log.warning("Business %s suspended - send blocked", business_id)
            db.table("messages").insert({
                "business_id": business_id,
                "client_id": client_id,
                "bill_id": bill_id,
                "type": message_type.value,
                "reminder_day": reminder_day,
                "template_name": template_name,
                "language": language.value,
                "delivery_status": "suspended",
                "cost": 0,
            }).execute()
            return {"sent": False, "reason": "subscription_suspended"}

    # ── 1. Atomic allowance check (customer-facing sends only) ────────
    # Owner messages come from ASVA's number and never use the shop's allowance.
    # During the free pilot every business gets Pro-tier limits.
    # metered=True: a reply that is normally free (e.g. "order noted" past the
    # month's included replies) takes from the shop's allowance like a reminder.
    if message_type in OWNER_MESSAGE_TYPES and not metered:
        quota = {"allowed": True, "source": "owner"}
        limit = 0
    else:
        version = biz.get("price_version") if biz else None
        plan_for_limit = Plan.pro if subs.free_pilot_active() else plan
        limit = int(plan_limits(plan_for_limit, version)["messages"])
        if messages_included(version) and (biz or {}).get("subscription_status") == "trial":
            limit = _trial_limit(db, business_id, biz)
        quota = await _check_usage_and_increment(business_id, plan_for_limit, limit)
        if quota.get("allowed"):
            await _maybe_quota_alert(business_id, quota, limit, version)
    if not quota.get("allowed") and limit == 0 and quota.get("source") != "owner":
        # Lite by e-mail (price list 2026-12b): the same words, with the bill attached, go by mail.
        from app.services import mailer
        return await mailer.send_instead(db, business_id, client_id, message_text, pdf_base64, pdf_filename)
    if not quota.get("allowed"):
        log.warning("Plan limit reached for business %s - skipping send", business_id)
        db.table("messages").insert({
            "business_id": business_id,
            "client_id": client_id,
            "bill_id": bill_id,
            "type": message_type.value,
            "reminder_day": reminder_day,
            "template_name": template_name,
            "language": language.value,
            "delivery_status": "limit_reached",
            "cost": 0,
        }).execute()
        return {"sent": False, "reason": "limit_reached"}

    # ── 1b. Shops on Meta's Cloud API ─────────────────────────────────
    # Their number is off Baileys, so customer sends go through Meta: the
    # approved utility template when the caller has one, else plain text, which
    # Meta only delivers within 24 hours of the customer's last message.
    if settings.meta_signup_enabled and channel == "shop":
        account = cloud_api.account_for(db, business_id)
        if account:
            # options: choices the customer can tap (official API only; every
            # other transport sends message_text, which already numbers them).
            wamid, fail_reason = await cloud_api.send(account, to_number, cloud_template,
                                                      text=message_text, options=options)
            status = "sent" if wamid else "failed"
            row = db.table("messages").insert({
                "business_id": business_id,
                "client_id": client_id,
                "bill_id": bill_id,
                "type": message_type.value,
                "reminder_day": reminder_day,
                "template_name": cloud_template[0] if cloud_template else template_name,
                "language": language.value,
                "aisensy_message_id": wamid,   # status webhooks find the row by this
                "delivery_status": status,
                "cost": 0,
            }).execute()
            return {"sent": bool(wamid), "message_id": wamid, "delivery_status": status,
                    "reason": fail_reason, "db_id": row.data[0]["id"] if row.data else None}

    # ── 2. OpenWA API call ───────────────────────────────────────────
    payload = {
        "phone": to_number,
        "message": message_text,
        # Lets wa_service refuse a duplicate if this exact send is retried.
        "client_msg_id": str(uuid.uuid4()),
    }
    if pdf_base64:
        payload["pdf_base64"] = pdf_base64
        payload["pdf_name"] = pdf_filename or "invoice.pdf"
    elif image_base64:
        payload["media_base64"] = image_base64
        payload["media_type"] = image_media_type or "image/png"
        payload["media_name"] = image_filename or "image.png"

    # ── 2a. Bot deployment: queue customer-facing sends for the SHOP number ─
    # A party must only ever hear from the SMB owner's own number. The bot
    # laptop cannot reach the shop laptop's WhatsApp (they share only
    # Supabase), so the fully-built payload goes into wa_outbox; the shop
    # deployment's outbox job delivers it from the shop number within ~1 min.
    # Owner-facing sends (channel="platform") skip this and go out directly.
    if settings.send_via_outbox and channel == "shop":
        msg_row = (
            db.table("messages")
            .insert({
                "business_id": business_id,
                "client_id": client_id,
                "bill_id": bill_id,
                "type": message_type.value,
                "reminder_day": reminder_day,
                "template_name": template_name,
                "language": language.value,
                "delivery_status": "queued",
                "cost": 0,
            })
            .execute()
        )
        db_id = msg_row.data[0]["id"] if msg_row.data else None
        outbox_row = {
            "business_id": business_id,
            "message_db_id": db_id,
            "payload": payload,
        }
        if priority:
            # Owner-initiated (Send Now) or a fresh bill: deliver even after hours.
            outbox_row["priority"] = True
        db.table("wa_outbox").insert(outbox_row).execute()
        log.info("Queued WhatsApp send to %s via wa_outbox (shop number delivers)", to_number)
        return {
            "sent": False,
            "queued": True,
            "message_id": None,
            "delivery_status": "queued",
            "reason": None,
            "db_id": db_id,
        }

    openwa_message_id = None
    delivery_status = "sent"
    fail_reason: Optional[str] = None

    base_url = settings.openwa_url
    if channel == "platform" and settings.platform_wa_url:
        base_url = settings.platform_wa_url

    wa_headers = wa_auth_headers()

    try:
        async with httpx.AsyncClient(timeout=30) as http:
            resp = await http.post(f"{base_url}/api/wa/send", json=payload,
                                   headers=wa_headers)
            resp.raise_for_status()
            resp_data = resp.json()
            if not resp_data.get("success", True):
                raise RuntimeError(resp_data.get("error", "wa_service reported failure"))
            openwa_message_id = resp_data.get("messageId", "openwa-sent")
            log.info("WhatsApp sent to %s via OpenWA", to_number)
    except Exception as exc:
        delivery_status = "failed"
        # Classify WHY so the bot can tell the owner something actionable
        # instead of a silent/anonymous failure.
        err = str(exc).lower()
        if isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout)):
            fail_reason = "wa_service_down"      # Node service not running
        elif "503" in err or "not ready" in err:
            fail_reason = "wa_not_connected"     # service up, QR not scanned / WA disconnected
        elif "not_on_whatsapp" in err:
            fail_reason = "not_on_whatsapp"      # number has no WhatsApp account
        else:
            fail_reason = "send_failed"
        # Known states already have their own alert (bot_wa_down / wa_down) or are
        # the customer's fact; logging them as errors made errorlog raise one
        # app_error per send (41 in two weeks for one unlinked bot).
        (log.error if fail_reason == "send_failed" else log.warning)(
            "OpenWA send failed for %s (%s): %s", to_number, fail_reason, exc)

    # ── 3. Log to messages table ──────────────────────────────────────
    msg_row = (
        db.table("messages")
        .insert({
            "business_id": business_id,
            "client_id": client_id,
            "bill_id": bill_id,
            "type": message_type.value,
            "reminder_day": reminder_day,
            "template_name": template_name,
            "language": language.value,
            "aisensy_message_id": openwa_message_id, # Re-using this column for message ID
            "delivery_status": delivery_status,
            "cost": 0, # OpenWA is free!
        })
        .execute()
    )

    return {
        "sent": delivery_status == "sent",
        "message_id": openwa_message_id,
        "delivery_status": delivery_status,
        "reason": fail_reason,
        "db_id": msg_row.data[0]["id"] if msg_row.data else None,
    }

async def send_template(
    *,
    business_id: str,
    to_number: str,
    campaign_name: str,
    template_params: list[str],
    business_name: str = "",
    plan: Plan = Plan.starter,
    message_type: MessageType = MessageType.invoice,
    reminder_day: Optional[int] = None,
    client_id: Optional[str] = None,
    bill_id: Optional[str] = None,
    language: Lang = Lang.hi,
    media_url: Optional[str] = None,
    media_filename: Optional[str] = None,
    message_text: Optional[str] = None,
    image_base64: Optional[str] = None,
    image_filename: Optional[str] = None,
    channel: str = "shop",
    priority: bool = False,
    cloud_template: Optional[tuple[str, list[str]]] = None,
) -> dict:
    """Template-shaped send used by jobs and routers.

    Callers render the message body locally via ``templates.render`` and pass
    it as ``message_text``; ``campaign_name``/``template_params`` are kept for
    the audit trail (and for a future BSP that sends by template name).
    If ``media_url`` points at a PDF, it is downloaded and attached; on any
    download failure the URL is appended to the text instead so the message
    still goes out.
    """
    text = message_text or "\n".join(str(p) for p in template_params)

    pdf_base64: Optional[str] = None
    if media_url:
        try:
            async with httpx.AsyncClient(timeout=30) as http:
                resp = await http.get(media_url)
                resp.raise_for_status()
                pdf_base64 = base64.b64encode(resp.content).decode("ascii")
        except Exception as exc:
            log.warning("Could not fetch media %s (%s) - sending link instead", media_url, exc)
            if media_url not in text:
                text = f"{text}\n{media_url}"

    return await send_message(
        business_id=business_id,
        to_number=to_number,
        message_text=text,
        plan=plan,
        message_type=message_type,
        reminder_day=reminder_day,
        client_id=client_id,
        bill_id=bill_id,
        language=language,
        pdf_base64=pdf_base64,
        pdf_filename=media_filename,
        image_base64=image_base64,
        image_filename=image_filename,
        template_name=campaign_name,
        channel=channel,
        priority=priority,
        cloud_template=cloud_template,
    )


async def notify_owner(business_id: str, alert_text: str, *,
                       template_name: str = "openwa_custom",
                       client_id: Optional[str] = None) -> dict:
    """Send a short alert to the business owner's personal WhatsApp.

    `template_name` names the kind of notice in the messages log, which is how
    callers that must not repeat themselves (e.g. the WhatsApp-disconnected
    notice) see whether this owner has already been told."""
    db = require_db()
    biz = (
        db.table("businesses")
        .select("whatsapp_number, plan")
        .eq("id", business_id)
        .single()
        .execute()
    )
    if not biz.data:
        log.error("Business %s not found for owner notification", business_id)
        return {"sent": False, "reason": "business_not_found"}

    return await send_message(
        business_id=business_id,
        to_number=biz.data["whatsapp_number"],
        message_text=alert_text,
        plan=Plan(biz.data["plan"]),
        message_type=MessageType.owner_alert,
        language=Lang.hi,
        template_name=template_name,
        client_id=client_id,   # which party this notice was about (dedup lookups)
        channel="platform",  # owner-facing → company number when configured
    )
