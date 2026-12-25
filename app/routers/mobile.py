"""ASVA on the owner's phone: the control room, not a reference screen.

The phone used to be read-only and the owner drove ASVA by typing commands at
the bot on WhatsApp (LIST, STOP, REMIND, PAID, TERMS). That was backwards. A
list of 1,000 parties does not belong in a chat thread, and a shopkeeper should
not have to remember a verb to pause one customer. So every owner action moved
here, and the bot went back to what a chat is good at: alerts, the morning and
evening summary, and answering a question.

Tally reading and WhatsApp sending still happen where they always did (the shop
PC and the server). The phone triggers them; it does not become a second engine.

Safety, by construction:
  - every write calls the SAME endpoint the desktop Command Center calls, so
    the phone can never do something the desktop cannot and tenant scoping
    (business_id) stays implemented in exactly one place;
  - auth is the shop's own agent token, in the POST body, never a cookie, so
    there is nothing for a third-party page to forge;
  - the service-role key never leaves the server.

Endpoints:
  GET  /m                      -> the installable app shell
  GET  /m/manifest.webmanifest -> PWA manifest
  GET  /m/sw.js                -> offline shell service worker
  GET  /m/api/summary          -> totals, who to chase, where the shop stands
  GET  /m/api/party?id=        -> one party: dues, replies, promise, settings
  GET  /m/api/today            -> the morning brief, same source as the 8am message
  GET  /m/api/money            -> recovered, coming in, open promises
  GET  /m/api/picks            -> who ASVA suggests chasing first
  POST /m/api/remind           -> send this party's reminder now
  POST /m/api/record-payment   -> book a payment into Tally
  POST /m/api/reminders        -> reminders on/off for one party
  POST /m/api/exclude          -> move a party in/out of do-not-chase
  POST /m/api/terms            -> change one party's credit days
  POST /m/api/number           -> add or fix a party's WhatsApp number
  POST /m/api/release          -> drop a promise hold and chase again
  POST /m/api/pick             -> switch reminders on for the chosen parties
  POST /m/api/bill             -> add a bill that is not in Tally
  POST /m/api/letter           -> read the formal reminder before sending it
  POST /m/api/letter/send      -> send that formal reminder (owner approved)
  GET  /m/api/inbox            -> payment claims waiting on the owner
  POST /m/api/pending/confirm  -> book a claimed payment into Tally
  POST /m/api/pending/cancel   -> it was not a payment
  POST /m/api/signal/dismiss   -> clear a pay-page tap
  GET  /m/api/checkpoint       -> today's list, before it goes out
  POST /m/api/hold             -> hold one party today (or all of them), or put one back (on=false)
  GET  /m/api/day              -> how today went: received, bills made, promises
  GET  /m/api/names            -> every party's name (new bill, voice)
  POST /m/api/photo-bill       -> read a bill from a photo
  POST /m/api/photo-bill/save  -> turn that reading into a real bill
  POST /m/api/party            -> add a party that is not in Tally yet
  GET  /m/api/orders           -> customers' orders waiting on the owner
  GET  /m/api/items?q=         -> the shop's items, for fixing an order line
  POST /m/api/order/confirm    -> approve an order (and only then tell the customer)
  POST /m/api/order/reject     -> it was not an order
  POST /m/api/order/practice   -> teach ASVA from an old order or a pasted WhatsApp chat
  POST /m/api/order/done       -> a confirmed order was billed outside Tally, or cancelled
  GET  /m/api/desk             -> the shop's saved answers and the auto-reply switch
  POST /m/api/desk/replies     -> switch ASVA answering customers on or off
  POST /m/api/kb/save          -> save one answer (address, timings, ...) or forget a taught one
  POST /m/api/question/answer  -> answer (or dismiss) a customer's question
  GET  /m/api/followups        -> customers who usually order by now and have not
  POST /m/api/items/upload     -> the item list from any software, as CSV
"""
from __future__ import annotations

import datetime as _dt
from decimal import Decimal

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

from app.db import require_db
from app.services import conversations, names, promises, proof, reach

router = APIRouter(prefix="/m", tags=["mobile"])

IST = _dt.timezone(_dt.timedelta(hours=5, minutes=30))


def _biz(token: str) -> dict:
    """Resolve the shop from its token. Read-only; 401 on a bad token."""
    if not token:
        raise HTTPException(status_code=401, detail="Missing token")
    db = require_db()
    r = (db.table("businesses").select("id, business_name")
         .eq("agent_token", token).limit(1).execute())
    if not r.data:
        raise HTTPException(status_code=401, detail="Invalid token")
    return r.data[0]


def _inr(v) -> str:
    """Indian-grouped rupees (8,43,000) - NOT Python's western ',' (843,000).
    A shopkeeper reads lakhs/crores; western grouping misreads at a glance."""
    from app.services.templates import inr_digits
    try:
        return inr_digits(Decimal(str(v)))
    except Exception:
        return "0"


def _email(db, client_id: str) -> str:
    """Asked on its own, so a database before migration 072 loses only this."""
    try:
        return ((db.table("clients").select("email").eq("id", client_id).limit(1).execute()).data or [{}])[0].get("email") or ""
    except Exception:
        return ""


def _overdue_days(due, today) -> int:
    try:
        return max(0, (today - _dt.date.fromisoformat(str(due))).days)
    except (TypeError, ValueError):
        return 0


def _build_summary(db, biz: dict) -> dict:
    today = _dt.datetime.now(IST).date()
    bid = biz["id"]
    clients = (db.table("clients")
               .select("id, name, whatsapp_number, excluded, reminders_enabled")
               .eq("business_id", bid).execute()).data or []
    by_id = {c["id"]: c for c in clients}
    open_bills = (db.table("bills")
                  .select("client_id, outstanding, due_date, status")
                  .eq("business_id", bid)
                  .in_("status", ["pending", "partial", "overdue"]).execute()).data or []

    owed: dict = {}
    worst_due: dict = {}
    for b in open_bills:
        cid = b.get("client_id")
        if cid not in by_id:
            continue
        owed[cid] = owed.get(cid, Decimal(0)) + Decimal(str(b.get("outstanding") or 0))
        od = _overdue_days(b.get("due_date"), today)
        worst_due[cid] = max(worst_due.get(cid, 0), od)

    held = promises.held_now(db, [bid]).get(bid, set())
    # Why each held party is held: "bill galat hai" is not a promise to pay,
    # and a list that calls it one sends the owner chasing the wrong thing.
    hold_kind = {r.get("client_id"): r.get("kind") or "promise"
                 for r in promises.open_for_business(db, bid)}   # latest hold wins
    # "Reminders on" is the number that matters most on this screen now: a shop
    # can have a crore outstanding and ASVA chasing nobody, and before the pick
    # flow existed nothing on any screen said so.
    flags = (db.table("clients").select("id, reminders_enabled, excluded")
             .eq("business_id", bid).is_("archived_at", "null").execute()).data or []
    on_n = sum(1 for c in flags if c.get("reminders_enabled") and not c.get("excluded"))

    bad_phones = reach.bad_phones(db, bid, today)
    parties = []
    total_out = Decimal(0)
    owing_n = 0
    for cid, amt in owed.items():
        if amt <= 0:
            continue
        c = by_id[cid]
        if c.get("excluded"):
            continue
        owing_n += 1
        total_out += amt
        parties.append({
            "id": cid,
            "name": names.clean_display(c.get("name") or "") or "(unnamed)",
            "ledger": c.get("name") or "",     # as in Tally: Tally Voice finds the party by it
            "outstanding": _inr(amt),
            "amt": float(amt),                 # numeric -> phone sorts by amount
            "overdue_days": worst_due.get(cid, 0),
            "paused": cid in held,
            "hold": hold_kind.get(cid, "promise") if cid in held else "",
            # the Parties tab filters on this, so a party ASVA is ignoring is
            # findable instead of silently absent
            "reminders_on": bool(c.get("reminders_enabled")),
            "whatsapp": c.get("whatsapp_number") or "",   # phone can offer Call
            "number_bad": reach.key(c.get("whatsapp_number")) in bad_phones,
        })
    # Full owing list, ordered as the default "who to chase": active parties
    # first (most overdue, then biggest), paused/on-promise parties last. The
    # phone searches, sorts and pages this list locally, so every owing party
    # (not just the top 100) is reachable from the phone.
    chase = sorted(parties, key=lambda p: (p["paused"], -p["overdue_days"], -p["amt"]))
    pf = proof.build_proof(db, bid, today)
    from app.services import shortlist
    stage = shortlist.stage(
        [{"id": c["id"], "reminders_enabled": c.get("reminders_enabled"),
          "excluded": c.get("excluded"), "reminder_anchor": c.get("reminder_anchor")}
         for c in (db.table("clients")
                   .select("id, reminders_enabled, excluded, reminder_anchor")
                   .eq("business_id", bid).is_("archived_at", "null")
                   .execute()).data or []], today)
    return {
        "business_name": biz.get("business_name") or "Your shop",
        "total_outstanding": _inr(total_out),
        "parties_owing": owing_n,
        "reminders_on": on_n,
        "stage": stage["what"],                    # pick | review | none
        "stage_on": stage["on"],
        "stage_since": stage["since"].isoformat() if stage["since"] else None,
        "on_promise": sum(1 for p in parties if p["paused"]),
        "recovered_this_month": _inr(pf["recovered_this_month"]),
        "recovered_month": pf["month"],
        "after_reminder": _inr((pf.get("after_reminder") or {}).get("amount") or 0),
        "after_reminder_n": (pf.get("after_reminder") or {}).get("customers") or 0,
        "tally_synced": _tally_ago(db, bid),
        "chase": chase,
        "generated_at": _dt.datetime.now(_dt.timezone.utc).isoformat(),
    }


def _tally_ago(db, bid: str) -> str:
    """"today" / "3 days ago" / "never". A phone that shows a crore outstanding
    without saying the figure is three weeks old is lying politely."""
    try:
        r = (db.table("businesses").select("last_tally_sync_at")
             .eq("id", bid).limit(1).execute()).data or []
        raw = (r[0] or {}).get("last_tally_sync_at") if r else None
        if not raw:
            return "never"
        t = _dt.datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        d = (_dt.datetime.now(_dt.timezone.utc) - t).days
        return "today" if d <= 0 else ("1 day ago" if d == 1 else f"{d} days ago")
    except Exception:
        return ""


def _build_party(db, biz: dict, client_id: str) -> dict:
    today = _dt.datetime.now(IST).date()
    bid = biz["id"]
    cr = (db.table("clients")
          .select("id, name, tally_ledger_name, whatsapp_number, credit_days, excluded, "
                  "reminders_enabled")
          .eq("id", client_id).eq("business_id", bid).limit(1).execute())
    if not cr.data:
        raise HTTPException(status_code=404, detail="Party not found")
    c = cr.data[0]
    bills = (db.table("bills")
             .select("id, invoice_number, outstanding, amount, due_date, invoice_date, status")
             .eq("business_id", bid).eq("client_id", client_id)
             .order("invoice_date", desc=True).limit(200).execute()).data or []
    open_bills = [b for b in bills if b.get("status") in ("pending", "partial", "overdue")]
    settled = [b for b in bills if b.get("status") not in
               ("pending", "partial", "overdue")]
    total = sum(Decimal(str(b.get("outstanding") or 0)) for b in open_bills)

    from app.services import followup
    promise = None
    pr = promises.find_open(db, bid, client_id)
    if pr:
        promise = {
            "kind": pr.get("kind"),
            "promise_date": str(pr.get("promise_date")) if pr.get("promise_date") else None,
            "hold_until": str(pr.get("hold_until") or "")[:10],
            "said": pr.get("raw_text") or "",
            "when": str(pr.get("created_at") or "")[:10],
        }
    recent = [{
        "text": r.get("body") or "",
        "when": str(r.get("created_at") or "")[:10],
    } for r in conversations.recent_for_client(db, bid, client_id, limit=8)]
    return {
        "id": c["id"],
        "name": names.clean_display(c.get("name") or "") or "(unnamed)",
        "whatsapp": c.get("whatsapp_number") or "",
        "email": _email(db, c["id"]),
        "excluded": bool(c.get("excluded")),
        "reminders_on": bool(c.get("reminders_enabled", True)),
        "credit_days": int(c.get("credit_days") or 30),
        "outstanding": _inr(total),
        "open_bills": [{
            "id": b.get("id") or "",
            "date": str(b.get("invoice_date") or "")[:10],
            "invoice": b.get("invoice_number") or "-",
            "amount": _inr(b.get("outstanding") or 0),
            "overdue_days": _overdue_days(b.get("due_date"), today),
            "due": str(b.get("due_date") or "")[:10],
        } for b in open_bills[:60]],
        "recent": recent,
        "promise": promise,
        "schedule": _schedule(db, biz, c, open_bills, today),
        # "Did bill 2291 ever get paid?" had no answer on the phone.
        "settled_bills": [{
            "id": b.get("id") or "",
            "invoice": b.get("invoice_number") or "-",
            "amount": _inr(b.get("amount") or 0),
            "date": str(b.get("invoice_date") or "")[:10],
        } for b in settled[:40]],
        "settled_count": len(settled),
        "record": _record(db, bid, c, today),
        "story": followup.story(
            db, bid, client_id, today, total > 0, int(c.get("credit_days") or 30),
            max([_overdue_days(b.get("due_date"), today) for b in open_bills] or [0])),
    }


