"""Morning pre-reminder checkpoint job.

Runs hourly (like the sweep). Each active business fires ONCE, at
(its reminder_hour - checkpoint_lead_hours), before the sweep sends. It computes
today's reminder candidates, stores them (app/services/checkpoint.py), and messages
the owner on the bot number so they can HOLD anyone who already paid. Owner-facing
only - customers are never touched here.

Option A: a HOLD skips today's reminder and nudges the owner to enter the receipt
in Tally. Nothing is marked paid and nothing is written to Tally.
"""
from __future__ import annotations

import logging
from datetime import date, datetime
from decimal import Decimal

from app.config import settings
from app.db import require_db
from app.models import Lang, MessageType, Plan, debtor_cap
from app.services import checkpoint, promises, reach, whatsapp
from app.services import subscription as subs
from app.services import license as lic
from app.services.templates import inr
from app.jobs.reminder_sweep import IST, _biz_hour

log = logging.getLogger(__name__)

MAX_LIST = 15   # keep the message readable; parties past this still get reminded


async def _due_parties(db, biz: dict, today: date) -> list[dict]:
    """Parties the sweep will remind today for this business, ranked as the sweep ranks them (biggest x oldest).
    Returns [{id, name, amount, days}]. Uses the sweep's own per-party decision (party_due: one driving bill)
    and the same skips: no number, off/excluded, a promise hold, the plan's debtor cap, the gap since the last
    reminder, pay-day timing, the weekly off day / holidays, stale Tally, and the daily cap. Only the send hour
    and the owner's own holds are not applied: this IS the list the owner holds from.
    20 Dec 2026: it said "I plan to remind" far more parties than were then sent."""
    from app.services import rhythm
    from app.services import tally_freshness as fresh
    from app.jobs.reminder_sweep import (_covered_parties, _daily_cap, _last_real_send, _party_priority,
                                         party_due, party_repeat_days)
    bid = biz["id"]
    if not biz.get("send_on_holidays"):
        off = biz.get("weekly_off_day")
        if off is not None and today.weekday() == int(off):
            return []
        if today.isoformat() in [str(d) for d in (biz.get("blackout_dates") or [])]:
            return []
    try:
        if bid in fresh.stale_ids(db, [bid]):
            return []                                  # the sweep holds a shop on stale Tally figures
    except Exception:
        log.debug("freshness check failed - checkpoint goes on", exc_info=True)
    bills = (db.table("bills")
             .select("id, outstanding, status, due_date, invoice_date, client_id, "
                     "clients(id, name, whatsapp_number, reminders_enabled, excluded, credit_days, "
                     "reminder_anchor, created_at)")
             .in_("status", ["pending", "partial", "overdue"])
             .eq("business_id", bid).execute()).data or []
    parties: dict = {}
    for b in bills:
        parties.setdefault(b["client_id"],
                           {"client": b.get("clients") or {}, "bills": []})["bills"].append(b)
    ordered = sorted(parties.items(), key=lambda kv: -_party_priority(kv[1]["bills"], today))
    dcap = debtor_cap(biz)
    covered = _covered_parties([((bid, cid), p) for cid, p in ordered], {bid: dcap})
    promised = (promises.held_now(db, [bid]).get(bid, set()) if settings.enable_promise_capture else set())
    pay_days = (rhythm.for_businesses(db, [bid], today) if settings.pay_day_timing else {})
    last_send = _last_real_send(db, [bid], today)
    cap = _daily_cap(biz, today)

    out: list[dict] = []
    for cid, p in ordered:
        c = p["client"]
        if (not c.get("reminders_enabled", True) or c.get("excluded")
                or not c.get("whatsapp_number") or cid in promised or (bid, cid) not in covered):
            continue
        due = await party_due(biz, c, p["bills"], today)
        if not due or not due["triggers"]:
            continue
        kinds = {k for _, _, k in due["triggers"]}
        if "escalate" in kinds:
            continue                                   # goes to the owner, not the customer
        if "overdue" in kinds:
            prev = last_send.get(cid)
            if prev is not None and (today - prev).days < party_repeat_days(biz, c.get("credit_days")):
                continue
        if cid in pay_days and rhythm.should_wait(pay_days[cid], today):
            continue
        out.append({"id": cid, "name": c.get("name") or "Customer",
                    "amount": float(due["total"]), "days": due["oldest_days"]})
        if cap > 0 and len(out) >= cap:
            break                                      # the rest carry to the next days, as the sweep drips them
    return out


AT_RISK_SHOWN = 3


