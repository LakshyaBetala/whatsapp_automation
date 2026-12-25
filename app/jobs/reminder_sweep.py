"""Reminder sweep - the collection cadence engine. Runs at 10 AM IST daily.

Cadence (per business, configurable via businesses.reminder_cadence):

  Regular trade (client credit_days <= 30):
      invoice day +3, +7, +15, +21, +30 - gentle "please pay" nudges
      (points past the due date automatically use the overdue tone)
  Credit-terms clients (credit_days > 30, e.g. 45/60/90-day companies):
      one courtesy heads-up 3 days BEFORE due - no early nagging
  Everyone, once past due:
      overdue message every `overdue_repeat_days` (default 7),
      `overdue_max_repeats` times (default 3)
  Finally:
      one escalation to the OWNER - "call them yourself"

Every message carries the UPI link + QR image when the business has a
upi_vpa. Dedup is per (bill, cadence-day) via the messages table, so a
bill never gets the same reminder twice. Skip checks run cheapest-first.
"""
from __future__ import annotations

import asyncio
import logging
import random
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from app.config import settings
from app.db import require_db
from app.models import PLAN_LIMITS, Lang, MessageType, Plan, debtor_cap
from app.services import checkpoint, promises, reach, receipts_queue, rhythm, whatsapp
from app.services.templates import inr

log = logging.getLogger(__name__)

IST = timezone(timedelta(hours=5, minutes=30))

DEFAULT_CADENCE = [3, 7, 15, 21, 30]


def _daily_cap(biz: dict, today: date) -> int:
    """How many reminders this business may send today. Plan-based (PLAN_LIMITS),
    warmed up over the first ~7 days of a new shop so a fresh WhatsApp number is
    never blasted (a top ban signal). Falls back to the global setting if the plan
    is unknown."""
    try:
        base = PLAN_LIMITS[Plan(biz.get("plan") or "starter")].get("daily_cap") \
            or settings.daily_reminder_cap
    except (KeyError, ValueError):
        base = settings.daily_reminder_cap
    try:
        created = date.fromisoformat(str(biz.get("created_at"))[:10])
        age = (today - created).days
    except (TypeError, ValueError):
        age = 999
    if age < 7:                       # warm-up ramp: 20, 40, 60 ... capped at base
        return max(1, min(base, 20 + 20 * age))
    return base


def _parties_sent_today(db, biz_ids: list, today: date) -> dict:
    """How many DISTINCT parties each business has already been sent a reminder
    today (counted from the cadence markers). This seeds the daily drip cap so the
    hourly sweep spends ONE daily budget across the whole day - not a fresh budget
    every hour. Without this seed, already-sent parties simply drop out of
    contention (via _already_sent) and each hourly run sends the NEXT `cap`
    parties, draining a 200-party backlog in a few hours instead of over days.
    Best-effort: any failure returns {} and the cap degrades to per-run counting."""
    if not biz_ids:
        return {}
    start = datetime.combine(today, time(0, 0), IST).astimezone(timezone.utc).isoformat()
    try:
        rows = (db.table("messages")
                .select("business_id, client_id")
                .eq("type", MessageType.reminder.value)
                .eq("template_name", "cadence_marker")
                .neq("delivery_status", "failed")      # never went out: it spends none of the day's budget
                .gte("created_at", start)
                .in_("business_id", list(biz_ids))
                .execute()).data or []
    except Exception:
        log.debug("parties-sent-today seed failed - cap falls back to per-run", exc_info=True)
        return {}
    seen: dict = {}
    for r in rows:
        bid, cid = r.get("business_id"), r.get("client_id")
        if bid and cid:
            seen.setdefault(bid, set()).add(cid)
    return {bid: len(cids) for bid, cids in seen.items()}


def _marker_row(biz_id: str, client_id: str, bill_id: str, day: int, *,
                parent_id: str | None, queued: bool) -> dict:
    """One cadence marker. A queued real message makes a 'queued' marker that
    points at it; markers.settle() flips it to 'sent' on delivery or deletes it
    on expiry, so a reminder that never went out is retried."""
    row = {
        "business_id": biz_id, "client_id": client_id, "bill_id": bill_id,
        "type": MessageType.reminder.value, "reminder_day": day,
        "template_name": "cadence_marker", "language": "hi",
        "delivery_status": "queued" if queued else "sent", "cost": 0,
    }
    if parent_id and queued:
        row["parent_message_id"] = parent_id
    return row


def _covered_parties(ordered: list, caps: dict) -> set:
    """The plan's debtor cap: per business, the first `cap` parties of the
    priority order (biggest x oldest first). Parties beyond the cap are not
    messaged; the owner is told in the digest (license.debtor_cap_notice).
    cap <= 0 means no cap."""
    seen: dict = {}
    covered = set()
    for (biz_id, client_id), _p in ordered:
        n = seen.get(biz_id, 0)
        cap = caps.get(biz_id, 0)
        if cap <= 0 or n < cap:
            covered.add((biz_id, client_id))
        seen[biz_id] = n + 1
    return covered