def _record(db, bid: str, client: dict, today) -> dict:
    """How this party pays: the SCORE card the bot used to send, plus the pay
    day read from their Tally receipts. Owner-facing only, never shown to the
    customer and never shared with another shop."""
    from app.services import rhythm, scorecard
    try:
        sc = scorecard.build_scorecard(db, bid, client, today=today)
    except Exception:
        sc = {}
    r = rhythm.for_client(db, bid, client["id"], today)
    return {
        "grade": sc.get("grade") or "",
        "label": sc.get("grade_label") or "",
        "color": sc.get("color") or "",
        "reasons": sc.get("reasons") or [],
        "pays": r["label"] if r else "",
        "pays_basis": f"{r['hits']} of their last {r['of']} payment days" if r else "",
    }


def _schedule(db, biz: dict, client: dict, open_bills: list, today) -> dict:
    """When this party next hears from ASVA, in words.

    The owner's most common question after "how much" is "when does he get
    the next message", and the only place that existed was the desktop.
    """
    try:
        from app.routers.admin import _client_anchor, _next_reminder, _reached, _sent_points
        row = (db.table("businesses").select(
            "id, reminder_style, reminder_cadence, overdue_repeat_days, "
            "overdue_max_repeats, weekly_off_day, blackout_dates, reminder_hour")
            .eq("id", biz["id"]).limit(1).execute()).data or [{}]
        full = {**biz, **(row[0] or {})}
        args = (full, open_bills, int(client.get("credit_days") or 30), today, _client_anchor(client))
        label, colour = _next_reminder(*args, _sent_points(db, biz["id"], [_reached(*args)]))
        return {"label": label or "", "colour": colour or ""}
    except Exception:
        return {"label": "", "colour": ""}


# ── Read-only API ───────────────────────────────────────────────────────────
@router.get("/api/summary")
def api_summary(token: str = Query("")):
    db, biz = require_db(), _biz(token)
    # The phone app starts here: locked without the ASVA app add-on (services/plans.owner_app). Only this call:
    # Tally Voice on the PC uses /api/today and /api/voice/* and keeps working.
    # shortcut: the other /api/* calls stay open to the shop's own token; gate them too if someone scripts around it.
    from app.services import plans
    try:
        row = (db.table("businesses").select("plan, price_version, plan_expires_on, subscription_status")
               .eq("id", biz["id"]).limit(1).execute().data or [{}])[0]
    except Exception:
        row = {}                                         # cannot look: never lock a shop over our own hiccup
    if row and not plans.owner_app(row):
        return JSONResponse({"locked": True}, status_code=402)
    return JSONResponse(_build_summary(db, biz))


@router.get("/api/party")
def api_party(token: str = Query(""), id: str = Query("")):
    return JSONResponse(_build_party(require_db(), _biz(token), id))


@router.get("/api/bill-items")
def api_bill_items(token: str = Query(""), id: str = Query("")):
    """What one bill contained: its items as Tally has them, then tax and other charges, the total and what is paid."""
    biz, db = _biz(token), require_db()
    b = (db.table("bills").select("*").eq("id", id).eq("business_id", biz["id"]).limit(1).execute()).data
    if not b:
        raise HTTPException(status_code=404, detail="Bill not found")
    b = b[0]
    try:
        lines = (db.table("bill_lines").select("*").eq("bill_id", id).eq("business_id", biz["id"])
                 .order("created_at").limit(500).execute()).data or []
    except Exception:                              # before migration 069
        lines = []
    num = lambda v: f"{float(v):,.2f}".rstrip("0").rstrip(".") if v not in (None, "") else ""

    def how(x):
        qty, billed, disc = x.get("qty"), x.get("billed_qty"), float(x.get("discount_pct") or 0)
        free = float(qty or 0) - float(billed if billed is not None else qty or 0)
        return ((f"{num(billed if free > 0 else qty)} {x.get('unit') or ''}".strip() if qty else "")
                + (f" x {num(x['rate'])}" if x.get("rate") else "") + (f", {num(disc)}% off" if disc else "")
                + (f", {num(free)} free" if free > 0 else "")).strip()
    total, left = Decimal(str(b.get("amount") or 0)), Decimal(str(b.get("outstanding") or 0))
    paid = total - left if b.get("status") in ("pending", "partial", "overdue") else Decimal(0)
    return JSONResponse({
        "items": [{"item": x.get("item_name") or "", "how": how(x), "amount": _inr(x.get("amount") or 0)} for x in lines],
        "charges": [{"name": k, "amount": _inr(v)} for k, v in (b.get("charges") or {}).items() if abs(float(v or 0)) >= 1],
        "total": _inr(total), "paid": _inr(paid) if paid >= 1 else ""})


# ── Owner actions from the phone (reuse the desktop endpoints, same token/auth,
# so behaviour never diverges). The shop's WhatsApp sends still leave the shop
# laptop via the outbox - the phone only triggers them. ─────────────────────
class _MRemind(BaseModel):
    token: str
    party: str


class _MPay(BaseModel):
    token: str
    client_id: str
    amount: float
    payment_date: str | None = None
    account: str | None = None


class _MFlag(BaseModel):
    token: str
    client_id: str
    on: bool


class _MDays(BaseModel):
    token: str
    client_id: str
    days: int


class _MNumber(BaseModel):
    token: str
    client_id: str
    number: str


class _MParty(BaseModel):
    token: str
    client_id: str


class _MPick(BaseModel):
    token: str
    client_ids: list[str] = []


class _MBill(BaseModel):
    token: str
    client_id: str
    amount: float
    invoice_number: str = ""
    invoice_date: str | None = None


@router.post("/api/remind")
async def api_remind(p: _MRemind):
    _biz(p.token)                                  # 401 on a bad token
    from app.routers.admin import admin_send_now, SendNowPayload
    return await admin_send_now(SendNowPayload(token=p.token, party=p.party))


@router.post("/api/record-payment")
async def api_record_payment(p: _MPay):
    _biz(p.token)                                  # 401 on a bad token
    from app.routers.admin import (PromiseActionPayload, RecordPaymentPayload, admin_promise_action,
                                   admin_record_payment)
    r = await admin_record_payment(RecordPaymentPayload(
        token=p.token, client_id=p.client_id, amount=p.amount,
        payment_date=p.payment_date))
    if r.get("applied"):
        return r
    # Their bills live in Tally, so the receipt has to go there: the shop's computer enters it.
    return {**admin_promise_action(PromiseActionPayload(
        token=p.token, client_id=p.client_id, action="enqueue", amount=p.amount,
        deposit_ledger=p.account, receipt_date=p.payment_date)), "applied": 0}


@router.get("/api/deposit-to")
def api_deposit_to(token: str = Query("")):
    """Where money can be received: the shop's cash and bank accounts in Tally."""
    from app.services import receipts_queue
    return {"accounts": receipts_queue.get_deposit_ledgers(require_db(), _biz(token)["id"])}


@router.post("/api/reminders")
def api_reminders(p: _MFlag):
    """Pause or resume one party. Was "STOP Ramesh" typed at a chat bot."""
    _biz(p.token)
    from app.routers.admin import admin_set_reminder, SetReminderPayload
    return admin_set_reminder(SetReminderPayload(
        token=p.token, client_id=p.client_id, enabled=p.on))


@router.post("/api/exclude")
def api_exclude(p: _MFlag):
    """Do-not-chase. `on` true means "never chase this party"."""
    _biz(p.token)
    from app.routers.admin import admin_set_excluded, SetExcludedPayload
    return admin_set_excluded(SetExcludedPayload(
        token=p.token, client_id=p.client_id, excluded=p.on))


@router.post("/api/terms")
def api_terms(p: _MDays):
    _biz(p.token)
    from app.routers.admin import admin_set_credit_days, CreditDaysPayload
    return admin_set_credit_days(CreditDaysPayload(
        token=p.token, client_id=p.client_id, days=p.days))


@router.post("/api/number")
def api_number(p: _MNumber):
    """A party with no number is a party ASVA cannot chase, and the owner has
    the number in his phone contacts, not on the shop PC. This is the single
    most useful thing the phone can do that the desktop cannot."""
    _biz(p.token)
    from app.routers.admin import admin_set_number, SetNumberPayload
    return admin_set_number(SetNumberPayload(
        token=p.token, client_id=p.client_id, number=p.number))


class _MEmail(BaseModel):
    token: str
    client_id: str
    email: str


@router.post("/api/email")
def api_email(p: _MEmail):
    """Most Tally ledgers have no e-mail, and the e-mail plan reaches only those that do."""
    from app.services import mailer
    biz = _biz(p.token)
    if p.email.strip() and not mailer.valid(p.email):
        raise HTTPException(status_code=400, detail="That does not look like an e-mail address.")
    try:
        r = (require_db().table("clients").update({"email": p.email.strip().lower() or None})
             .eq("id", p.client_id).eq("business_id", biz["id"]).execute())
    except Exception:
        raise HTTPException(status_code=503, detail="E-mail is not switched on yet.")
    if not r.data:
        raise HTTPException(status_code=404, detail="party not found")
    return {"ok": True}


@router.post("/api/release")
async def api_release(p: _MParty):
    """"He said he would pay Friday" put this party on hold. Friday came and
    went. Drop the hold and let the cadence chase again."""
    _biz(p.token)
    from app.routers.admin import admin_promise_action, PromiseActionPayload
    return await admin_promise_action(PromiseActionPayload(
        token=p.token, client_id=p.client_id, action="chase"))


@router.post("/api/pick")
def api_pick(p: _MPick):
    """Start with ten. The onboarding that decides whether a shop keeps ASVA
    happens on the phone, because that is where the owner actually is."""
    biz = _biz(p.token)
    from app.services import shortlist
    n = shortlist.enable(require_db(), biz["id"], p.client_ids)
    return JSONResponse({"ok": True, "enabled": n})


@router.post("/api/bill")
def api_bill(p: _MBill):
    """A bill that never went through Tally: a cash sale, a slip, an old
    balance. Was "BILL Ramesh 5000" at the bot."""
    _biz(p.token)
    from app.routers.admin import admin_nt_bill_add, NTBillAddPayload
    return admin_nt_bill_add(NTBillAddPayload(
        token=p.token, client_id=p.client_id, amount=p.amount,
        invoice_number=p.invoice_number, invoice_date=p.invoice_date))


