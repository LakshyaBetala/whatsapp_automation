"""Each shop's AI allowance: how many Gemini reads ASVA makes for it.

The allowance is one AI read per WhatsApp message in the shop's plan each month
(plan_limits(...)["messages"]): an AI read costs a fraction of a message, so the
allowance can never cost more than the messages already priced in. On top, one
customer gets at most PER_CUSTOMER_DAY reads a day, so a chatty or abusive
customer cannot burn the shop's month.

How it is used: the place that is about to call the AI for a shop wraps the call
in `with ai_budget.scope(business_id, client_id):`, and llm.generate asks
allow() before every call. Over the allowance, llm.generate returns None, which
every caller already handles the way it handles the AI being down: the owner
reads the message himself and ASVA never guesses.

Preset rules (reply_rules) answer the common replies before any of this runs.
"""
from __future__ import annotations

import contextvars
import logging
import math
from contextlib import contextmanager
from datetime import date
from typing import Optional

from app.db import get_client
from app.models import Plan, plan_limits

log = logging.getLogger(__name__)

PER_CUSTOMER_DAY = 10
MIN_READS = 300
VOICE_PER_CUSTOMER_DAY = 3
VOICE_MAX_BYTES = 200_000       # about a minute of a WhatsApp voice note (Opus)
_voice: dict = {}
_scope: contextvars.ContextVar = contextvars.ContextVar("ai_scope", default=None)
# shortcut: in-process per-customer counter, reset on restart; enough to stop a
# chatty customer within a day. Move to the database if the backend ever runs
# more than one process.
_per_customer: dict = {}


@contextmanager
def scope(business_id: Optional[str], client_id: Optional[str] = None):
    """Charge the AI calls made inside this block to this shop (and customer)."""
    token = _scope.set((business_id, client_id) if business_id else None)
    try:
        yield
    finally:
        _scope.reset(token)


def current() -> Optional[tuple]:
    return _scope.get()


def voice_ok(business_id: str, client_id: str, audio_b64: str) -> bool:
    """A voice note is read only if it is short and this customer has sent
    fewer than VOICE_PER_CUSTOMER_DAY today. Counts the ones it lets through."""
    if len(audio_b64 or "") * 3 // 4 > VOICE_MAX_BYTES:
        return False
    key = (business_id, client_id, date.today())
    if _voice.get(key, 0) >= VOICE_PER_CUSTOMER_DAY:
        return False
    _voice[key] = _voice.get(key, 0) + 1
    return True


def monthly_limit(biz: dict) -> int:
    from app.services import subscription as subs
    try:
        plan = Plan.pro if subs.free_pilot_active() else Plan(biz.get("plan") or "starter")
    except ValueError:
        plan = Plan.starter
    # an e-mail plan has 0 WhatsApp messages but still reads bills and speech
    return max(MIN_READS, int(plan_limits(plan, biz.get("price_version"))["messages"]))


async def allow(business_id: str, client_id: Optional[str] = None) -> bool:
    """Take one AI read for this shop, or say no. Never raises."""
    key = (business_id, client_id, date.today())
    if client_id and _per_customer.get(key, 0) >= PER_CUSTOMER_DAY:
        log.info("AI read refused: %s/%s had %d today", business_id, client_id, PER_CUSTOMER_DAY)
        return False
    db = get_client()
    if db is None:
        return True
    try:
        rows = (db.table("businesses").select("plan, price_version")
                .eq("id", business_id).limit(1).execute()).data or []
        limit = monthly_limit(rows[0] if rows else {})
        r = db.rpc("consume_ai_call", {"p_business_id": business_id,
                                       "p_limit": limit}).execute().data or {}
    except Exception:
        return True                     # before migration 067: meter nothing, break nothing
    count = int(r.get("count") or 0)
    if not r.get("allowed"):
        return False
    if client_id:
        _per_customer[key] = _per_customer.get(key, 0) + 1
    if count in (math.ceil(limit * 0.8), limit):
        await _tell_owner(business_id, count, limit)
    return True


async def _tell_owner(business_id: str, count: int, limit: int) -> None:
    from app.services import whatsapp
    if count >= limit:
        text = (f"ASVA has used all {limit:,} AI reads for this month. Customer replies still "
                f"reach you, but you read them yourself until the 1st, when it starts again.")
    else:
        text = (f"ASVA has used {count:,} of this month's {limit:,} AI reads. When they run out, "
                f"customer replies still reach you; you read them yourself until the 1st.")
    try:
        await whatsapp.notify_owner(business_id, text, template_name="ai_budget")
    except Exception:
        log.exception("AI budget notice failed")
