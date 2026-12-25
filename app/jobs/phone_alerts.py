"""The day on the phone: the owner's morning list and evening result, the salesman's stops. Hourly; one of each a day.

Nothing to say = no alert: a phone that buzzes for nothing gets its alerts switched off."""
from __future__ import annotations

import logging
from datetime import datetime

from app.config import settings
from app.db import require_db
from app.jobs.reminder_sweep import IST, _biz_hour
from app.services import checkpoint, followup, team
from app.services import license as lic
from app.services import push
from app.services import subscription as subs
from app.services.templates import inr

log = logging.getLogger(__name__)
EVENING, NIGHT = 20, 22          # the app's own day result opens at 8 pm; after 10 pm nobody is rung
SALES_FROM, SALES_TO = 9, 12


def _n(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def morning(plan: list, calls: int, hour: int) -> tuple[str, str] | None:
    """The owner's morning words from today's list and how many customers need a call. Pure."""
    call = f"{_n(calls, 'customer needs', 'customers need')} a call from you." if calls else ""
    if plan:
        at = f"{hour % 12 or 12} {'am' if hour < 12 else 'pm'}"
        total = inr(sum(float(i.get("amount") or 0) for i in plan))
        return (f"Remind {_n(len(plan), 'party', 'parties')} for {total}",
                f"Goes at {at} by itself. Untick anyone who has paid. {call}".strip())
    return (call[:-1], "Reminders are not working on them.") if calls else None


def evening(received: float, reminders: int, promised: int) -> tuple[str, str] | None:
    """The owner's evening words. Pure."""
    if not (received or reminders or promised):
        return None
    return (f"{inr(received)} received today",
            f"{_n(reminders, 'reminder', 'reminders')} sent, {_n(promised, 'promise', 'promises')} to pay.")


def _owed(db, business_id: str) -> dict:
    out: dict = {}
    for b in followup.paged(lambda: db.table("bills").select("client_id, outstanding, clients(excluded)")
                            .eq("business_id", business_id).in_("status", ["pending", "partial", "overdue"]).order("id")):
        if b.get("client_id") and not (b.get("clients") or {}).get("excluded"):
            out[b["client_id"]] = out.get(b["client_id"], 0) + float(b.get("outstanding") or 0)
    return out


async def _owner(db, biz: dict, now: datetime) -> tuple[str, tuple[str, str]] | None:
    today, at = now.date(), _biz_hour(biz)
    if EVENING <= now.hour < NIGHT:
        from app.services import bot, promises
        got = followup.paged(lambda: db.table("tally_receipts").select("amount").eq("business_id", biz["id"])
                             .eq("receipt_date", today.isoformat()).order("id"))
        sent, _, _ = bot.sent_today(db, biz["id"])
        said = [p for p in promises.open_for_business(db, biz["id"]) if (p.get("kind") or "promise") == "promise"
                and datetime.fromisoformat(str(p["created_at"]).replace("Z", "+00:00")).astimezone(IST).date() == today]
        words = evening(sum(float(r.get("amount") or 0) for r in got), sum(sent.values()), len(said))
        return ("evening", words) if words else None
    if max(0, at - max(1, settings.checkpoint_lead_hours)) <= now.hour < max(at, 8) + 1 and now.hour >= 7:
        cp = checkpoint.get_today(db, biz["id"])
        if cp is None:
            return None                                    # the list is not made yet: the next hour
        held = set(cp.get("held") or [])
        plan = [i for i in cp.get("items") or [] if i.get("id") not in held] if now.hour < at else []
        words = morning(plan, len(followup.calls(db, biz["id"], today, _owed(db, biz["id"]))), at)
        return ("morning", words) if words else None
    return None


async def run() -> None:
    db = require_db()
    now = datetime.now(IST)
    try:
        rows = followup.paged(lambda: db.table("push_subs").select("*").order("endpoint"))
    except Exception:
        log.debug("push_subs not there yet (migration 079)")
        return
    shops: dict = {}
    for r in rows:
        shops.setdefault(r["business_id"], []).append(r)
    for bid, phones in shops.items():
        try:
            biz = ((db.table("businesses").select("*").eq("id", bid).limit(1).execute()).data or [None])[0]
            if not biz or lic.is_dormant(biz) or subs.effective_status(biz.get("plan_expires_on")) == "suspended":
                continue
            mine = [p for p in phones if not p.get("salesman_id")]
            got = await _owner(db, biz, now) if mine else None
            if got:
                for p in mine:
                    await push.ring(db, p, got[0], now.date(), *got[1], "/m")
            if SALES_FROM <= now.hour < SALES_TO:
                men = {s["id"]: s for s in team.salesmen(db, bid)}
                for p in phones:
                    s = men.get(p.get("salesman_id"))
                    if not s:
                        continue
                    ag = team.agenda(db, bid, s["id"], team.parties_for(db, bid, s["id"]))
                    n = len([a for a in ag if a["day"] <= now.date().isoformat() and (team.can(s)["dues"] or a["why"] == "plan")])
                    if n:
                        await push.ring(db, p, "morning", now.date(), f"{_n(n, 'stop', 'stops')} on your route today",
                                        "Open ASVA Sales and turn on duty to start.", f"/s/{s['token']}")
        except Exception:
            log.exception("phone alerts failed for %s - continuing", bid)