@router.post("/api/letter")
async def api_letter(p: _MParty):
    """The formal reminder, for reading only. Escalation is never automatic and
    never one tap: the owner sees the exact words first. Was LETTER at the bot,
    where the preview and the send looked identical."""
    _biz(p.token)
    from app.routers.admin import admin_letter_preview, LetterPayload
    return await admin_letter_preview(LetterPayload(
        token=p.token, client_id=p.client_id))


@router.post("/api/letter/send")
async def api_letter_send(p: _MParty):
    _biz(p.token)
    from app.routers.admin import admin_send_letter, LetterPayload
    return await admin_send_letter(LetterPayload(
        token=p.token, client_id=p.client_id))


class _MId(BaseModel):
    token: str
    id: str


class _MConfirm(BaseModel):
    token: str
    id: str
    amount: float | None = None
    deposit_ledger: str | None = None
    receipt_date: str | None = None


class _MHold(BaseModel):
    token: str
    client_id: str = ""
    all: bool = False
    on: bool = True


class _MPhoto(BaseModel):
    token: str
    image_b64: str
    image_type: str = "image/jpeg"


class _MPhotoSave(BaseModel):
    """What the owner corrected on screen before saving the read."""
    token: str
    party_name: str = ""
    bill_number: str = ""
    amount: float | None = None
    bill_date: str | None = None
    # None: an older screen that never showed the number. "" : the owner
    # cleared a wrong one, so nothing is sent.
    phone: str | None = None


class _MNewParty(BaseModel):
    token: str
    name: str
    whatsapp_number: str = ""
    credit_days: int | None = None


@router.post("/api/party")
def api_new_party(p: _MNewParty):
    """A party who is not in Tally yet: a cash customer, a new buyer, someone
    the owner just agreed terms with while standing in his shop. That moment
    never happens at the desktop."""
    _biz(p.token)
    from app.routers.admin import admin_party_create, PartyCreatePayload
    return admin_party_create(PartyCreatePayload(
        token=p.token, name=p.name, whatsapp_number=p.whatsapp_number,
        credit_days=p.credit_days))


# ── Order Desk ─────────────────────────────────────────────────────────────
class _MOrderEdit(BaseModel):
    item_id: str | None = None
    qty: float | None = None
    rate: float | None = None          # the LIST rate the owner typed
    discount: float | None = None      # his % off it for this customer
    gst_rate: float | None = None      # picked for an item ASVA has no GST rate for


class _MOrderConfirm(BaseModel):
    token: str
    id: str
    lines: list[_MOrderEdit] = []
    send_reply: bool = True
    as_bill: bool = False                        # a Sales Invoice, not a Sales Order
    charges: dict[str, float] | None = None      # {"Coolie Expenses": 75}; None = usual


class _MQuickBill(BaseModel):
    token: str
    party: str                                   # the customer's id
    text: str = Field(max_length=6000)


class _MPractice(BaseModel):
    token: str
    text: str = Field("", max_length=300_000)       # one order, or a whole exported chat


class _MDone(BaseModel):
    token: str
    id: str
    billed: bool = True


class _MEndpoint(BaseModel):
    endpoint: str


class _MPush(_MEndpoint):
    token: str


class _MOn(BaseModel):
    token: str
    on: bool


class _MKb(BaseModel):
    token: str
    topic: str = ""
    id: str = ""
    answer: str = Field("", max_length=700)


class _MAnswer(BaseModel):
    token: str
    id: str
    answer: str = Field("", max_length=700)
    remember: bool = False


class _MItems(BaseModel):
    token: str
    csv: str


def _owes(db, bid: str, client_ids: set) -> dict:
    """{client_id: (amount, days_late)} over open bills, paged past 1,000 rows."""
    out: dict = {}
    ids = [c for c in client_ids if c]
    if not ids:
        return out
    today = _dt.datetime.now(IST).date()
    start = 0
    while True:
        rows = (db.table("bills").select("client_id, outstanding, due_date")
                .eq("business_id", bid).in_("client_id", ids)
                .in_("status", ["pending", "partial", "overdue"])
                .range(start, start + 999).execute()).data or []
        for b in rows:
            amt, late = out.get(b["client_id"], (Decimal(0), 0))
            out[b["client_id"]] = (amt + Decimal(str(b.get("outstanding") or 0)),
                                   max(late, _overdue_days(b.get("due_date"), today)))
        if len(rows) < 1000:
            return out
        start += 1000


def _order_out(o: dict, owes: dict) -> dict:
    from app.services import orders
    amt, late = owes.get(o.get("client_id"), (Decimal(0), 0))
    lines = []
    for ln in o.get("lines") or []:
        a = orders.line_amount(ln) if ln.get("qty") else None
        lines.append({**ln, "amount": _inr(a) if a is not None else None})
    return {"id": o["id"], "client_id": o.get("client_id"), "party": o.get("party_display"),
            "said": o.get("raw_text"), "at": o.get("created_at"), "status": o.get("status"),
            "error": o.get("error"), "total": _inr(o["total"]) if o.get("total") else None,
            "owes": _inr(amt) if amt > 0 else None, "days_late": late, "lines": lines,
            "taken_by": o.get("taken_by")}


@router.get("/api/orders")
def api_orders(token: str = Query("")):
    """Orders from the shop's customers, waiting on the owner. Each card carries
    what he needs to decide without opening anything else: the customer's own
    words, the matched items with stock and price, and what that customer owes."""
    biz = _biz(token)
    db = require_db()
    from app.services import desk, orders
    f = orders.flags(db, biz["id"])
    if not f["enabled"]:
        return JSONResponse({"enabled": False, "orders": [], "items": 0})
    rows = orders.list_for_owner(db, biz["id"])
    unbilled = orders.unbilled(db, biz["id"])
    owes = _owes(db, biz["id"], {r.get("client_id") for r in rows})
    try:
        n_items = (db.table("stock_items").select("id", count="exact")
                   .eq("business_id", biz["id"]).eq("active", True).limit(1).execute()).count or 0
    except Exception:
        n_items = 0
    return JSONResponse({"enabled": True, "tally_write": f["tally_write"], "items": n_items,
                         "confirmed": orders.confirmed_count(db, biz["id"]),
                         "setup_orders": orders.SETUP_ORDERS,
                         "replies_month": orders.replies_this_month(db, biz["id"]),
                         "replies_included": orders.REPLIES_INCLUDED,
                         "orders": [_order_out(o, owes) for o in rows],
                         "unbilled": [{"id": u["id"], "party": u.get("party_display"),
                                       "total": _inr(u["total"]) if u.get("total") else None,
                                       "confirmed": orders._ist_day(u.get("confirmed_at"))}
                                      for u in unbilled],
                         "auto_reply": f["auto_reply"],
                         "questions": [{"id": q["id"], "party": q.get("party_display"),
                                        "question": q.get("question"), "at": q.get("created_at")}
                                       for q in desk.open_questions(db, biz["id"])]})


@router.get("/api/items")
def api_items(token: str = Query(""), q: str = Query(""), party: str = Query("")):
    """Item search for the Fix page. With `party` (a client id), each item is
    priced the way an order line would be for that customer, so picking a
    different item shows its real rate before the owner confirms."""
    biz = _biz(token)
    db = require_db()
    from app.services import orders
    found = orders.search_items(db, biz["id"], q)
    if party and found:
        # Same precedence as an order line. A client id from another shop finds
        # no rate-book rows: price_lines is scoped by this business_id.
        priced = orders.apply_rates(db, biz["id"], party,
                                    [{"item_name": it.get("name"), "rate": None} for it in found],
                                    found)
        for it, ln in zip(found, priced):
            it.update(rate=ln.get("rate"), rate_source=ln.get("rate_source"),
                      rate_on=ln.get("rate_on"))
    return JSONResponse({"items": found})


async def _send_order_reply(db, bid: str, order: dict) -> str:
    """'Order noted' to the customer, from the shop's own number, because the
    owner just confirmed it. Never sent on ASVA's own initiative."""
    from app.services import desk, orders
    b = ((db.table("businesses").select("business_name").eq("id", bid)
          .limit(1).execute()).data or [{}])[0]
    res = await desk.say(
        db, bid, order.get("client_id"),
        orders.reply_text(order, names.clean_business(b.get("business_name") or "")),
        "order_noted")
    if res.get("sent") or res.get("queued"):
        orders.mark_replied(db, bid, order["id"])
        return "sent"
    if res.get("reason") == "limit_reached":
        return "not sent: this month's messages are used up"
    if res.get("reason") == "no number":
        return "no number"
    return "not sent: " + str(res.get("reason") or "unknown")


@router.post("/api/order/confirm")
async def api_order_confirm(p: _MOrderConfirm):
    biz = _biz(p.token)
    db = require_db()
    from app.services import orders
    f = orders.flags(db, biz["id"])
    try:
        o = orders.confirm(db, biz["id"], p.id, [e.model_dump() for e in p.lines],
                           tally_write=f["tally_write"], as_bill=p.as_bill, charges=p.charges)
    except LookupError:
        raise HTTPException(status_code=404, detail="Order not found")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if orders.is_practice(o):
        return {"ok": True, "status": o.get("status"), "reply": None, "practice": True}
    if p.as_bill:
        # No "order noted": the customer gets the real bill once it is in Tally.
        return {"ok": True, "status": o.get("status"), "reply": None, "bill": o.get("bill")}
    reply = None
    if p.send_reply and not o.get("reply_sent") and o.get("status") in ("confirmed", "noted"):
        reply = await _send_order_reply(db, biz["id"], o)
    return {"ok": True, "status": o.get("status"), "reply": reply}


@router.post("/api/bill/preview")
def api_bill_preview(p: _MOrderConfirm):
    """The bill an order would become, with the owner's fixes: lines, GST,
    charges, rounding, total, and what still blocks it. Saves nothing."""
    biz = _biz(p.token)
    from app.services import orders
    try:
        return orders.preview_bill(require_db(), biz["id"], p.id,
                                   [e.model_dump() for e in p.lines], p.charges)
    except LookupError:
        raise HTTPException(status_code=404, detail="Order not found")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/api/quickbill")
def api_quickbill(p: _MQuickBill):
    """A bill for a customer standing at the counter or on the phone: the owner
    types the items, they are read and priced exactly like a WhatsApp order,
    and the card opens for him to check and bill. Nothing is sent to anyone."""
    biz = _biz(p.token)
    db = require_db()
    from app.services import orders
    if not orders.enabled(db, biz["id"]):
        raise HTTPException(status_code=409, detail="Orders are not switched on for this shop.")
    if not p.text.strip():
        raise HTTPException(status_code=400, detail="Type the items first, like 20 box finolex 2.5.")
    c = (db.table("clients").select("id, name, business_id").eq("id", p.party)
         .eq("business_id", biz["id"]).limit(1).execute()).data or []
    if not c:
        raise HTTPException(status_code=404, detail="That customer is not in this shop.")
    o = orders.capture(db, biz["id"], c[0], p.text)
    if not o or not o.get("id"):
        raise HTTPException(status_code=400, detail="No items could be read. Put each on its own line.")
    return {"ok": True, "id": o["id"]}


@router.post("/api/order/practice")
def api_order_practice(p: _MPractice):
    """Setup without a partner: the owner pastes an order a customer once sent
    him. It becomes a card like any other; fixing it teaches ASVA the shop's
    words. No customer is attached, so nothing is sent and nothing goes to Tally."""
    biz = _biz(p.token)
    db = require_db()
    from app.services import orders
    if not orders.enabled(db, biz["id"]):
        raise HTTPException(status_code=409, detail="Orders are not switched on for this shop.")
    if not p.text.strip():
        raise HTTPException(status_code=400, detail="Paste the order first.")
    from app.services import order_match
    chat = order_match.split_chat(p.text)
    v = orders.unit_vocab(db, biz["id"])
    # A chat: only the messages code reads as orders, the most recent ones.
    texts = ([m["text"] for m in chat if order_match.looks_like_order(m["text"], **v)][-orders.TEACH_MAX:]
             if chat else [p.text])
    if not texts:
        raise HTTPException(status_code=400, detail=(
            "No orders found in that chat. Orders need a quantity and a unit, like 20 box."))
    made = [o for o in (orders.capture(db, biz["id"], {}, t, practice=True) for t in texts) if o]
    if not made:
        raise HTTPException(status_code=500, detail="Could not save it. Try again.")
    if not chat:               # one pasted order is read the way a real one would be
        import asyncio         # a plain def runs in a worker thread, so it has no loop of its own
        asyncio.run(orders.second_read(db, biz["id"], {"business_id": biz["id"]}, made[0]))
    return {"ok": True, "id": made[0].get("id"), "count": len(made)}