def _at_risk_lines(db, business_id: str, today: date) -> list[str]:
    """Open promises due today or tomorrow from customers whose promises are
    usually broken: the calls worth making. Owner-only, never sent to a
    customer; empty (and silent) for the usual customer who keeps their word."""
    items = promises.at_risk(db, business_id, today)
    if not items:
        return []
    items.sort(key=lambda i: float(i.get("amount") or 0), reverse=True)
    names: dict = {}
    try:
        ids = sorted({i["client_id"] for i in items})
        names = {r["id"]: r.get("name") or "A customer" for r in (
            db.table("clients").select("id, name").in_("id", ids).execute()).data or []}
    except Exception:
        pass
    lines = ["Promises due that may not come (worth a call):"]
    for i in items[:AT_RISK_SHOWN]:
        when = "today" if i.get("promise_date") == today.isoformat() else "tomorrow"
        amt = f" {inr(i['amount'])}" if i.get("amount") else ""
        lines.append(f"- {names.get(i['client_id'], 'A customer')}{amt}, promised for {when} "
                     f"(kept {i['kept']} of {i['total']} before)")
    return lines


SILENT_DAYS, SILENT_SHOWN = 21, 3


def is_silent(sends: list, paid: bool, promised: bool) -> bool:
    """Messages are not working on this customer: 3+ reminders in the window, 2+ of them reached the phone
    (delivered or read), and no payment and no promise since. A call from the owner is the next step: the one
    escalation reminders alone can't do. sends: delivery statuses in the window. Pure; unit tested."""
    reached = sum(1 for s in sends if s in ("delivered", "read"))
    return len(sends) >= 3 and reached >= 2 and not paid and not promised


def _silent_lines(db, business_id: str, today: date) -> list[str]:
    """Owner-only: who ignores every reminder (is_silent), biggest first. Best-effort: any failure = no lines."""
    from datetime import timedelta
    since = (today - timedelta(days=SILENT_DAYS)).isoformat()
    try:
        rows = (db.table("messages").select("client_id, created_at, delivery_status")
                .eq("business_id", business_id).eq("type", MessageType.reminder.value)
                .neq("template_name", "cadence_marker")
                .in_("delivery_status", ["sent", "delivered", "read"]).gte("created_at", since).execute()).data or []
        sends: dict = {}
        for r in rows:
            if r.get("client_id"):
                sends.setdefault(r["client_id"], []).append(r)
        cands = [c for c, ss in sends.items() if len(ss) >= 3]
        if not cands:
            return []
        paid = {r["client_id"] for r in (db.table("tally_receipts").select("client_id")
                .eq("business_id", business_id).in_("client_id", cands).gte("receipt_date", since)
                .execute()).data or []}
        promised = {r["client_id"] for r in (db.table("payment_promises").select("client_id")
                    .eq("business_id", business_id).in_("client_id", cands).gte("created_at", since)
                    .execute()).data or []}
        silent = [c for c in cands if is_silent([s.get("delivery_status") or "" for s in sends[c]],
                                                c in paid, c in promised)]
        if not silent:
            return []
        names = {r["id"]: r.get("name") or "A customer" for r in (
            db.table("clients").select("id, name").in_("id", silent).execute()).data or []}
    except Exception:
        log.debug("silent-party lines failed for %s", business_id, exc_info=True)
        return []
    silent.sort(key=lambda c: -len(sends[c]))
    lines = ["Not answering any reminder (a call from you works better):"]
    for c in silent[:SILENT_SHOWN]:
        opened = sum(1 for s in sends[c] if s.get("delivery_status") == "read")
        lines.append(f"- {names.get(c, 'A customer')}: {len(sends[c])} reminders"
                     + (f", opened {opened}" if opened else "") + ", no reply or payment")
    return lines


def _unreachable_lines(db, business_id: str, today: date) -> list[str]:
    """Owner-only: who owes money and gets none of our reminders, biggest first. Best-effort: any failure = no lines."""
    try:
        bad = reach.bad_phones(db, business_id, today)
        if not bad:
            return []
        owed: dict = {}
        names: dict = {}
        for b in (db.table("bills").select("client_id, outstanding, clients(name, whatsapp_number, excluded)")
                  .eq("business_id", business_id).in_("status", ["pending", "partial", "overdue"])
                  .execute()).data or []:
            c = b.get("clients") or {}
            if reach.key(c.get("whatsapp_number")) in bad and not c.get("excluded"):
                owed[b["client_id"]] = owed.get(b["client_id"], 0) + float(b.get("outstanding") or 0)
                names[b["client_id"]] = c.get("name") or "A customer"
    except Exception:
        log.debug("unreachable-party lines failed for %s", business_id, exc_info=True)
        return []
    top = sorted((c for c in owed if owed[c] > 0), key=lambda c: -owed[c])
    if not top:
        return []
    lines = ["Reminders are not reaching these numbers. Please check the number in Tally, or call:"]
    lines += [f"- {names[c]}: {inr(owed[c])}" for c in top[:SILENT_SHOWN]]
    return lines + ([f"...and {len(top) - SILENT_SHOWN} more, in Today on your phone."] if len(top) > SILENT_SHOWN else [])


