"""How much a shop may speak: commands counted, not bills. A bill is one of many things the voice does, and each
spoken command costs the same, so one number covers look-ups, bills, receipts and the rest.

Counted: a clip with words in it. Never counted: silence, room noise, a failed call, anything typed.
Paid plans: so many a month (models "voice"), then a refill. A price list without the number (every list before
2026-12) has no limit: nothing an existing shop uses is taken away. Trial and free: a small number a day.
Our own trouble (database down, migration 075 missing) never stops a shop.
"""
from __future__ import annotations

import datetime as _dt
import json
import logging
import math

from app.models import REFILLS, plan_limits

log = logging.getLogger(__name__)
PER_DAY = {"trial": 100, "free": 10}       # docs/PRICING-2026-12-23.md
_day: dict = {}                  # (business, day) -> spoken today; shortcut: this process only, as the daily cap before it


def _month() -> str:
    return (_dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(hours=5, minutes=30)).date().replace(day=1).isoformat()


def _answer(limit: int, used: int, refill: int, per: str = "month") -> dict:
    return {"limit": limit, "used": used, "refill": refill, "left": max(0, limit - used) + refill, "per": per}


def monthly(db, business_id) -> dict | None:
    """This month's {"limit", "used", "refill", "left", "per"}; None = no limit, or it could not be read."""
    from app.services import plans
    try:
        biz = (db.table("businesses").select("plan, price_version, addon_voice, addon_voice_expires_on")
               .eq("id", business_id).limit(1).execute().data or [{}])[0]
        limit = plan_limits(plans.plan_of(biz), biz.get("price_version")).get("voice")
        if limit is None:
            return None
        row = (db.table("usage").select("voice_count").eq("business_id", business_id)
               .eq("period_month", _month()).limit(1).execute().data or [{}])[0]
    except Exception:
        return None
    ends = str(biz.get("addon_voice_expires_on") or "9999")[:10]
    refill = int(biz.get("addon_voice") or 0) if ends >= _dt.date.today().isoformat() else 0
    return _answer(limit, int(row.get("voice_count") or 0), refill)


def daily(business_id, plan: str) -> dict:
    return _answer(PER_DAY[plan], _day.get((business_id, _dt.date.today()), 0), 0, "day")


def spoke(data) -> bool:
    """The AI heard words in this clip (the agent asks for {"heard": ...}, an older one for {"text": ...})."""
    from app.services import llm
    try:
        got = json.loads(llm.text_of(data) or "")
        got = got[0] if isinstance(got, list) else got
        return bool(str(got.get("heard") or got.get("text") or "").strip())
    except (ValueError, AttributeError, IndexError):
        return False


def spend(db, business_id, talk: dict) -> dict:
    """One command spoken: counted where this shop's number is kept. Gives the new numbers."""
    if talk["per"] == "day":
        today = _dt.date.today()
        for k in [k for k in list(_day) if k[1] != today]:
            _day.pop(k, None)
        _day[(business_id, today)] = used = _day.get((business_id, today), 0) + 1
        return _answer(talk["limit"], used, 0, "day")
    try:
        got = db.rpc("spend_voice", {"p_business_id": business_id, "p_limit": talk["limit"]}).execute().data
        got = (got[0] if isinstance(got, list) and got else got) or {}
        return _answer(talk["limit"], int(got["used"]), int(got.get("refill") or 0))
    except Exception as e:
        log.warning("voice count not kept (%s)", type(e).__name__)
        return talk


def notice(talk: dict) -> str | None:
    """What the owner is told, once at 80% and once when the month's own number is used up."""
    if talk["per"] != "month" or talk["used"] not in (math.ceil(talk["limit"] * 0.8), talk["limit"]):
        return None
    r = REFILLS["voice"]
    more = f"{r['label']} more cost Rs {r['price']} + GST: ASVA app, Setup, Your plan."
    if talk["used"] < talk["limit"]:
        return f"ASVA: {talk['used']:,} of this month's {talk['limit']:,} voice commands are used. {more}"
    if talk["refill"]:
        return (f"ASVA: this month's {talk['limit']:,} voice commands are used. "
                f"Your refill ({talk['refill']:,} left) is used from now.")
    return f"ASVA: this month's {talk['limit']:,} voice commands are used. Typing to Tally Voice still works. {more}"