@router.post("/api/order/done")
def api_order_done(p: _MDone):
    """Clears an order from "Not billed yet": billed outside Tally, or cancelled."""
    biz = _biz(p.token)
    from app.services import orders
    if not orders.close(require_db(), biz["id"], [p.id], billed=p.billed):
        raise HTTPException(status_code=409, detail="This order was already handled.")
    return {"ok": True}


def _desk_on(db, bid: str):
    from app.services import orders
    if not orders.enabled(db, bid):
        raise HTTPException(status_code=409, detail="Orders are not switched on for this shop.")


@router.get("/api/desk")
def api_desk(token: str = Query("")):
    """What ASVA may tell this shop's customers by itself, and whether it does."""
    biz = _biz(token)
    db = require_db()
    from app.services import desk, orders
    rows = desk.kb_rows(db, biz["id"])
    by_topic = {r["topic"]: r.get("answer") or "" for r in rows if r.get("topic")}
    f = orders.flags(db, biz["id"])
    return JSONResponse({
        "auto_reply": f["auto_reply"],
        "shorthand": "\n".join(f"{k} = {v}" for k, v in f["shorthand"].items()),
        "topics": [{"key": k, "label": label, "answer": by_topic.get(k, "")}
                   for k, (label, _) in desk.TOPICS.items()],
        "taught": [{"id": r["id"], "question": r.get("question"), "answer": r.get("answer")}
                   for r in rows if not r.get("topic") and r.get("keywords") and r.get("answer")]})


@router.post("/api/desk/replies")
def api_desk_replies(p: _MOn):
    """The owner's own switch: ASVA answers customers, or stays silent as before."""
    biz = _biz(p.token)
    db = require_db()
    _desk_on(db, biz["id"])
    (db.table("businesses").update({"order_desk_auto_reply": p.on})
       .eq("id", biz["id"]).execute())
    return {"ok": True, "on": p.on}


@router.post("/api/kb/save")
def api_kb_save(p: _MKb):
    biz = _biz(p.token)
    db = require_db()
    _desk_on(db, biz["id"])
    from app.services import desk
    if p.id:                                   # a taught answer: forget it
        if not desk.forget(db, biz["id"], p.id):
            raise HTTPException(status_code=404, detail="Answer not found")
        return {"ok": True}
    if p.topic == "shorthand":                 # the shop's short forms: "bl = black"
        from app.services import order_match
        (db.table("businesses")
           .update({"order_desk_shorthand": order_match.parse_shorthand(p.answer)})
           .eq("id", biz["id"]).execute())
        return {"ok": True}
    try:
        desk.save_topic(db, biz["id"], p.topic, p.answer)
    except ValueError:
        raise HTTPException(status_code=400, detail="Unknown subject")
    return {"ok": True}


@router.post("/api/question/answer")
async def api_question_answer(p: _MAnswer):
    """The owner answers a customer's question; `remember` reuses the answer the
    next time the same thing is asked. No text = dismiss, nothing is sent."""
    biz = _biz(p.token)
    from app.services import desk
    try:
        out = await desk.answer_question(require_db(), biz["id"], p.id, p.answer, p.remember)
    except LookupError:
        raise HTTPException(status_code=409, detail="This question was already handled.")
    return {"ok": True, "result": out}


@router.get("/api/followups")
def api_followups(token: str = Query("")):
    """Sales follow-ups: customers who usually order by now and have not. The
    owner messages them himself; ASVA sends nothing."""
    biz = _biz(token)
    db = require_db()
    from app.services import orders
    if not orders.enabled(db, biz["id"]):
        return JSONResponse({"due": []})
    due = orders.reorder_due(db, biz["id"])
    names_by_id = {}
    ids = [d["client_id"] for d in due]
    if ids:
        for c in (db.table("clients").select("id, name, whatsapp_number")
                  .eq("business_id", biz["id"]).in_("id", ids).execute()).data or []:
            names_by_id[c["id"]] = c
    return JSONResponse({"due": [
        {"client_id": d["client_id"], "name": names_by_id[d["client_id"]].get("name"),
         "phone": names_by_id[d["client_id"]].get("whatsapp_number") or "",
         "every_days": d["every_days"], "quiet_days": d["quiet_days"],
         "usual": _inr(d["usual_amount"])}
        for d in due if d["client_id"] in names_by_id]})


@router.post("/api/order/reject")
def api_order_reject(p: _MId):
    biz = _biz(p.token)
    from app.services import orders
    if not orders.reject(require_db(), biz["id"], p.id):
        raise HTTPException(status_code=409, detail="This order was already handled.")
    return {"ok": True}


@router.post("/api/items/upload")
def api_items_upload(p: _MItems):
    """The item list for a shop not on Tally (or not keeping stock there): any
    software's item report saved as CSV. Replaces the previous upload."""
    biz = _biz(p.token)
    db = require_db()
    from app.services import order_match, orders
    if not orders.enabled(db, biz["id"]):
        raise HTTPException(status_code=409, detail="Order Desk is not switched on for this shop.")
    if len(p.csv) > 5_000_000:
        raise HTTPException(status_code=413, detail="That file is too big. Keep it under 5 MB.")
    items = order_match.parse_item_csv(p.csv)
    if not items:
        raise HTTPException(status_code=400, detail=(
            "No items found. Save the item list as CSV with a column called Item or Name."))
    n = orders.store_items(db, biz["id"], items, source="upload")
    return {"ok": True, "stored": n,
            "priced": sum(1 for i in items if i.get("rate") is not None)}


@router.get("/api/inbox")
def api_inbox(token: str = Query("")):
    """Customers who say they have paid, waiting on the owner to agree.

    In the chat this arrived as a nudge and was settled by replying PAID or
    YES, which meant scrolling back up a thread to find it. It is a list now.
    """
    _biz(token)
    from app.routers.admin import admin_payments_data
    d = admin_payments_data(token=token)
    return JSONResponse({
        "pending": d.get("pending") or [],
        "signals": d.get("pay_signals") or [],
        "deposit_ledgers": d.get("deposit_ledgers") or [],
    })


@router.post("/api/pending/confirm")
def api_pending_confirm(p: _MConfirm):
    _biz(p.token)
    from app.routers.admin import admin_pending_confirm, PendingConfirmPayload
    return admin_pending_confirm(PendingConfirmPayload(
        token=p.token, id=p.id, amount=p.amount,
        deposit_ledger=p.deposit_ledger, receipt_date=p.receipt_date))


@router.post("/api/pending/cancel")
def api_pending_cancel(p: _MId):
    _biz(p.token)
    from app.routers.admin import admin_pending_cancel, PendingCancelPayload
    return admin_pending_cancel(PendingCancelPayload(token=p.token, id=p.id))


class _MBooked(BaseModel):
    token: str
    id: str
    voucher_number: str = ""


@router.post("/api/pending/booked")
def api_pending_booked(p: _MBooked):
    """The owner's voice agent typed this claimed payment into Tally's own Receipt screen and the owner saved it
    there. Mark it posted WITHOUT queueing a post (that would book the money twice). A separate route on purpose:
    a server without it answers 404, never a confirm that posts."""
    biz = _biz(p.token)
    from app.services import receipts_queue as rq
    db = require_db()
    row = rq.get_by_id(db, biz["id"], p.id)
    if not row:
        raise HTTPException(status_code=404, detail="receipt not found")
    if row.get("status") not in ("pending", "failed"):
        return {"ok": row.get("status") == "posted", "status": row.get("status")}
    rq.mark(db, p.id, "posted", voucher_id=p.voucher_number or None)
    return {"ok": True}


class _MBillSend(BaseModel):
    token: str
    invoice_number: str
    party: str = ""


@router.post("/api/bill/send")
def api_bill_send(p: _MBillSend):
    """The owner said "bhej do" to the voice agent: send this Tally bill to its customer on WhatsApp now, instead
    of waiting for the automatic notice. Only queues it: app/jobs/bill_notice_sweep.py sends it within a minute
    through the normal path (plan limits, pacing, the shop's own number). The voice agent asks the owner first."""
    biz = _biz(p.token)
    db = require_db()
    no = (p.invoice_number or "").strip()
    if not no:
        raise HTTPException(status_code=400, detail="invoice_number is required")
    bills = []
    for col in ("tally_voucher_number", "invoice_number"):
        bills = (db.table("bills").select("id, client_id, invoice_number, amount")
                 .eq("business_id", biz["id"]).eq(col, no).limit(5).execute()).data or []
        if bills:
            break
    if not bills:
        return {"ok": False, "reason": "not_synced"}
    bill = bills[0]
    client = (db.table("clients").select("id, name, whatsapp_number")
              .eq("id", bill["client_id"]).eq("business_id", biz["id"]).limit(1).execute()).data or []
    if not client:
        return {"ok": False, "reason": "no_customer"}
    if not client[0].get("whatsapp_number"):
        return {"ok": False, "reason": "no_number", "customer": client[0].get("name") or ""}
    now = _dt.datetime.now(_dt.timezone.utc).isoformat()
    pending = (db.table("bill_notices").select("id").eq("business_id", biz["id"])
               .eq("bill_id", bill["id"]).eq("status", "pending").limit(1).execute()).data or []
    if pending:
        db.table("bill_notices").update({"send_after": now}).eq("id", pending[0]["id"]).execute()
    else:
        db.table("bill_notices").insert({"business_id": biz["id"], "client_id": bill["client_id"],
                                         "bill_id": bill["id"], "first_at": now, "send_after": now}).execute()
    return {"ok": True, "queued": True, "customer": client[0].get("name") or ""}


# ---- Tally Voice (the shop PC's voice agent) reaches its AI and sends its logs through ASVA, so no AI key ever sits on
# a shop PC and what went wrong at the counter can be read here (logs/voice/<business id>/).
# Asked in this order whatever a shop PC names, so a model change needs no update on any shop PC. 20 Dec 2026: both
# 2.5 models are past their Vertex retirement date; 3.1-flash-lite gave 2.5-flash's commands, faster and cheaper.
_VOICE_ASK = ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite"]
_VOICE_MODELS = {"gemini-2.5-flash", "gemini-2.5-flash-lite", *_VOICE_ASK}
VOICE_AI_PER_DAY = 3000
# shortcut: in-process counter, reset on restart; move to the database if the backend ever runs more than one process.
_voice_ai_used: dict = {}
# shortcut: a token is trusted for 5 minutes (saves a 0.15 s database read on every spoken command), so a revoked
# token keeps the voice working up to 5 more minutes; look it up every time if that ever matters.
_voice_shops: dict = {}


def _voice_shop(token: str) -> dict:
    import time
    hit = _voice_shops.get(token)
    if hit and hit[1] > time.monotonic():
        return hit[0]
    biz = _biz(token)
    _voice_shops[token] = (biz, time.monotonic() + 300)
    return biz


class _MVoiceAI(BaseModel):
    token: str
    model: str = _VOICE_ASK[0]
    body: dict
    # 20 Dec 2026: the voice agent sent the same audio twice to race two models, over a shop's slow upload. Now it
    # sends once; the 2nd model starts here only if the 1st has not answered in VOICE_HEDGE_S.
    models: list[str] = []
    # audio already streamed in parts while the owner spoke (/api/voice/part): the body's audio part says "__CLIP__"
    clip: str = ""
    clip_bytes: int = 0