def _party_priority(bills: list, today: date) -> float:
    """Urgency score for the drip queue: outstanding x (days since oldest bill).
    Bigger, older debts get today's limited send slots first; the rest carry to
    the next sweep - deterministic, fair, no party starved."""
    total = 0.0
    oldest = 0
    for b in bills:
        try:
            total += float(b.get("outstanding") or 0)
        except (TypeError, ValueError):
            pass
        try:
            inv = date.fromisoformat(str(b["invoice_date"]))
            oldest = max(oldest, (today - inv).days)
        except (TypeError, ValueError):
            pass
    return total * (oldest + 1)

# Reminder "style" → base cadence (authored for a 30-day term; cadence_points
# scales it to each party's real credit period). The dashboard writes the
# chosen style's cadence into businesses.reminder_cadence, and the style name
# into businesses.reminder_style (which picks the message tone).
STYLE_CADENCE = {
    "gentle": [7, 15, 30],
    "standard": [3, 7, 15, 21, 30],
    # Capped at 6 touches (was 7): protects margin + avoids over-messaging a
    # customer, while still hitting earlier and more often than standard.
    "firm": [2, 7, 15, 22, 30, 45],
}

_KIND_RANK = {"nudge": 0, "predue": 1, "overdue": 2, "escalate": 3}


def _today_ist() -> date:
    return datetime.now(IST).date()


def _biz_hour(b: dict) -> int:
    """The hour (0-23) this business's first reminders go: its earliest batch, as the sweep sends them. The morning
    list must be out before that, or the owner could not untick anyone. Default 11."""
    from app.services.batches import batch_hour, get_batches
    return min(batch_hour(b, x) for x in get_batches(b))


CADENCE_BASE_DAYS = 30  # the cadence numbers are authored for a 30-day term

# The overdue track keeps repeating until the party PAYS or this many days
# after the track starts (due date, or the day the owner selected the party) -
# whichever comes first. Then one final "call them yourself" owner escalation.
OVERDUE_WINDOW_DAYS = 300

# Past this many days after the due date, reminders have had their run and
# the debt needs a different instrument, not another WhatsApp message. The
# party page and the dashboard say so and offer the legal route; the cadence
# itself stops at OVERDUE_WINDOW_DAYS, so the two line up by construction.
LEGAL_ESCALATION_DAYS = 300


def needs_legal_escalation(due_date: date | None, today: date | None = None) -> bool:
    """Has this bill run past every reminder ASVA will ever send?

    Measured from the DUE date, never the invoice date: a 60-day party is not
    one day late on the day you invoice them. Unknown due date -> False,
    because this flag puts "escalation required" in front of the owner and
    must only ever fire on a date we actually read."""
    if due_date is None:
        return False
    return ((today or _today_ist()) - due_date).days > LEGAL_ESCALATION_DAYS


def party_repeat_days(biz: dict, credit_days: int | None) -> int:
    """How many days apart this PARTY's overdue messages may be.

    Same scaling the per-bill engine uses (a long-credit trade is not nagged
    on a 30-day trade's rhythm), but anchored on the party's credit period
    instead of one bill's term - so the answer is the same for every one of
    that party's bills. 30-day terms -> 7, 45 -> 11, 60 -> 14, 90 -> 21."""
    base = int(biz.get("overdue_repeat_days") or 7)
    try:
        cd = max(1, int(credit_days or CADENCE_BASE_DAYS))
    except (TypeError, ValueError):
        cd = CADENCE_BASE_DAYS
    return max(base, round(base * cd / CADENCE_BASE_DAYS))