def _message(items: list[dict], risky: list[str] | None = None) -> str:
    shown = items[:MAX_LIST]
    total = sum(i["amount"] for i in items)
    lines = [f"Good morning. Today I plan to remind these {len(items)} parties ({inr(total)}):", ""]
    for i, it in enumerate(shown, 1):
        lines.append(f"{i}. {it['name']}  {inr(it['amount'])}  {it['days']} days")
    if len(items) > MAX_LIST:
        lines.append(f"...and {len(items) - MAX_LIST} more.")
    lines += [
        "",
        "Already been paid by any? Reply:  PAID 1   (or  PAID <name>)",
        "I will hold that reminder and remind you to enter it in Tally.",
        "Reply OK to send all, or HOLD to pause today.",
    ]
    if risky:
        lines += [""] + risky
    return "\n".join(lines)


BIZ_COLS = ("id, business_name, whatsapp_number, plan, price_version, reminders_enabled, "
            "reminder_cadence, reminder_hour, overdue_repeat_days, "
            "overdue_max_repeats, plan_expires_on, checkpoint_date, last_seen, "
            "weekly_off_day, send_on_holidays, blackout_dates, created_at")


async def run() -> None:
    """Hourly. Each business previews once, at reminder_hour - checkpoint_lead_hours."""
    if not settings.enable_reminder_checkpoint:
        return
    db = require_db()
    now = datetime.now(IST)
    today = now.date()

    biz_rows = (db.table("businesses")
                .select(BIZ_COLS)
                .eq("reminders_enabled", True).execute()).data or []

    for biz in biz_rows:
        try:
            if subs.effective_status(biz.get("plan_expires_on")) == "suspended":
                continue
            # Dormant shop: no morning checkpoint either, until ASVA is reopened.
            if lic.is_dormant(biz):
                continue
            cp_hour = max(0, _biz_hour(biz) - max(1, settings.checkpoint_lead_hours))
            # Fire at the checkpoint hour OR LATER (up to +6h), not only at the
            # exact hour - so if the bot WhatsApp was down at that minute, a later
            # hourly run still delivers the morning agenda (catch-up). Beyond the
            # window we skip: a "morning" agenda at night is noise.
            if now.hour < cp_hour or now.hour > cp_hour + 6:
                continue
            if str(biz.get("checkpoint_date") or "")[:10] == today.isoformat():
                continue   # already previewed today

            items = await _due_parties(db, biz, today)
            if checkpoint.in_app(biz["id"]):
                if checkpoint.get_today(db, biz["id"]) is None:      # opened meanwhile: keep the owner's ticks
                    checkpoint.set_today(db, biz["id"], items)
                continue
            risky = _at_risk_lines(db, biz["id"], today)
            silent = _silent_lines(db, biz["id"], today)
            for more in (silent, _unreachable_lines(db, biz["id"], today)):
                risky = risky + ([""] if risky and more else []) + more
            if not (items or risky) or not biz.get("whatsapp_number"):
                checkpoint.set_today(db, biz["id"], items)   # nothing to send -> done for today
                continue
            text = (_message(items, risky) if items
                    else "\n".join(["Good morning."] + risky))   # no reminders today, just the calls

            res = await whatsapp.send_template(
                business_id=biz["id"],
                to_number=biz["whatsapp_number"],
                campaign_name="checkpoint",
                template_params=[biz.get("business_name", ""), ""],
                business_name=biz.get("business_name", ""),
                plan=Plan(biz["plan"]),
                message_type=MessageType.owner_alert,
                language=Lang.hi,
                message_text=text,
                channel="platform",     # owner-facing -> bot number, never queued
            )
            # Mark done ONLY if it actually went. A failed send (bot down) stays
            # un-marked, so the next hourly run retries it - the fix for "if the
            # bot was off at that time, the agenda never comes".
            if res and res.get("sent"):
                checkpoint.set_today(db, biz["id"], items)
                log.info("Checkpoint -> owner of %s (%d parties)", biz["id"], len(items))
            else:
                log.warning("Checkpoint for %s not sent (bot down?) - will retry next hour", biz["id"])
        except Exception:
            log.exception("Checkpoint failed for business %s - continuing", biz.get("id"))