class _MVoicePart(BaseModel):
    token: str
    clip: str
    seq: int
    pcm_b64: str


VOICE_HEDGE_S = 1.5
# shortcut: parts live in this process's memory (one uvicorn worker); move them to Redis if it ever runs more than one.
_voice_clips: dict = {}
_voice_talk: dict = {}       # business -> (its spoken commands, read when)


def _voice_talk_of(biz_id) -> dict | None:
    """This shop's spoken commands, read again every 5 minutes (a refill or a newly paid plan shows by then)."""
    import time
    hit = _voice_talk.get(biz_id)
    if not hit or time.monotonic() - hit[1] > 300:
        hit = _voice_talk[biz_id] = (_voice_plan(biz_id).get("talk"), time.monotonic())
    return hit[0]


def _voice_spend(biz_id, talk: dict) -> str | None:
    """Count one spoken command; gives what the owner should be told when this one crossed a mark."""
    import time
    from app.services import voice_quota
    now = voice_quota.spend(require_db() if talk["per"] == "month" else None, biz_id, talk)
    _voice_talk[biz_id] = (now, time.monotonic())
    return voice_quota.notice(now) if now["used"] != talk["used"] else None


async def _voice_count(biz_id, talk: dict) -> None:
    import asyncio
    from app.services import whatsapp
    try:
        said = await asyncio.to_thread(_voice_spend, biz_id, talk)
        if said:
            await whatsapp.notify_owner(biz_id, said, template_name="quota_alert")
    except Exception:
        log.exception("voice count or notice failed for %s", biz_id)


def _voice_clip_take(biz_id, clip: str, n: int) -> bytes | None:
    """The whole PCM of a streamed clip, once, if every byte arrived; None otherwise (the agent then uploads it)."""
    e = _voice_clips.pop((biz_id, clip), None)
    if not e or sum(len(b) for b in e["parts"].values()) != n:
        return None
    return b"".join(e["parts"][k] for k in sorted(e["parts"]))