def cadence_points(
    cadence: list[int],
    repeat_days: int,
    max_repeats: int,
    credit_days: int,
    due_offset: int,
    overdue_from: int | None = None,
) -> list[tuple[int, str]]:
    """All reminder points for one bill as (days_since_invoice, kind).

    The cadence SCALES with the party's credit period: [3,7,15,21,30]
    means "10%, 25%, 50%, 70%, 100% of the term". A 90-day party is
    nudged at days 9/21/45/63/90; a 7-day party at 1/2/4/5/7. After the
    due date everyone gets the overdue track (every repeat_days,
    max_repeats times) and finally one owner escalation.

    overdue_from: days-since-invoice at which the overdue track STARTS
    (defaults to the due date). Passed as (max(due, anchor) - invoice) when
    the owner selected the party after the bill was already overdue - the
    day you select a party, ASVA starts counting from that day: the party
    gets the OVERDUE message that same day (it IS overdue - no pretending),
    then every repeat interval, until paid or the window runs out.

    The overdue track repeats until PAID or OVERDUE_WINDOW_DAYS (200) after
    the track starts, whichever comes first - then one owner escalation.
    (max_repeats is kept for signature compatibility; the window rules.)

    kind: nudge | overdue | escalate. Pure function - unit tested.
    due_offset = due_date - invoice_date in days (the credit period).
    """
    points: list[tuple[int, str]] = []
    horizon = max(due_offset, 1)
    for d in cadence:
        day = round(d * horizon / CADENCE_BASE_DAYS)
        if day >= 1:
            points.append((min(day, horizon), "nudge"))

    # Overdue spacing scales with the term: a 30-day party keeps ~repeat_days,
    # a 90-day party gets ~3x that, so long-credit trades aren't nagged weekly.
    base = max(horizon, overdue_from or 0)
    eff_repeat = max(repeat_days, round(repeat_days * horizon / CADENCE_BASE_DAYS))
    if base > horizon:
        # Selected while already overdue: say so THAT day, factually.
        points.append((base, "overdue"))
    n_repeats = max(1, OVERDUE_WINDOW_DAYS // eff_repeat)
    for k in range(1, n_repeats + 1):
        points.append((base + eff_repeat * k, "overdue"))
    points.append((base + eff_repeat * (n_repeats + 1), "escalate"))

    # Collapse same-day collisions, strongest kind wins
    best: dict[int, str] = {}
    for day, kind in points:
        if day not in best or _KIND_RANK[kind] > _KIND_RANK[best[day]]:
            best[day] = kind
    return sorted(best.items())


def latest_reached_point(
    points: list[tuple[int, str]], days_since_invoice: int
) -> tuple[int, str] | None:
    """The single most-recent cadence point due by today (or None).

    This is what makes "next working day" and "the laptop was off" resolve to
    exactly ONE message: if earlier points were skipped (off-day, holiday, or
    the host was offline) and never marked sent, the sweep still returns only
    the latest reached point - so catching up never fires a backlog of stacked
    reminders. Pure function; ``points`` must be sorted (cadence_points is).
    """
    applicable = None
    for day, kind in points:
        if days_since_invoice >= day:
            applicable = (day, kind)
    return applicable


def _last_real_send(db, biz_ids: list, today: date) -> dict:
    """{client_id: date} of each party's most recent ACTUAL reminder.

    Cadence markers are excluded on purpose: a marker records that one
    bill's point was covered, and a single send writes several of them.
    Counting markers would read one message as many, and the party-level
    gap would never open.

    Best-effort - on any failure the gap simply does not apply this run,
    which reverts to the old per-bill behaviour rather than silencing a
    whole shop."""
    if not biz_ids:
        return {}
    # The widest gap we can produce is a 365-day term (85 days); 120 covers it.
    since = (today - timedelta(days=120)).isoformat()
    out: dict = {}
    try:
        rows = (db.table("messages")
                .select("client_id, created_at")
                .eq("type", MessageType.reminder.value)
                .neq("template_name", "cadence_marker")
                .in_("delivery_status", ["queued", "sent", "delivered", "read"])
                .gte("created_at", since)
                .in_("business_id", list(biz_ids))
                .execute()).data or []
    except Exception:
        log.debug("last-real-send prefetch failed - party gap off this run", exc_info=True)
        return {}
    for r in rows:
        cid = r.get("client_id")
        if not cid:
            continue
        try:
            d = date.fromisoformat(str(r["created_at"])[:10])
        except (TypeError, ValueError):
            continue
        if cid not in out or d > out[cid]:
            out[cid] = d
    return out


def unread_nudge_due(sends: list, today: date) -> bool:
    """One more nudge for a reminder that reached the phone but was never opened.

    sends: this party's real reminders as (date, delivery_status), oldest first. True when the latest is 2 to 4
    days old, shows two grey ticks ('delivered': on the phone, not opened; one tick means the phone was off and a
    second message would not help), and the party has opened one of ours before. Many people switch blue ticks
    off: without that last check they would get every reminder twice. Never a nudge on a nudge: a latest send
    within 5 days of the one before it is itself the nudge. Pure function; unit tested."""
    if not sends:
        return False
    last_day, last_status = sends[-1]
    age = (today - last_day).days
    if not 2 <= age <= 4 or last_status != "delivered":
        return False
    if not any(st == "read" for _, st in sends):
        return False
    return not (len(sends) > 1 and (last_day - sends[-2][0]).days <= 5)


def _unread_nudges(db, biz_ids: list, today: date) -> set:
    """{client_id} whose last reminder sits unopened (unread_nudge_due). Best-effort: a failed read nudges no one."""
    if not biz_ids:
        return set()
    since = (today - timedelta(days=90)).isoformat()
    try:
        rows = (db.table("messages").select("client_id, created_at, delivery_status")
                .eq("type", MessageType.reminder.value).neq("template_name", "cadence_marker")
                .in_("delivery_status", ["queued", "sent", "delivered", "read"])
                .gte("created_at", since).in_("business_id", list(biz_ids))
                .order("created_at").execute()).data or []
    except Exception:
        log.debug("unread-nudge prefetch failed - no nudges this run", exc_info=True)
        return set()
    sends: dict = {}
    for r in rows:
        try:
            sends.setdefault(r["client_id"], []).append(
                (date.fromisoformat(str(r["created_at"])[:10]), r.get("delivery_status") or ""))
        except (KeyError, TypeError, ValueError):
            continue
    return {cid for cid, ss in sends.items() if cid and unread_nudge_due(ss, today)}


async def _already_sent(bill_id: str, reminder_day: int) -> bool:
    """One message per (bill, cadence-day) - the pair is the dedup key.
    FAILED rows don't count: if WhatsApp was down when the sweep fired, the
    reminder retries on a later sweep instead of being lost forever (sent and
    queued rows both block a resend). How soon it retries is reach.judge's call."""
    db = require_db()
    resp = (
        db.table("messages")
        .select("id", count="exact")
        .eq("bill_id", bill_id)
        .eq("reminder_day", reminder_day)
        .eq("type", "reminder")
        .neq("delivery_status", "failed")
        .limit(1)
        .execute()
    )
    return bool(resp.data)


def _stamp_heartbeat(db, today: date, now_hour: int) -> set[int]:
    """Record 'the sweep ran at this hour today' and return ALL hours that ran
    today. A batch hour with NO stamp means ASVA was off at that hour - the
    late send then waits for the owner's confirmation instead of firing
    silently. Best-effort: if migration 022 is missing, behave like before
    (every hour 'ran' -> no confirmation gate)."""
    try:
        db.table("sweep_runs").upsert(
            {"run_date": today.isoformat(), "run_hour": now_hour},
            on_conflict="run_date,run_hour",
        ).execute()
        rows = (db.table("sweep_runs").select("run_hour")
                .eq("run_date", today.isoformat()).execute()).data or []
        # This run counts too (true by construction, even if the read raced).
        return {int(r["run_hour"]) for r in rows} | {now_hour}
    except Exception:
        log.warning("sweep_runs unavailable (apply migration 022) - catch-up confirmation off")
        return set(range(24))


def _catchup_decision(biz: dict, today: date) -> str | None:
    """The owner's decision for TODAY's missed-hour catch-up: 'send', 'skip',
    or None (undecided - hold the sends and alert the owner)."""
    if str(biz.get("catchup_date") or "")[:10] != today.isoformat():
        return None
    action = (biz.get("catchup_action") or "").strip().lower()
    return action if action in ("send", "skip") else None


async def _alert_catchup_pending(db, biz: dict, n_parties: int, total: Decimal,
                                 missed_hours: list[int], today: date) -> None:
    """Tell the owner ONCE per day: ASVA was off at the send hour; reminders
    are waiting for their go-ahead (dashboard banner has Send / Skip)."""
    try:
        dup = (db.table("messages").select("id", count="exact")
               .eq("business_id", biz["id"])
               .eq("template_name", "catchup_notice")
               .gte("created_at", today.isoformat())
               .limit(1).execute())
        if dup.data:
            return
    except Exception:
        pass
    hrs = ", ".join(f"{h:02d}:00" for h in sorted(set(missed_hours)))
    text = (f"ASVA was not running at {hrs} today.\n\n"
            f"{n_parties} parties' reminders are waiting ({inr(total)}).\n\n"
            f"Open ASVA and press Send now, or Skip today.\n"
            f"Nothing will be sent without you.")
    try:
        await whatsapp.send_template(
            business_id=biz["id"],
            to_number=biz["whatsapp_number"],
            campaign_name="catchup_notice",
            template_params=[biz.get("business_name", ""), text],
            business_name=biz.get("business_name", ""),
            plan=Plan(biz["plan"]),
            message_type=MessageType.reminder,
            language=Lang.hi,
            message_text=f"{biz.get('business_name', '')}: {text}",
            channel="platform",
        )
        log.info("Catch-up pending alert -> owner (%d parties, %s)", n_parties, inr(total))
    except Exception:
        log.exception("Catch-up owner alert failed")


def _mark_overdue(db, today: date) -> None:
    """Flip past-due 'pending' bills to 'overdue' so LIST/dashboards report
    correctly. 'partial' stays partial - it carries payment information."""
    try:
        resp = (
            db.table("bills")
            .update({"status": "overdue"})
            .eq("status", "pending")
            .lt("due_date", today.isoformat())
            .execute()
        )
        flipped = len(resp.data or [])
        if flipped:
            log.info("Marked %d bills overdue", flipped)
    except Exception:
        log.exception("Overdue flip failed - sweep continues")


def driving_bill(bills: list) -> tuple[date, date, dict] | None:
    """(due_date, invoice_date, bill) of the ONE bill a party's reminders follow: the earliest due.
    The screens ask this too, so the date they show is the date the sweep keeps."""
    driver = None
    for bill in sorted(bills, key=lambda b: str(b.get("invoice_date"))):
        try:
            invoice_date = date.fromisoformat(str(bill["invoice_date"]))
        except (TypeError, ValueError, KeyError):
            continue
        due_str = bill.get("due_date")
        due_date = date.fromisoformat(str(due_str)) if due_str else invoice_date
        if driver is None or due_date < driver[0]:
            driver = (due_date, invoice_date, bill)
    return driver


async def party_due(biz: dict, client: dict, bills: list, today: date) -> dict | None:
    """The sweep's own decision for one party, before any hold or cap: its open bills, total, oldest age and the
    cadence points due today ({triggers, bills, total, oldest_days}); None under the reminder floor. The morning
    checkpoint asks this same function, so "today I plan to remind" lists exactly who the sweep would send
    (20 Dec 2026: it listed parties by ANY bill's point while the sweep follows one driving bill)."""
    # Anchor: "the day you select a party, counting starts that day".
    anchor = None
    anchor_raw = client.get("reminder_anchor") or client.get("created_at")
    if anchor_raw:
        try:
            anchor = date.fromisoformat(str(anchor_raw)[:10])
        except (TypeError, ValueError):
            anchor = None

    # The party's schedule comes from ONE bill: the earliest due of its
    # open bills. Every bill used to run its own curve, which for a
    # party with ten bills meant ten overlapping tracks - PINEMA was
    # queued for 27, 29 and 30 Oct, and a party still inside its credit
    # period was worse (Omsakthi: 26, 27, 31 Oct, 3, 4 Nov).
    #
    # Thinning that with a party-level minimum gap looked right and was
    # not: it also ate a single bill's own designed curve, cutting the
    # five pre-due nudges to three (a 60-day term kept days 6, 30, 60
    # and dropped 14 and 42). One driving bill keeps all five AND makes
    # a collision impossible, because there is only ever one curve.
    #
    # Nothing is hidden by this. The message itemises every open bill
    # under one total whichever bill triggered it, and a new bill still
    # gets its own bill_notice when it is created.
    entry_bills: list[dict] = []
    total = Decimal(0)
    oldest_days = 0
    driver = driving_bill(bills)
    for bill in sorted(bills, key=lambda b: str(b.get("invoice_date"))):
        try:
            invoice_date = date.fromisoformat(str(bill["invoice_date"]))
        except (TypeError, ValueError):
            continue
        entry_bills.append(bill)
        total += Decimal(str(bill["outstanding"]))
        oldest_days = max(oldest_days, (today - invoice_date).days)

    # Rounding and TDS leftovers are not worth a message to the customer.
    if total < settings.min_reminder_amount:
        return None

    # Does the driving bill have a point due today that never went out?
    triggers: list[tuple[dict, int, str]] = []   # (bill, day, kind)
    if driver is not None:
        due_date, invoice_date, bill = driver
        overdue_from = None
        if anchor and anchor > due_date:
            overdue_from = (anchor - invoice_date).days
        points = cadence_points(
            cadence=biz.get("reminder_cadence") or DEFAULT_CADENCE,
            repeat_days=biz.get("overdue_repeat_days") or 7,
            max_repeats=biz.get("overdue_max_repeats") or 3,
            credit_days=client.get("credit_days") or 30,
            due_offset=(due_date - invoice_date).days,
            overdue_from=overdue_from,
        )
        applicable = latest_reached_point(points, (today - invoice_date).days)
        if applicable is not None:
            day, kind = applicable
            if not await _already_sent(bill["id"], day):
                triggers.append((bill, day, kind))
    return {"triggers": triggers, "bills": entry_bills, "total": total, "oldest_days": oldest_days}


async def run() -> None:
    """Scheduled at 10 AM IST daily. Sweep all open bills and send reminders."""
    db = require_db()
    now = datetime.now(IST)
    today = now.date()
    weekday = today.weekday()  # Mon=0 .. Sun=6
    now_hour = now.hour

    # ── Flip past-due pending bills to overdue first ──────────────────
    # (status accuracy still matters on a weekly-off day, so this runs
    # regardless of whether reminders go out today.)
    _mark_overdue(db, today)

    # ── Heartbeat: which hours did the sweep actually run today? ──────
    hours_run = _stamp_heartbeat(db, today, now_hour)

    # ── Fetch all businesses with reminders enabled ───────────────────
    biz_resp = (
        db.table("businesses")
        .select(
            "id, business_name, whatsapp_number, plan, price_version, blackout_dates, "
            "reminders_enabled, upi_vpa, reminder_cadence, weekly_off_day, "
            "send_on_holidays, "
            "reminder_style, reminder_custom_line, reminder_hour, msg_language, "
            "bank_account_name, bank_account_no, bank_ifsc, bank_name, "
            "discount_pct, overdue_repeat_days, overdue_max_repeats, plan_expires_on, "
            "reminder_batches, catchup_date, catchup_action, created_at, last_seen"
        )
        .eq("reminders_enabled", True)
        .execute()
    )
    from app.services import subscription as subs
    from app.services import license as lic
    # The sweep runs hourly. SEND TIME is now per-batch (each batch has its own
    # hour), so we no longer gate the whole business here - we process every
    # active business and gate each PARTY on its batch's hour below. Catch-up
    # still works: a party sends once the current hour has reached its batch
    # hour, so a laptop that was off at that hour sends the next hour it is on.
    # Per-bill dedup keeps each reminder to one send/day. Only calendar-marked
    # holidays (blackout_dates) pause a day (handled per-bill below).
    # Drop suspended shops, AND dormant shops (ASVA not opened for
    # dormant_pause_days): a shop that walked away sends NOTHING - no reminder,
    # no escalation - until the owner opens ASVA again (last_seen refreshes).
    # A shop past its trial or plan keeps reminders BY EMAIL, free (22 Dec 2026: email is the free tier, WhatsApp
    # and the rest are paid). It stays in the sweep, e-mail only; a dormant shop still sends nothing.
    businesses = {b["id"]: b for b in (biz_resp.data or []) if not lic.is_dormant(b)}
    free_mail = {bid for bid, b in businesses.items() if subs.live_status(b.get("plan_expires_on")) == "suspended"}
    # Tally has been shut too long to chase on these figures. A customer who
    # paid on Tuesday must not be chased on Thursday for money they already
    # sent - that is worse than sending nothing. Bills are unaffected (a bill
    # the owner just made is new information, not a stale balance); only the
    # reminder cadence pauses, and the owner is told why and how to fix it.
    from app.services import tally_freshness as fresh
    stale = fresh.stale_ids(db, list(businesses))
    if stale:
        log.info("Reminder sweep - holding %d shop(s) on stale Tally figures", len(stale))
        businesses = {k: v for k, v in businesses.items() if k not in stale}
    if not businesses:
        log.info("Reminder sweep - nothing to do (no active/awake businesses)")
        return

    # Parties the owner HELD in this morning's checkpoint (already paid). One
    # query, tolerant of a missing migration 027 -> {} (checkpoint off).
    held = checkpoint.held_sets(db, list(businesses.keys()))
    # Parties on a live Promise-to-Pay hold (a customer claimed payment or
    # promised a date). One query, tolerant of a missing migration 028 -> {}.
    # A live promise beats the cadence; the hold auto-expires and the follow-up
    # job resumes the single latest reminder if it goes unpaid.
    promised = (promises.held_now(db, list(businesses.keys()))
                if settings.enable_promise_capture else {})
    for bid, paid in receipts_queue.on_the_way(db, list(businesses.keys())).items():
        promised[bid] = promised.get(bid, set()) | paid      # paid, Tally just does not have it yet
    # Each customer's usual pay days, read from their Tally receipts. One paged
    # query; {} on any error, so a failed read only means nobody waits.
    pay_days = (rhythm.for_businesses(db, list(businesses.keys()), today)
                if settings.pay_day_timing else {})

    # ── Fetch ALL open bills with client data in one query ────────────
    bills_resp = (
        db.table("bills")
        .select(
            "id, invoice_number, amount, outstanding, status, due_date, "
            "invoice_date, business_id, client_id, "
            "clients(id, name, whatsapp_number, language, reminders_enabled, excluded, credit_days, "
            "reminder_batch, reminder_anchor, created_at)"
        )
        .in_("status", ["pending", "partial", "overdue"])
        .in_("business_id", list(businesses.keys()))
        .execute()
    )
    open_bills = bills_resp.data or []
    log.info("Reminder sweep - %d open bills across %d businesses", len(open_bills), len(businesses))
    from app.services import mailer
    mail_shops = mailer.shops(db, businesses.keys())
    mail_to = mailer.emails_for(db, [b for b in businesses if mailer.can_send(mail_shops.get(b, {}))])  # {client_id: email}
    from app.services import plans
    by_mail = plans.mail_only(db, businesses.keys()) | free_mail  # no WhatsApp in the plan, or the free tier

    # ── Group bills per PARTY: one party = ONE consolidated message ───
    # (Before this rework a party with 3 open bills received 3 separate
    # messages. Now the sweep sends exactly what the Send Now button sends:
    # all bills itemised, one total, one QR - in the party's batch language.)
    parties: dict[tuple, dict] = {}
    for bill in open_bills:
        if bill["status"] == "paid":
            continue
        biz = businesses.get(bill["business_id"])
        if not biz:
            continue
        key = (bill["business_id"], bill["client_id"])
        p = parties.setdefault(key, {"biz": biz, "client": bill.get("clients") or {}, "bills": []})
        p["bills"].append(bill)

    sent = 0
    skipped = 0
    # Missed-hour catch-up: parties held back waiting for the owner's
    # decision, aggregated per business for ONE owner alert per day.
    catchup_pending: dict[str, dict] = {}
    # Daily cap per business: a fresh backlog drips out over days instead of
    # blasting in one sweep. One party = one message = 1 toward the cap. Seed
    # from parties ALREADY messaged today so the cap is a true DAILY budget
    # spent across every hourly run - not reset each hour (which drained a
    # whole backlog within the send window).
    sent_per_biz: dict[str, int] = _parties_sent_today(db, list(businesses.keys()), today)
    # Party-level overdue spacing: one overdue message per party per
    # party_repeat_days, measured from its last real send (never per bill).
    last_send: dict = _last_real_send(db, list(businesses.keys()), today)
    # Reminders that reached the phone but were never opened: one more nudge (read ticks, wa_service).
    unread: set = _unread_nudges(db, list(businesses.keys()), today)
    # Numbers our messages do not get to: not tried again for some days.
    numbers: dict = reach.for_businesses(db, list(businesses.keys()), today)
    # Per-business daily cap (plan-based + warm-up), computed once per business.
    cap_by_biz: dict[str, int] = {}

    from app.services import bot as bot_svc
    from app.services.batches import resolve_batch, batch_hour

    # Priority DRIP: rank due parties by urgency (biggest x oldest) WITHIN each
    # business, so the day's limited slots go to the most important first and the
    # rest carry to the next sweep. Ranking spans all batches together, so an
    # early batch can never starve a later one. Sorting by business_id keeps
    # sent_per_biz/cap bookkeeping contiguous.
    ordered = sorted(
        parties.items(),
        key=lambda kv: (kv[0][0], -_party_priority(kv[1]["bills"], today)),
    )
    # Plan debtor cap: only the plan's top-N parties (same priority order) are
    # reminded; the digest tells the owner how many were left out and which
    # plan covers them.
    debtor_caps: dict[str, int] = {}
    for bid, b in businesses.items():
        debtor_caps[bid] = debtor_cap(b)
    covered = _covered_parties(ordered, debtor_caps)

    for (biz_id, client_id), p in ordered:
        try:
            biz, client = p["biz"], p["client"]
            cap = cap_by_biz.get(biz_id)
            if cap is None:
                cap = cap_by_biz[biz_id] = _daily_cap(biz, today)
            # Owner held this party in this morning's checkpoint (already paid).
            if client_id in held.get(biz_id, set()):
                skipped += 1
                continue
            # Party is on a live Promise-to-Pay hold (claimed paid / promised a day).
            if client_id in promised.get(biz_id, set()):
                skipped += 1
                continue
            if cap > 0 and sent_per_biz.get(biz_id, 0) >= cap:
                skipped += 1
                continue
            if (biz_id, client_id) not in covered:
                skipped += 1               # beyond the plan's debtor cap
                continue
            if not client.get("reminders_enabled", True):
                skipped += 1
                continue
            # Owner put this party on the do-not-chase (excluded) list.
            if client.get("excluded"):
                skipped += 1
                continue
            # The shop's weekly off day and its marked holidays both push the
            # reminder to the next working day rather than dropping it:
            # latest_reached_point returns that same point tomorrow, so
            # nothing is lost and nothing stacks. A shop that trades through
            # Sundays and festivals ticks "send on holidays" and neither
            # check applies.
            if not biz.get("send_on_holidays"):
                off = biz.get("weekly_off_day")
                if off is not None and today.weekday() == int(off):
                    skipped += 1
                    continue
                if today.isoformat() in [str(d) for d in (biz.get("blackout_dates") or [])]:
                    skipped += 1
                    continue
            # Per-batch SEND TIME: wait until this party's batch hour.
            batch = resolve_batch(biz, client.get("reminder_batch"))
            bh = batch_hour(biz, batch)
            if now_hour < bh:
                continue

            due = await party_due(biz, client, p["bills"], today)
            if due is None:
                skipped += 1               # under the reminder floor
                continue
            triggers, entry_bills, total, oldest_days = (due["triggers"], due["bills"], due["total"],
                                                         due["oldest_days"])
            if not triggers and client_id in unread and entry_bills and any(
                    str(b.get("due_date") or b.get("invoice_date")) < today.isoformat() for b in entry_bills):
                b0 = entry_bills[0]       # the oldest bill carries the nudge's marker: one per bill and day
                triggers = [(b0, (today - date.fromisoformat(str(b0["invoice_date"]))).days, "resend")]
            if not triggers or not entry_bills:
                continue

            # A floor under the overdue track, kept as insurance rather than as
            # the mechanism. One driving bill already spaces the overdue track
            # by party_repeat_days, but the driver CHANGES when a bill is paid
            # or when a Tally refresh moves a due date, and a new driver can
            # have a point due immediately. This stops that landing on a
            # customer who heard from us three days ago.
            #
            # Pre-due nudges are deliberately not floored: they are the party's
            # own designed curve (days 6, 14, 30, 42, 60 of a 60-day term) and
            # flooring them is exactly the mistake described above.
            #
            # Owner escalations are never held: that one goes to the owner, and
            # delaying it would hide a debt that has run out of reminders.
            kinds = {k for _, _, k in triggers}
            if "escalate" not in kinds and "overdue" in kinds:
                prev = last_send.get(client_id)
                gap = party_repeat_days(biz, client.get("credit_days"))
                if prev is not None and (today - prev).days < gap:
                    skipped += 1
                    continue

            # Pay-day timing: a customer who pays in the first week of the
            # month hears from us the day before it, not on a random Tuesday.
            # Like an off day, the point is not marked sent, so it comes back
            # tomorrow and never stacks; it waits at most rhythm.WAIT_MAX days.
            # Owner escalations never wait.
            if "escalate" not in kinds and client_id in pay_days \
                    and rhythm.should_wait(pay_days[client_id], today):
                skipped += 1
                continue

            # Missed-hour catch-up: this party's batch hour passed with NO
            # sweep run (ASVA/laptop was off). Late sends need the owner's
            # go-ahead - 'send' releases them, 'skip' drops today, undecided
            # = hold + one owner alert. On-time sends (now_hour == bh) and
            # parties added after an on-time run are never gated.
            if now_hour > bh and bh not in hours_run:
                decision = _catchup_decision(biz, today)
                if decision != "send":
                    skipped += 1
                    if decision is None:
                        pend = catchup_pending.setdefault(
                            biz_id, {"n": 0, "total": Decimal(0), "hours": set()})
                        pend["n"] += 1
                        pend["total"] += total
                        pend["hours"].add(bh)
                    continue

            client_name = client.get("name", "Customer")
            biz_name = biz.get("business_name", "")
            escalate = any(k == "escalate" for _, _, k in triggers)
            parent_id, queued = None, False

            if escalate and biz_id in free_mail:
                continue                   # the free tier is reminders by email; owner alerts are paid
            if escalate:
                # ── Window exhausted → ONE owner escalation for the party ──
                alert_text = (
                    f"{client_name} still owes {inr(total)} "
                    f"({len(entry_bills)} bills, oldest {oldest_days} days). "
                    f"All reminders are done. Please call them directly now."
                )
                result = await whatsapp.send_template(
                    business_id=biz_id,
                    to_number=biz["whatsapp_number"],  # OWNER number
                    campaign_name="owner_alert_hi",
                    template_params=[biz_name, alert_text],
                    business_name=biz_name,
                    plan=Plan(biz["plan"]),
                    message_type=MessageType.reminder,
                    client_id=client_id,
                    bill_id=triggers[0][0]["id"],
                    language=Lang.hi,
                    message_text=f"{biz_name}: {alert_text}",
                    channel="platform",
                )
                ok = bool(result.get("sent") or result.get("queued"))
                if ok:
                    log.info("Escalation -> OWNER for %s (%s)", client_name, inr(total))
            else:
                # ── ONE consolidated customer message (same as Send Now) ──
                email = mail_to.get(client_id)
                mail = (lambda: mailer.send_reminder(biz, mail_shops.get(biz_id, {}), client, email,
                                                     entry_bills, total, oldest_days))
                rests = numbers.get(biz_id, {}).get(reach.key(client.get("whatsapp_number")), {}).get("rest")
                if not client.get("whatsapp_number") or biz_id in by_mail or rests:
                    if not email:
                        log.info("Skipping %s - no working WhatsApp number, no e-mail", client_name)
                        continue
                    ok = await mail()                    # email only: same cadence, same markers
                else:
                    entry = {"client": client, "bills": entry_bills,
                             "total": total, "oldest_days": oldest_days}
                    ok, line = await bot_svc._send_consolidated_reminder(biz, entry)
                    parent_id, queued = entry.get("db_id"), entry.get("queued", False)
                    if not ok:
                        log.warning("Sweep send failed for %s: %s", client_name, line)
                    elif email:
                        await mail()                     # the same reminder by email too; never blocks WhatsApp

            if ok:
                # Mark every triggering (bill, cadence-day) so no point ever
                # fires twice; a failed send marks nothing and retries next hour.
                for bill, day, kind in triggers:
                    try:
                        db.table("messages").insert(_marker_row(
                            biz_id, client_id, bill["id"], day,
                            parent_id=parent_id, queued=queued)).execute()
                    except Exception:
                        log.exception("Marker insert failed for bill %s", bill["id"])
                sent += 1
                sent_per_biz[biz_id] = sent_per_biz.get(biz_id, 0) + 1
                # Human-like gap between sends (bursts are the #1 ban trigger).
                await asyncio.sleep(random.uniform(settings.send_gap_min_s, settings.send_gap_max_s))
        except Exception:
            # One bad party must NEVER kill the whole sweep.
            log.exception("Sweep failed for party %s - continuing", client_id)
            continue

    # ── One owner alert per business with held catch-up sends ─────────
    for biz_id, pend in catchup_pending.items():
        biz = businesses.get(biz_id)
        if biz and biz.get("whatsapp_number") and pend["n"]:
            await _alert_catchup_pending(
                db, biz, pend["n"], pend["total"], sorted(pend["hours"]), today)

    log.info("Reminder sweep complete - parties messaged=%d, skipped=%d, held=%d",
             sent, skipped, sum(p["n"] for p in catchup_pending.values()))