def _wav16k(pcm: bytes) -> bytes:
    import io as _io
    import wave
    f = _io.BytesIO()
    with wave.open(f, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(pcm)
    return f.getvalue()


async def _voice_hedged(body: dict, models: list):
    """Every model at once, and each asked again when none has answered after VOICE_HEDGE_S; the first good answer
    wins. These are ASVA's own calls to Google: the shop uploads its clip once either way (21 Dec 2026: one model,
    the 2nd after 2 s, made a shop PC's median 1.8 s against 1.1 s for a PC asking Google itself)."""
    import asyncio
    from app.services import llm
    ask = lambda m: asyncio.create_task(llm.generate(body, vertex_model=m, studio_model=m, timeout=20))
    pending, hedged = {ask(m) for m in models}, False
    try:
        while pending:
            done, pending = await asyncio.wait(pending, timeout=None if hedged else VOICE_HEDGE_S,
                                               return_when=asyncio.FIRST_COMPLETED)
            for t in done:
                if t.result() is not None:
                    return t.result()
            if not hedged and (not done or not pending):      # slow, or every model failed: once more
                hedged = True
                pending |= {ask(m) for m in models}
        return None
    finally:
        for x in pending:
            x.cancel()


# ── Tally Voice plans (20 Dec 2026): a trial, then free (look-ups only) or with ASVA ────────
# Bills made by voice. A paying shop's bills are never capped, only how much it speaks (services/voice_quota.py).
VOICE_BILLS_A_DAY = {"trial": 20, "free": 2}
_VOICE_FREE_INTENTS = "look-ups"                    # the agent decides what free means; the bill cap is counted here
_voice_plan_lock = __import__("threading").Lock()


def _voice_plan_file(biz_id) -> str:
    import os
    return os.path.join(_voice_log_dir(biz_id), "plan.json")


def _voice_plan_data(biz_id) -> dict:
    import json
    try:
        with open(_voice_plan_file(biz_id), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _voice_plan(biz_id, today=None) -> dict:
    """{"plan": paid | trial | free, "days_left", "bills_cap", "bills_left", "talk"}; talk = the spoken commands
    (services/voice_quota.py), None = no limit. A shop paying for ASVA has the voice
    too, a shop in its ASVA trial is in the voice trial, and everyone else is on the free plan: one trial per shop.
    plan.json {"override": "paid"} is set by hand (the founders' own shops)."""
    from app.services import subscription, voice_quota
    today = today or _dt.date.today()
    with _voice_plan_lock:
        d = _voice_plan_data(biz_id)
    used = int((d.get("bills") or {}).get(today.isoformat(), 0))
    if d.get("override") == "paid":
        return {"plan": "paid", "days_left": None, "bills_cap": None, "bills_left": None}
    try:
        row = (require_db().table("businesses").select("plan_expires_on, subscription_status")
               .eq("id", biz_id).limit(1).execute().data or [{}])[0]
    except Exception:                                # could not look: never lock a paying shop over our own hiccup
        return {"plan": "paid", "days_left": None, "bills_cap": None, "bills_left": None}
    status = subscription.live_status(row.get("plan_expires_on")) if row else "suspended"
    if row and status in ("active", "grace") and row.get("subscription_status") != "trial":
        return {"plan": "paid", "days_left": None, "bills_cap": None, "bills_left": None,
                "talk": voice_quota.monthly(require_db(), biz_id)}
    if row and status in ("active", "grace"):
        left = subscription.days_left(row.get("plan_expires_on"), today)
    else:
        left = 0
    plan = "trial" if left is None or left > 0 else "free"
    cap = VOICE_BILLS_A_DAY[plan]
    return {"plan": plan, "days_left": max(0, left) if left is not None else None,
            "bills_cap": cap, "bills_left": max(0, cap - used), "talk": voice_quota.daily(biz_id, plan)}


@router.get("/api/voice/plan")
async def api_voice_plan(token: str = Query("")):
    """What this shop's voice may do today (the agent asks every 10 minutes and before each bill)."""
    import asyncio
    biz = await asyncio.to_thread(_voice_shop, token)
    return await asyncio.to_thread(_voice_plan, biz["id"])


class _MVoiceBill(BaseModel):
    token: str


@router.post("/api/voice/bill")
async def api_voice_bill(p: _MVoiceBill):
    """A bill made by voice was saved in Tally: counted against the day's cap. The bill is already in Tally, so
    this never refuses; it says what is left."""
    import asyncio
    import json
    biz = await asyncio.to_thread(_voice_shop, p.token)

    def count():
        import os
        day = _dt.date.today().isoformat()
        with _voice_plan_lock:
            d = _voice_plan_data(biz["id"])
            d["bills"] = {day: int((d.get("bills") or {}).get(day, 0)) + 1}     # today's count only
            os.makedirs(_voice_log_dir(biz["id"]), exist_ok=True)
            with open(_voice_plan_file(biz["id"]), "w", encoding="utf-8") as f:
                json.dump(d, f)
        return _voice_plan(biz["id"])
    return await asyncio.to_thread(count)


@router.post("/api/voice/part")
async def api_voice_part(p: _MVoicePart):
    """One piece of a voice clip, sent while the owner is still speaking, so letting go of the key sends almost
    nothing. Kept 2 minutes; taken once by /api/voice/ai."""
    import asyncio
    import base64
    import time
    biz = await asyncio.to_thread(_voice_shop, p.token)
    if not (0 < len(p.clip) <= 40) or not (0 <= p.seq < 4000):
        raise HTTPException(status_code=400, detail="bad part")
    try:
        raw = base64.b64decode(p.pcm_b64, validate=True)
    except ValueError:
        raise HTTPException(status_code=400, detail="bad part")
    now = time.monotonic()
    for k in [k for k, e in _voice_clips.items() if now - e["at"] > 120]:
        _voice_clips.pop(k, None)
    if len(_voice_clips) > 500:
        raise HTTPException(status_code=429, detail="too many clips")
    e = _voice_clips.setdefault((biz["id"], p.clip), {"at": now, "parts": {}})
    e["parts"][p.seq] = raw
    size = sum(len(b) for b in e["parts"].values())
    if size > 4_000_000:                               # ~2 minutes of speech: more is not one command
        _voice_clips.pop((biz["id"], p.clip), None)
        raise HTTPException(status_code=413, detail="clip too long")
    return {"bytes": size}


@router.post("/api/voice/ai")
async def api_voice_ai(p: _MVoiceAI, later: BackgroundTasks):
    """One Gemini generateContent call for the voice agent (speech to text, a sentence it could not read, the screen),
    made with ASVA's own Google Cloud access. Not charged to the shop's WhatsApp AI allowance (that one messages the
    owner at 80%); the voice has its own daily cap."""
    import asyncio
    from app.services import llm, voice_quota
    biz = await asyncio.to_thread(_voice_shop, p.token)
    if any(m not in _VOICE_MODELS for m in p.models or [p.model]):
        raise HTTPException(status_code=400, detail="unknown model")
    body = p.body
    if p.clip:
        import base64
        pcm = _voice_clip_take(biz["id"], p.clip, p.clip_bytes)
        if pcm is None:
            raise HTTPException(status_code=409, detail="clip incomplete")
        audio = base64.b64encode(_wav16k(pcm)).decode()
        slots = [part for c in body.get("contents", []) for part in c.get("parts", [])
                 if (part.get("inline_data") or {}).get("data") == "__CLIP__"]
        if not slots:
            raise HTTPException(status_code=400, detail="no audio slot")
        for part in slots:
            part["inline_data"]["data"] = audio
    key = (biz["id"], _dt.date.today())
    talk = await asyncio.to_thread(_voice_talk_of, biz["id"])
    voiced = any("audio" in str((part.get("inline_data") or {}).get("mime_type")) for c in body.get("contents", [])
                 for part in c.get("parts", []))
    if voiced and talk and talk["left"] <= 0:
        raise HTTPException(status_code=429, detail="spoken commands used up")
    if _voice_ai_used.get(key, 0) >= VOICE_AI_PER_DAY:
        raise HTTPException(status_code=429, detail="voice AI limit for today reached")
    _voice_ai_used[key] = _voice_ai_used.get(key, 0) + 1
    data = await _voice_hedged(body, _VOICE_ASK)
    if data is None:
        raise HTTPException(status_code=503, detail="AI not reachable")
    if voiced and talk and voice_quota.spoke(data):
        later.add_task(_voice_count, biz["id"], talk)        # after the answer has gone: nobody waits for the count
    return data


# ── Tally Voice straight to Google (21 Dec 2026): a shop PC asked through ASVA took 1.8 s (median) against 1.1 s
# for a PC asking Google itself. ASVA hands out a short pass for a Google identity that may only call the AI models
# (ASVA_VOICE_SA, granted Vertex AI User and nothing else); never this server's own identity. The PC counts each
# spoken command here; a shop out of commands gets no new pass (one already given lasts its last minutes).
import logging as _logging  # noqa: E402
log = _logging.getLogger(__name__)   # also used by _voice_count above (was never defined)
_voice_pass: dict = {"token": "", "until": 0.0}
VOICE_PASS_S = 900       # a shop cut off (unpaid, removed, out of commands) loses the voice within this; renewed by itself


async def _voice_pass_mint() -> dict | None:
    import os
    import time
    import httpx
    from app.services import llm
    sa = os.environ.get("ASVA_VOICE_SA", "")
    if not sa and os.path.exists(".env"):                 # .env reaches settings, not os.environ
        from dotenv import dotenv_values
        sa = dotenv_values(".env").get("ASVA_VOICE_SA") or ""
    if not sa:
        return None
    if _voice_pass["until"] - time.time() > 300:             # one pass serves every shop: the same identity
        return dict(_voice_pass)
    own = await llm._metadata_token()
    if not own:
        return None
    try:
        async with httpx.AsyncClient(timeout=5) as http:
            r = await http.post(f"https://iamcredentials.googleapis.com/v1/projects/-/serviceAccounts/{sa}:generateAccessToken",
                                headers={"Authorization": f"Bearer {own}"},
                                json={"scope": ["https://www.googleapis.com/auth/cloud-platform"], "lifetime": f"{VOICE_PASS_S}s"})
        if r.status_code != 200:
            log.warning("voice pass: %s %s", r.status_code, r.text[:200])
            return None
        _voice_pass.update(token=r.json()["accessToken"], until=time.time() + VOICE_PASS_S)
        return dict(_voice_pass)
    except Exception:
        log.exception("voice pass")
        return None


@router.get("/api/voice/pass")
async def api_voice_pass(token: str = Query("")):
    """{"project", "token", "expires_in", "models"} for the PC to ask Google itself; 404 when not set up here (the
    PC then asks through /api/voice/ai as before), 429 when the shop's spoken commands are used up."""
    import asyncio
    import time
    from app.config import settings
    biz = await asyncio.to_thread(_voice_shop, token)
    talk = await asyncio.to_thread(_voice_talk_of, biz["id"])
    if talk and talk["left"] <= 0:
        raise HTTPException(status_code=429, detail="spoken commands used up")
    got = await _voice_pass_mint()
    if not got:
        raise HTTPException(status_code=404, detail="no voice pass here")
    return {"project": settings.vertex_project, "token": got["token"], "expires_in": int(got["until"] - time.time()),
            "models": _VOICE_ASK}


class _MVoiceHeard(BaseModel):
    token: str


@router.post("/api/voice/heard")
async def api_voice_heard(p: _MVoiceHeard, later: BackgroundTasks):
    """A spoken command the PC heard through Google itself: counted like one asked through /api/voice/ai."""
    import asyncio
    biz = await asyncio.to_thread(_voice_shop, p.token)
    talk = await asyncio.to_thread(_voice_talk_of, biz["id"])
    if talk:
        later.add_task(_voice_count, biz["id"], talk)
    return {"ok": True, "left": (talk or {}).get("left")}


class _MVoiceLog(BaseModel):
    token: str
    lines: list[str] = []
    shot_png_b64: str = ""


def _voice_log_dir(biz_id) -> str:
    import os
    import re
    root = os.environ.get("ASVA_VOICE_LOGS") or os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "logs", "voice")
    return os.path.join(root, re.sub(r"[^0-9A-Za-z-]", "", str(biz_id)) or "unknown")


@router.post("/api/voice/log")
def api_voice_log(p: _MVoiceLog):
    """The voice agent's own log lines (and the screen where it stopped), appended for this shop only."""
    import base64
    import os
    biz = _biz(p.token)
    if len(p.lines) > 500 or len(p.shot_png_b64) > 3_000_000:
        raise HTTPException(status_code=413, detail="too much at once")
    d = _voice_log_dir(biz["id"])
    os.makedirs(os.path.join(d, "shots"), exist_ok=True)
    f = os.path.join(d, "log.jsonl")
    if os.path.exists(f) and os.path.getsize(f) > 20_000_000:
        os.replace(f, f + ".1")                       # keeps the newest ~40 MB
    with open(f, "a", encoding="utf-8") as out:
        for ln in p.lines:
            out.write(ln[:8000].replace("\r", " ").replace("\n", " ") + "\n")
    if p.shot_png_b64:
        try:
            raw = base64.b64decode(p.shot_png_b64, validate=True)
        except ValueError:
            raise HTTPException(status_code=400, detail="bad screenshot")
        if not raw.startswith(b"\x89PNG"):
            raise HTTPException(status_code=400, detail="bad screenshot")
        shots = os.path.join(d, "shots")
        with open(os.path.join(shots, _dt.datetime.utcnow().strftime("%Y%m%d-%H%M%S-%f") + ".png"), "wb") as out:
            out.write(raw)
        for old in sorted(os.listdir(shots))[:-30]:
            os.remove(os.path.join(shots, old))
    return {"stored": len(p.lines)}


class _MVoiceMemory(BaseModel):
    token: str
    data: dict


def _voice_memory_file(biz_id) -> str:
    import os
    return os.path.join(_voice_log_dir(biz_id), "memory.json")


@router.get("/api/voice/memory")
def api_voice_memory(token: str = Query("")):
    """The shop's learnt words, picks and ways of asking, as its voice agent last sent them ({} if none yet)."""
    import json
    import os
    biz = _biz(token)
    f = _voice_memory_file(biz["id"])
    if not os.path.exists(f):
        return {}
    with open(f, encoding="utf-8") as fh:
        return json.load(fh)


@router.post("/api/voice/memory")
def api_voice_memory_put(p: _MVoiceMemory):
    """Kept for this shop only, so a reinstall or a second PC starts with what the voice agent learnt."""
    import json
    import os
    biz = _biz(p.token)
    text = json.dumps(p.data, ensure_ascii=False)
    if len(text) > 2_000_000:
        raise HTTPException(status_code=413, detail="too much at once")
    f = _voice_memory_file(biz["id"])
    os.makedirs(os.path.dirname(f), exist_ok=True)
    with open(f + ".tmp", "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(f + ".tmp", f)
    return {"stored": True}


# ── Link the shop's WhatsApp from the phone itself ──────────────────────────
# The desktop app used to be the only place with the QR. A phone cannot scan its
# own screen, so the phone gets WhatsApp's "link with phone number" code for the
# shop's own number (the QR is still returned, for when the app is open on a PC).
@router.get("/api/wa")
def api_wa(token: str = Query("")):
    _biz(token)
    from app.routers.admin import admin_whatsapp_status
    return admin_whatsapp_status(token=token)


class _MTok(BaseModel):
    token: str


@router.post("/api/wa/start")
def api_wa_start(p: _MTok):
    from app.services import wa_server
    biz = _biz(p.token)
    return {"ok": True, "port": wa_server.request_server(require_db(), biz["id"])}


@router.post("/api/wa/code")
def api_wa_code(p: _MTok):
    """The 8-character code to type in WhatsApp > Linked devices > Link with phone number."""
    import httpx
    from app.services import wa_server
    from app.services.license import normalize_wa_number
    biz = _biz(p.token)
    row = (require_db().table("businesses").select("whatsapp_number, wa_port")
           .eq("id", biz["id"]).limit(1).execute()).data or [{}]
    number, port = normalize_wa_number(row[0].get("whatsapp_number") or ""), row[0].get("wa_port")
    if not port:
        raise HTTPException(status_code=409, detail="WhatsApp is still starting. Try again in a moment.")
    if not number:
        raise HTTPException(status_code=400, detail="This shop has no WhatsApp number saved.")
    try:
        r = httpx.post(f"{wa_server.child_url(int(port))}/api/wa/pair-code", json={"phone": number},
                       headers=wa_server._headers(), timeout=25.0)
        body = r.json() if r.status_code == 200 else {}
    except Exception:
        body = {}
    if body.get("ok") and body.get("code"):
        c = str(body["code"]).upper()
        return {"code": c[:4] + "-" + c[4:] if len(c) == 8 else c, "number": number}
    why = {"connected": "Your WhatsApp is already linked.",
           "not_ready": "WhatsApp is still starting. Try again in a moment."}.get(body.get("error"))
    raise HTTPException(status_code=409 if why else 503, detail=why or "Could not get a code. Try again.")


class _MLogin(BaseModel):
    code: str = Field(min_length=6, max_length=20)


@router.post("/api/login")
def api_login(p: _MLogin):
    """Trade a one-time login code (from the WhatsApp link, or typed) for this phone's session. The code is spent
    here, so the link in the chat opens nothing a second time."""
    from app.services import pairing
    try:
        out = pairing.redeem(require_db(), p.code)
    except pairing.PairingError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"token": out["agent_token"], "business_name": out.get("business_name") or ""}


@router.post("/api/setup-code")
def api_setup_code(p: _MTok):
    """A one-use code that links a new Tally computer to this shop (Tally Voice's installer asks for it).
    The phone already holds the shop's token, so this hands out nothing it could not already do. The live
    code is reused, so pressing again shows the same one."""
    from app.services import pairing
    biz = _biz(p.token)
    db = require_db()
    c = pairing.active_code(db, biz["id"]) or pairing.mint(db, biz["id"], note="phone")
    return {"code": c["code_display"], "valid": "24 hours"}


@router.post("/api/signal/dismiss")
def api_signal_dismiss(p: _MId):
    _biz(p.token)
    from app.routers.admin import admin_pay_signal_dismiss, PaySignalPayload
    return admin_pay_signal_dismiss(PaySignalPayload(token=p.token, id=p.id))


EVENING_HOUR = 20       # from 8 pm the day's result comes first in the app


@router.get("/api/checkpoint")
def api_checkpoint(token: str = Query("")):
    """Today's list before it goes out: each party with the bills behind the amount, and who is held.

    This is the morning message, as a screen: the owner unticks who has already paid, and does nothing for the
    rest, which go at the shop's reminder hour."""
    import asyncio
    from app.jobs import reminder_checkpoint as job
    from app.jobs.reminder_sweep import _biz_hour
    from app.services import checkpoint, license as lic, subscription as subs
    biz = _biz(token)
    db, bid, now = require_db(), biz["id"], _dt.datetime.now(IST)
    checkpoint.app_opened(bid)
    full = {**biz, **(((db.table("businesses").select(job.BIZ_COLS).eq("id", bid).limit(1).execute()).data or [{}])[0] or {})}
    hour = _biz_hour(full)
    cp = checkpoint.get_today(db, bid)
    if (cp is None and checkpoint.in_app(bid) and 6 <= now.hour < hour and full.get("reminders_enabled")
            and subs.effective_status(full.get("plan_expires_on")) != "suspended" and not lic.is_dormant(full)):
        due = asyncio.run(job._due_parties(db, full, now.date()))   # opened before the hourly job got there
        if due and checkpoint.set_today(db, bid, due):
            cp = {"items": due, "held": []}
    cp = cp or {}
    held = set(cp.get("held") or [])
    ids = [it.get("client_id") or it.get("id") for it in cp.get("items") or []]
    bills: dict = {}
    for i in range(0, len(ids), 40):
        for b in (db.table("bills").select("client_id, due_date")
                  .eq("business_id", bid).in_("client_id", ids[i:i + 40])
                  .in_("status", ["pending", "partial", "overdue"]).execute()).data or []:
            bills.setdefault(b.get("client_id"), []).append(b)
    from app.services.batches import batch_hour, resolve_batch
    group: dict = {}
    for i in range(0, len(ids), 40):
        for c in (db.table("clients").select("id, reminder_batch").eq("business_id", bid)
                  .in_("id", ids[i:i + 40]).execute()).data or []:
            group[c["id"]] = c.get("reminder_batch")
    why = _notes_today(db, bid, list(held))
    missed = {r["client_id"]: str(r.get("promise_date") or "")[:10] for r in promises.recently_broken(db, 7)
              if r.get("business_id") == bid and r.get("promise_date")}
    items = []
    for cid, it in zip(ids, cp.get("items") or []):
        mine = bills.get(cid) or []
        items.append({
            "client_id": cid,
            "name": names.clean_display(it.get("name") or "") or "(unnamed)",
            "amount": _inr(it.get("amount") or 0), "amt": float(it.get("amount") or 0),
            "late": max([_overdue_days(b.get("due_date"), now.date()) for b in mine] or [0]),
            "bills": len(mine),                       # the bills themselves are on the party's page
            "why": why.get(cid) or "", "missed": missed.get(cid) or "",
            "held": cid in held, "hour": batch_hour(full, resolve_batch(full, group.get(cid))),
        })
    hour = min([i["hour"] for i in items if i["hour"] > now.hour] or [i["hour"] for i in items] or [hour])
    items.sort(key=lambda i: not i["missed"])     # a promise just broken comes first; the rest stay biggest x oldest
    # the time of the next reminders
    return JSONResponse({"open": bool(cp), "items": items, "held": sum(1 for i in items if i["held"]),
                         "now": now.hour, "hour": hour, "gone": now.hour >= hour, "evening": now.hour >= EVENING_HOUR,
                         "list_hour": max(0, hour - 1), "reminders_on": bool(full.get("reminders_enabled"))})


@router.post("/api/hold")
def api_hold(p: _MHold):
    """Skip today's reminder for a party who has already paid, or put it back (on=false). Nothing is marked paid
    and nothing is written to Tally: the party simply comes back on its next cadence day."""
    biz = _biz(p.token)
    from app.services import checkpoint
    db = require_db()
    if p.all:
        return JSONResponse({"ok": True, "held": checkpoint.hold_all(db, biz["id"])})
    if not p.client_id:
        raise HTTPException(status_code=400, detail="Pick a party to hold.")
    if not checkpoint.hold(db, biz["id"], p.client_id, p.on):
        raise HTTPException(status_code=409, detail="Today's list is not ready yet.")
    return JSONResponse({"ok": True, "held": 1})


@router.get("/api/day")
def api_day(token: str = Query("")):
    """How today went: money received, bills made, promises given. The evening message, as a screen."""
    from app.jobs.eod_digest import todays_bills
    biz = _biz(token)
    db, bid = require_db(), biz["id"]
    day = _dt.datetime.now(IST).date()
    got = (db.table("tally_receipts").select("client_id, amount").eq("business_id", bid)
           .eq("receipt_date", day.isoformat()).execute()).data or []
    made = todays_bills((db.table("bills").select("amount, client_id, invoice_number, tally_voucher_number")
                         .eq("business_id", bid).eq("invoice_date", day.isoformat()).execute()).data or [])

    def given_today(r):
        try:
            t = _dt.datetime.fromisoformat(str(r.get("created_at")).replace("Z", "+00:00"))
            return (r.get("kind") or "promise") == "promise" and t.astimezone(IST).date() == day
        except (TypeError, ValueError):
            return False
    said = [r for r in promises.open_for_business(db, bid) if given_today(r)]
    ids = sorted({r["client_id"] for r in got + made + said if r.get("client_id")})
    who: dict = {}
    for i in range(0, len(ids), 40):
        who.update({c["id"]: names.clean_display(c.get("name") or "") for c in
                    (db.table("clients").select("id, name").in_("id", ids[i:i + 40]).execute()).data or []})

    def rows(src, amount):
        by: dict = {}
        for r in src:
            by[r.get("client_id")] = by.get(r.get("client_id"), 0) + float(r.get(amount) or 0)
        return [{"client_id": c, "name": who.get(c) or "Cash", "amount": _inr(a)}
                for c, a in sorted(by.items(), key=lambda kv: -kv[1])]
    since = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=30)).isoformat()
    last: dict = {}                                # the follow-up each payment of today came after
    payers = sorted({r["client_id"] for r in got if r.get("client_id")})
    if payers:
        from app.services.followup import WENT
        for m in (db.table("messages").select("client_id, created_at").eq("business_id", bid).eq("type", "reminder")
                  .neq("template_name", "cadence_marker").in_("delivery_status", WENT).in_("client_id", payers[:100])
                  .gte("created_at", since).order("created_at", desc=True).limit(1000).execute()).data or []:
            last.setdefault(m["client_id"], (day - _dt.datetime.fromisoformat(
                str(m["created_at"]).replace("Z", "+00:00")).astimezone(IST).date()).days)
    from app.services import checkpoint
    cp = checkpoint.get_today(db, bid) or {}
    skipped = [i for i in cp.get("items") or [] if i.get("id") in set(cp.get("held") or [])]
    why = _notes_today(db, bid, skipped)
    return JSONResponse({
        "skipped": [{"client_id": i["id"], "name": names.clean_display(i.get("name") or "") or "(unnamed)",
                     "why": why.get(i["id"]) or ""} for i in skipped],
        "received": [{**r, "after": last.get(r["client_id"])} for r in rows(got, "amount")], "received_total": _inr(sum(float(r.get("amount") or 0) for r in got)),
        "bills": rows(made, "amount"), "bills_n": len(made),
        "bills_total": _inr(sum(float(r.get("amount") or 0) for r in made)),
        "promised": [{"client_id": r["client_id"], "name": who.get(r["client_id"]) or "A customer",
                      "by": str(r.get("promise_date") or r.get("hold_until") or "")[:10]} for r in said]})


@router.get("/api/names")
def api_names(token: str = Query("")):
    """Every party's name, for picking who a new bill is for and for finding a spoken name."""
    biz = _biz(token)
    db, out = require_db(), []
    while True:                                            # 1,000 rows at a time is all the database gives
        page = (db.table("clients").select("id, name, excluded").eq("business_id", biz["id"])
                .is_("archived_at", "null").order("id").range(len(out), len(out) + 999).execute()).data or []
        out += page
        if len(page) < 1000:
            break
    return JSONResponse({"parties": sorted(
        ({"id": c["id"], "name": names.clean_display(c.get("name") or "") or "(unnamed)"} for c in out),
        key=lambda c: c["name"].lower())})


@router.post("/api/photo-bill")
async def api_photo_bill(p: _MPhoto):
    """Read a bill from a photo. The camera is on the phone, so this is the
    one thing the chat did that the phone had the better claim to."""
    biz = _biz(p.token)
    from app.services import bot, ocr
    if not ocr.is_configured():
        return JSONResponse({"ok": False,
                             "detail": "Photo bills are not set up on this shop."})
    await bot._handle_photo_bill({"id": biz["id"],
                                  "business_name": biz.get("business_name") or ""},
                                 p.image_b64, p.image_type)
    pb = await bot._latest_pending_photo_bill(biz["id"])
    if not pb:
        return JSONResponse({"ok": False,
                             "detail": "Could not read that photo. Try again in "
                                       "good light, straight from above."})
    return JSONResponse({"ok": True, "read": {
        "party_name": pb.get("party_name") or "",
        "phone": pb.get("phone") or "",
        "amount": pb.get("amount"),
        "bill_number": pb.get("bill_number") or "",
        "bill_date": str(pb.get("bill_date") or "")[:10],
    }})


@router.post("/api/photo-bill/save")
async def api_photo_bill_save(p: _MPhotoSave):
    """Confirm the reading (after any edits) and create the bill."""
    biz = _biz(p.token)
    from app.services import bot
    db = require_db()
    patch = {}
    for k in ("party_name", "bill_number"):
        v = (getattr(p, k, "") or "").strip()
        if v:
            patch[k] = v
    if p.amount is not None:
        patch["amount"] = p.amount
    if p.bill_date:
        patch["bill_date"] = p.bill_date
    if p.phone is not None:
        # A misread digit on a new party's bill sends it to a stranger, so the
        # owner sees the number and it is checked like every other number.
        if p.phone.strip() and not bot._normalize_phone(p.phone):
            raise HTTPException(status_code=400, detail="Enter the 10 digit mobile number.")
        patch["phone"] = bot._normalize_phone(p.phone)
    if patch:
        db.table("photo_bills").update(patch).eq(
            "business_id", biz["id"]).eq("status", "pending").execute()
    msg = await bot._confirm_photo_bill({"id": biz["id"],
                                         "business_name": biz.get("business_name") or "",
                                         "plan": biz.get("plan") or "starter"},
                                        fix_name="Type the full name as it is in Tally.")
    if not msg.startswith("Bill created"):          # _confirm_photo_bill's only success
        raise HTTPException(status_code=400, detail=msg)
    return JSONResponse({"ok": True, "message": msg})


@router.get("/api/today")
def api_today(token: str = Query("")):
    """The morning brief, built by the SAME function that writes the good
    morning WhatsApp message (services/today.build_today).

    This matters more than it looks. The owner reads a message at 8am naming
    six parties, opens the app, and has to see those six parties. Two lists
    built two ways drift apart within a week and the app stops being trusted.
    """
    biz = _biz(token)
    db = require_db()
    row = (db.table("businesses")
           .select("id, business_name, setup_problem, last_tally_sync_at, "
                   "wa_ready, wa_checked_at, wa_transport, wa_linked_at")
           .eq("id", biz["id"]).limit(1).execute()).data or [{}]
    full = {**biz, **(row[0] or {})}
    from app.services import today as today_svc
    snap = today_svc.build_today(db, biz["id"], full)
    # What the brief cannot know: whether this shop has pointed ASVA at anyone
    # yet, and whether each named party is actually being chased.
    flags = (db.table("clients")
             .select("id, reminders_enabled, excluded, reminder_anchor")
             .eq("business_id", biz["id"]).is_("archived_at", "null").execute()).data or []
    on = {c["id"] for c in flags if c.get("reminders_enabled") and not c.get("excluded")}
    from app.services import shortlist
    st = shortlist.stage(flags)
    for row_ in snap.get("chase") or []:
        row_["reminders_on"] = row_.get("client_id") in on
    snap["reminders_on_count"] = len(on)
    snap["stage"] = st["what"]
    snap["stage_on"] = st["on"]
    snap["tally_synced"] = _tally_ago(db, biz["id"])
    snap["sent_today"], snap["sent_names"] = _sent_today(db, biz["id"])
    snap["wa"] = _wa_health(full)
    from app.jobs.reminder_sweep import _biz_hour
    row = (db.table("businesses").select("*").eq("id", biz["id"]).limit(1).execute().data or [{}])[0]
    snap["payment_replies"], snap["remind_hour"] = row.get("payment_replies"), _biz_hour(row)  # None before migration 079
    return JSONResponse(snap)


def _wa_health(biz: dict) -> dict:
    """Is the shop's WhatsApp actually able to send right now?

    The phone could show a crore outstanding and a tidy chase list while
    nothing had left the building for a week, because nothing on any phone
    screen said the number was disconnected. Stale checks are reported as
    unknown rather than guessed at.
    """
    ready = biz.get("wa_ready")
    checked = biz.get("wa_checked_at")
    fresh = False
    if checked:
        try:
            t = _dt.datetime.fromisoformat(str(checked).replace("Z", "+00:00"))
            fresh = (_dt.datetime.now(_dt.timezone.utc) - t).total_seconds() < 45 * 60
        except (TypeError, ValueError):
            fresh = False
    state = "unknown"
    if fresh and ready is True:
        state = "up"
    elif fresh and ready is False:
        state = "down"
    elif not checked and not biz.get("wa_linked_at"):
        state = "new"          # never linked anywhere: nothing can go out until the owner links it (Setup)
    return {"state": state, "transport": biz.get("wa_transport") or "laptop"}


def _sent_today(db, bid: str) -> tuple[int, list[str]]:
    """How many reminders left today, and to whom: the chat's SENT, so the
    owner can catch a wrong send before a customer complains. Cadence markers
    are bookkeeping rows and never count."""
    from app.services import bot
    try:
        delivered, _, _ = bot.sent_today(db, bid)
    except Exception:
        return 0, []
    return sum(delivered.values()), [names.clean_display(n) or n for n in sorted(delivered)]


@router.post("/api/payment-replies")
def api_payment_replies(p: _MOn):
    """The owner's switch: ASVA answers replies to reminders with fixed words, or stays silent (services/pay_answers.py)."""
    biz = _biz(p.token)
    require_db().table("businesses").update({"payment_replies": bool(p.on)}).eq("id", biz["id"]).execute()
    return {"ok": True, "on": bool(p.on)}


class _MCalled(BaseModel):
    token: str
    client_id: str
    by: str


@router.post("/api/called")
def api_called(p: _MCalled):
    """The owner phoned them and they gave a date: reminders wait until then, like a promise made on WhatsApp."""
    biz, db = _biz(p.token), require_db()
    today = _dt.datetime.now(IST).date()
    try:
        day = _dt.date.fromisoformat(p.by[:10])
    except ValueError:
        day = None
    if not day or not today <= day <= today + _dt.timedelta(days=90):
        raise HTTPException(status_code=400, detail="Pick a date in the next 90 days.")
    if not (db.table("clients").select("id").eq("id", p.client_id).eq("business_id", biz["id"]).limit(1).execute()).data:
        raise HTTPException(status_code=404, detail="Party not found")
    if not promises.told(db, biz["id"], p.client_id, day, "told you on a call", "call"):
        raise HTTPException(status_code=500, detail="Could not save the date.")
    return {"ok": True}


class _MNote(BaseModel):
    token: str
    client_id: str
    text: str
    why: str = "call"


@router.post("/api/note")
async def api_note(p: _MNote):
    """The owner writes, in any words, what a customer said or why they are not reminded today. A day in it becomes a
    promise and reminders wait for it; "they paid" asks for the amount; anything else is kept as a note."""
    from app.services import ai_budget, intent, reply_rules
    biz, db, text = _biz(p.token), require_db(), " ".join((p.text or "").split())[:300]
    if not text:
        raise HTTPException(status_code=400, detail="Write a few words first.")
    if not (db.table("clients").select("id").eq("id", p.client_id).eq("business_id", biz["id"]).limit(1).execute()).data:
        raise HTTPException(status_code=404, detail="Party not found")
    db.table("party_notes").insert({"business_id": biz["id"], "client_id": p.client_id, "body": text,
                                    "why": "skip" if p.why == "skip" else "call"}).execute()
    try:
        with ai_budget.scope(biz["id"], p.client_id):
            v = reply_rules.match(text) or await intent.classify(text) or {}
    except Exception:
        v = {}                                    # the note is saved; only the reading of it failed
    if float(v.get("confidence") or 0) >= 0.7:
        if v.get("intent") == "promise" and v.get("promise_date"):
            day = _dt.date.fromisoformat(v["promise_date"])
            if day <= _dt.datetime.now(IST).date() + _dt.timedelta(days=90) and promises.told(
                    db, biz["id"], p.client_id, day, text, "call"):
                return {"ok": True, "kind": "promise", "by": day.isoformat()}
        if v.get("intent") == "paid_claim":
            return {"ok": True, "kind": "paid", "amount": v.get("amount")}
    return {"ok": True, "kind": "note"}


def _notes_today(db, bid: str, ids: list) -> dict:
    """{client_id: why the owner skipped them today}. Empty before migration 079."""
    midnight = _dt.datetime.now(IST).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(_dt.timezone.utc)
    try:
        rows = (db.table("party_notes").select("client_id, body, created_at").eq("business_id", bid).eq("why", "skip")
                .gte("created_at", midnight.isoformat()).order("created_at").execute()).data or [] if ids else []
        return {r["client_id"]: r["body"] for r in rows}
    except Exception:
        return {}


class _MHour(BaseModel):
    token: str
    hour: int


@router.post("/api/remind-time")
def api_remind_time(p: _MHour):
    """When reminders go by themselves. Groups that went at the shop's main time move with it; a group with its own
    different time keeps it (set on the computer)."""
    from app.config import settings
    from app.jobs.reminder_sweep import _biz_hour
    from app.services.batches import batch_hour, get_batches
    first, last = settings.send_window_start_hour, settings.send_window_end_hour - 1
    if not first <= p.hour <= last:
        raise HTTPException(status_code=400, detail="Pick a time between 9 am and 7 pm.")
    biz, db = _biz(p.token), require_db()
    full = ((db.table("businesses").select("id, reminder_hour, reminder_batches").eq("id", biz["id"]).limit(1)
             .execute()).data or [{}])[0]
    old, groups = _biz_hour(full), get_batches(full)
    row: dict = {"reminder_hour": p.hour}
    if full.get("reminder_batches"):
        row["reminder_batches"] = [{**b, "hour": p.hour} if batch_hour(full, b) == old else b for b in groups]
    db.table("businesses").update(row).eq("id", biz["id"]).execute()
    return {"ok": True, "hour": _biz_hour({**full, **row})}


@router.get("/api/push/key")
def api_push_key():
    from app.services import push
    return {"key": push.public_key()}


@router.post("/api/push/on")
def api_push_on(p: _MPush):
    """This phone wants the morning list and the evening result."""
    from app.services import push
    biz = _biz(p.token)
    if not push.add(require_db(), biz["id"], p.endpoint):
        raise HTTPException(status_code=400, detail="This phone cannot get alerts.")
    return {"ok": True}


@router.post("/api/push/off")
def api_push_off(p: _MPush):
    from app.services import push
    _biz(p.token)
    push.remove(require_db(), p.endpoint)
    return {"ok": True}


@router.post("/api/push/next")
def api_push_next(p: _MEndpoint):
    """The phone's worker was rung and asks what to show. Its own address is the only key; nothing else is returned."""
    from app.services import push
    return JSONResponse(push.next_note(require_db(), p.endpoint), headers={"Cache-Control": "no-store"})


@router.get("/api/money")
def api_money(token: str = Query("")):
    """Recovered, coming in, and every promise still open. The three money
    questions an owner asks away from his desk."""
    biz = _biz(token)
    db = require_db()
    bid = biz["id"]
    today = _dt.datetime.now(IST).date()
    pf = proof.build_proof(db, bid, today)
    from app.services import forecast
    f = forecast.cash_in_forecast(db, bid, horizon_days=7, today=today)
    rows = promises.open_for_business(db, bid)
    cids = [r.get("client_id") for r in rows if r.get("client_id")]
    nm = {}
    if cids:
        for i in range(0, len(cids), 100):
            for c in (db.table("clients").select("id, name")
                      .eq("business_id", bid).in_("id", cids[i:i + 100])
                      .execute()).data or []:
                nm[c["id"]] = names.clean_display(c.get("name") or "")
    return JSONResponse({
        "recovered_this_month": _inr(pf["recovered_this_month"]),
        "recovered_month": pf["month"],
        "after_reminder": _inr((pf.get("after_reminder") or {}).get("amount") or 0),
        "after_reminder_n": (pf.get("after_reminder") or {}).get("customers") or 0,
        "recovered_last_month": _inr(pf.get("recovered_last_month") or 0),
        "billed_this_month": _inr(pf.get("billed_this_month") or 0),
        "collected_pct": pf.get("collected_pct"),
        "after_followup": _inr((pf.get("after_reminder") or {}).get("followup") or 0),
        "after_days": (pf.get("after_reminder") or {}).get("days"),
        "coming_total": _inr(f["total"]),
        "coming_promised": _inr(f["promised"]),
        "coming_due": _inr(f["due_soon"]),
        "coming_days": f["horizon_days"],
        "promises": [{
            "client_id": r.get("client_id"),
            "name": nm.get(r.get("client_id")) or "(unnamed)",
            "kind": r.get("kind") or "",
            "promise_date": str(r.get("promise_date") or "")[:10],
            "hold_until": str(r.get("hold_until") or "")[:10],
            "said": r.get("raw_text") or "",
        } for r in rows],
    })


@router.get("/api/picks")
def api_picks(token: str = Query(""), n: int = Query(10)):
    """Who to chase first: worst money, longest stuck, that ASVA is ignoring."""
    biz = _biz(token)
    db = require_db()
    from app.services import shortlist
    today = _dt.datetime.now(IST).date()
    clients = (db.table("clients")
               .select("id, name, whatsapp_number, reminders_enabled, excluded")
               .eq("business_id", biz["id"]).is_("archived_at", "null")
               .execute()).data or []
    bills = (db.table("bills").select("client_id, outstanding, due_date")
             .eq("business_id", biz["id"])
             .in_("status", ["pending", "partial", "overdue"]).execute()).data or []
    totals: dict = {}
    overdue: dict = {}
    for b in bills:
        cid = b.get("client_id")
        if not cid:
            continue
        totals[cid] = totals.get(cid, Decimal(0)) + Decimal(str(b.get("outstanding") or 0))
        od = _overdue_days(b.get("due_date"), today)
        if od > 0:
            overdue[cid] = max(overdue.get(cid, 0), od)
    want = max(1, min(int(n or 10), 50))
    return JSONResponse({"picks": [{
        "id": r["id"],
        "name": names.clean_display(r["name"]) or "(unnamed)",
        "outstanding": _inr(r["amount"]),
        "days": r["days"],
    } for r in shortlist.rank(clients, totals, overdue)[:want]]})


@router.get("/qr")
def phone_link_qr(token: str = Query("")):
    """A QR the desktop app shows so the owner scans it to open their OWN phone
    app - it encodes /m?token=<their token>, so the phone lands already linked to
    their shop's live data. Token is verified first, so this is not an open QR
    maker."""
    _biz(token)                       # 401s on a bad token
    import base64
    from fastapi.responses import Response
    from app.config import settings
    from app.services import upi
    base = (settings.public_base_url or "https://app.tryasva.com").rstrip("/")
    b64 = upi.qr_png_base64(f"{base}/m?token={token}")
    if not b64:
        raise HTTPException(status_code=503, detail="QR not available")
    return Response(content=base64.b64decode(b64), media_type="image/png",
                    headers={"Cache-Control": "no-store"})


# ── PWA shell + manifest + service worker ───────────────────────────────────
@router.get("/manifest.webmanifest")
def manifest():
    return JSONResponse({
        "name": "ASVA", "short_name": "ASVA", "start_url": "/m",
        "display": "standalone", "background_color": "#f4f5f2",
        "theme_color": "#ffffff",
        # The real ASVA mark, already served by the site router on this host.
        # It was a hand-drawn green chevron, which is what owners would have
        # had sitting on their home screen.
        "icons": [
            {"src": "/logo.png", "sizes": "512x512", "type": "image/png",
             "purpose": "any"},
            {"src": "/logo.png", "sizes": "512x512", "type": "image/png",
             "purpose": "maskable"},
        ],
    }, media_type="application/manifest+json")


@router.get("/icon.svg")
def icon():
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
           '<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
           '<stop offset="0" stop-color="#12a150"/><stop offset="1" stop-color="#0a7d33"/>'
           '</linearGradient></defs>'
           '<rect width="100" height="100" rx="24" fill="#0f1512"/>'
           '<path d="M50 24 L72 74 H61 L50 47 L39 74 H28 Z" fill="url(#g)"/></svg>')
    return PlainTextResponse(svg, media_type="image/svg+xml")


@router.get("/sw.js")
def service_worker():
    # Offline shell, network FIRST.
    #
    # The first version of this cached /m and served it cache-first forever
    # under a cache name that never changed, so an owner who had opened the app
    # once would keep the old screen through every deploy. A collections app
    # that cannot be updated is worse than one that needs the network: the shell
    # is now fetched fresh when there is a connection and only falls back to the
    # copy on disk when there is not.
    js = (
        "const C='asva-m-v2';"
        "self.addEventListener('install',e=>{self.skipWaiting();"
        "e.waitUntil(caches.open(C).then(c=>c.addAll(['/m'])))});"
        "self.addEventListener('activate',e=>{e.waitUntil("
        "caches.keys().then(k=>Promise.all(k.filter(n=>n!==C).map(n=>caches.delete(n))))"
        ".then(()=>self.clients.claim()))});"
        "self.addEventListener('fetch',e=>{const u=new URL(e.request.url);"
        "if(u.pathname.startsWith('/m/api')){return;}"          # never cache data
        "if(e.request.method!=='GET'){return;}"
        "e.respondWith(fetch(e.request).then(r=>{"
        "const c=r.clone();caches.open(C).then(x=>x.put(e.request,c));return r;"
        "}).catch(()=>caches.match(e.request)))});"
    )
    from app.services import push
    return PlainTextResponse(js + push.WORKER_JS, media_type="application/javascript",
                             headers={"Cache-Control": "no-store"})


@router.get("", response_class=HTMLResponse)
@router.get("/", response_class=HTMLResponse)
def app_shell(token: str = Query("")):
    """The shell is static: the token in the query string is consumed by the
    page's own script, stored once, and scrubbed from the URL. Nothing about
    the shop is rendered server-side, so this response is safe to be identical
    for everyone - and must not be cached with a token in the URL."""
    from app.routers.mobile_ui import APP_HTML
    from app.services import push
    return HTMLResponse(APP_HTML.replace("/*ALERTS*/", push.CLIENT_JS), headers={
        "Cache-Control": "no-store",
        "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
    })
