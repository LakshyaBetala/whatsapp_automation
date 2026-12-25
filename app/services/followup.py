"""The next step for a customer, from what that customer actually did.

Two uses:
  - calls(): who the owner (or their salesman) should phone or visit today, because messages are not working. The morning
    WhatsApp and the app's Today screen both read it, so the list is the same wherever the owner looks.
  - opening(): one extra line in the reminder that answers the customer's last move (paid a part, missed a date they gave,
    read us and stayed quiet). It thanks or offers a way out; it is never harsher than the plain reminder (escalation.py).
"""
from __future__ import annotations

import datetime as _dt
import logging
import time
from decimal import Decimal

from app.db import together
from app.services import promises
from app.services.templates import _MONTHS, inr

log = logging.getLogger(__name__)

SILENT_DAYS = 21
WENT = ["sent", "delivered", "read"]             # a queued or failed message never reached anybody


def paged(make) -> list[dict]:
    """Every row of a query: the database gives 1,000 at a time. make() builds the query afresh."""
    out: list[dict] = []
    while True:
        rows = make().range(len(out), len(out) + 999).execute().data or []
        out += rows
        if len(rows) < 1000:
            return out


def ignored(sends: list, sign: str, credit: int, late: int, today: _dt.date) -> int:
    """The strict rule for "not responding": how many follow-ups they ignored, or 0. Pure. All of it must hold:

      - late: their oldest bill is past due by half their own credit days (never under 7 days, never over 30);
      - 3 or more follow-ups went out since their last sign of life, 2 or more of them reached the phone, inside a
        window as long as their credit (21 to 60 days), because reminders are spaced by credit days too;
      - no payment, no promise and no reply of any kind after those follow-ups began.

    sends: [(day, delivery status)]; sign: the day they last paid, promised or replied, or ""."""
    if late < max(7, min(30, credit // 2)):
        return 0
    since = (today - _dt.timedelta(days=max(SILENT_DAYS, min(60, credit)))).isoformat()
    live = [s for d, s in sends if d >= since and d > sign and s in WENT]
    return len(live) if len(live) >= 3 and sum(s in ("delivered", "read") for s in live) >= 2 else 0


def _days_late(due, today: _dt.date) -> int:
    try:
        return (today - _dt.date.fromisoformat(str(due)[:10])).days
    except ValueError:
        return 0


def silent(db, business_id: str, today: _dt.date) -> list[dict]:
    """Customers who ignore us by the strict rule, most reminded first: [{client_id, sent, opened, late}]. [] on error."""
    since = (today - _dt.timedelta(days=60)).isoformat()
    try:
        sends: dict = {}
        for r in paged(lambda: db.table("messages").select("client_id, created_at, delivery_status")
                       .eq("business_id", business_id).eq("type", "reminder").neq("template_name", "cadence_marker")
                       .in_("delivery_status", WENT).gte("created_at", since).order("created_at")):
            if r.get("client_id"):
                sends.setdefault(r["client_id"], []).append((_ist(r["created_at"]), r.get("delivery_status") or ""))
        cands = [c for c, ss in sends.items() if len(ss) >= 3]
        sign, credit, late = {}, {}, {}
        for i in range(0, len(cands), 100):
            some = cands[i:i + 100]
            for table, col in (("tally_receipts", "receipt_date"), ("payment_promises", "created_at"), ("inbound_messages", "created_at")):
                for r in paged(lambda: db.table(table).select(f"client_id, {col}").eq("business_id", business_id)
                               .in_("client_id", some).gte(col, since).order(col)):
                    d = str(r[col])[:10] if col == "receipt_date" else _ist(r[col])
                    sign[r["client_id"]] = max(sign.get(r["client_id"], ""), d)
            for r in db.table("clients").select("id, credit_days").eq("business_id", business_id).in_("id", some).execute().data or []:
                credit[r["id"]] = int(r.get("credit_days") or 30)
            for r in paged(lambda: db.table("bills").select("client_id, due_date").eq("business_id", business_id)
                           .in_("client_id", some).in_("status", ["pending", "partial", "overdue"]).order("id")):
                late[r["client_id"]] = max(late.get(r["client_id"], 0), _days_late(r.get("due_date"), today))
    except Exception:
        log.debug("silent customers failed for %s", business_id, exc_info=True)
        return []
    out = []
    for c in cands:
        n = ignored(sends[c], sign.get(c, ""), credit.get(c, 30), late.get(c, 0), today)
        if n:
            out.append({"client_id": c, "sent": n, "late": late[c],
                        "opened": sum(s == "read" for d, s in sends[c] if d > sign.get(c, ""))})
    return sorted(out, key=lambda r: -r["sent"])


_KEPT: dict = {}                                 # {business_id: (when, db, day, rows)}
KEEP_S = 600


def _silent_kept(db, business_id: str, today: _dt.date) -> list[dict]:
    """silent(), read at most every ten minutes: Today is opened many times a day. Who gave a date since is left out."""
    was = _KEPT.get(business_id)
    if not (was and was[1] is db and was[2] == today and time.monotonic() - was[0] < KEEP_S):
        was = _KEPT[business_id] = (time.monotonic(), db, today, silent(db, business_id, today))
    held = promises.held_now(db, [business_id]).get(business_id, set()) if was[3] else set()
    return [r for r in was[3] if r["client_id"] not in held]


def calls(db, business_id: str, today: _dt.date, owed: dict) -> list[dict]:
    """Who is worth a phone call today, biggest money first: [{client_id, why, text}].

    owed: {client_id: amount} of parties who still owe and were not taken off the list; anyone else is left out."""
    out: dict = {}
    for p in promises.at_risk(db, business_id, today):
        when = "today" if str(p.get("promise_date"))[:10] == today.isoformat() else "tomorrow"
        out[p["client_id"]] = {"why": "promise", "text": f"Said they will pay {when}, but kept {p['kept']} of {p['total']} "
                                                         "promises before. Call to confirm."}
    for s in _silent_kept(db, business_id, today):
        seen = f", opened {s['opened']}" if s["opened"] else ""
        out.setdefault(s["client_id"], {"why": "silent", "text": f"{s['late']} days late. {s['sent']} follow-ups{seen}, "
                                                                 "no reply and no payment."})
    rows = [{"client_id": c, **v} for c, v in out.items() if owed.get(c, 0) > 0]
    return sorted(rows, key=lambda r: -float(owed[r["client_id"]]))


def _day(iso) -> str:
    d = _dt.date.fromisoformat(str(iso)[:10])
    return f"{d.day} {_MONTHS[d.month - 1]}"


def line(last_sent: str, statuses: list, receipt: dict | None, promise: dict | None, en: bool) -> str:
    """The extra line, or "" for the plain reminder. Pure; the first that fits wins.

    last_sent: day of our last reminder ("" = never). statuses: the last reminders, newest first. receipt: their latest
    in Tally. promise: their latest promise or "I have paid" that did not come true."""
    paid = str((receipt or {}).get("receipt_date") or "")[:10]
    if last_sent and paid >= last_sent:
        amt, d = inr(receipt["amount"]), _day(paid)
        return (f"Thank you for your payment of {amt} on {d}. This is the balance." if en
                else f"{d} ko {amt} ke payment ke liye dhanyavaad. Yeh baaki amount hai.")
    if promise and paid < str(promise.get("created_at") or "")[:10]:
        if promise.get("kind") == "promise" and promise.get("promise_date"):
            d = _day(promise["promise_date"])
            return (f"You had planned to pay by {d}. If you need a new date, please reply with it." if en
                    else f"Aapne {d} tak payment ka kaha tha. Nayi date chahiye to yahin reply kar dein.")
        if promise.get("kind") == "paid_claim":
            return ("We could not find your payment yet. A screenshot or the payment date will help us update it." if en
                    else "Aapka payment abhi hamein mila nahi hai. Screenshot ya payment ki date bhej dein to hum update kar denge.")
    if len(statuses) >= 2 and all(s == "read" for s in statuses[:2]):
        return ("If something in the bill is not right, or you need a few days, just reply here." if en
                else "Bill mein kuch galat hai, ya kuch din chahiye, to yahin reply kar dein.")
    return ""


def opening(db, business_id: str, client_id: str | None, today: _dt.date, en: bool) -> str:
    """line() from this customer's own history. "" on any error: the plain reminder always goes."""
    if not client_id:
        return ""
    try:
        since = (today - _dt.timedelta(days=45)).isoformat()
        sent = (db.table("messages").select("created_at, delivery_status").eq("business_id", business_id)
                .eq("client_id", client_id).eq("type", "reminder").neq("template_name", "cadence_marker")
                .in_("delivery_status", WENT).gte("created_at", since).order("created_at", desc=True).limit(3)
                .execute()).data or []
        if not sent:
            return ""                                                  # a first reminder is always the plain one
        rec = (db.table("tally_receipts").select("amount, receipt_date").eq("business_id", business_id)
               .eq("client_id", client_id).gte("receipt_date", since).order("receipt_date", desc=True).limit(1)
               .execute()).data or []
        pr = (db.table("payment_promises").select("kind, promise_date, created_at").eq("business_id", business_id)
              .eq("client_id", client_id).eq("status", "broken").in_("kind", ["promise", "paid_claim"])
              .gte("followup_sent_at", (today - _dt.timedelta(days=10)).isoformat())
              .order("created_at", desc=True).limit(1).execute()).data or []
        rec = [r for r in rec if Decimal(str(r.get("amount") or 0)) > 0]
        return line(str(sent[0].get("created_at") or "")[:10], [s.get("delivery_status") for s in sent],
                    rec[0] if rec else None, pr[0] if pr else None, en)
    except Exception:
        log.debug("reminder opening failed for %s", client_id, exc_info=True)
        return ""


STORY_DAYS = 180
_SAW = {"read": "Opened", "delivered": "Reached their phone", "sent": "Sent", "failed": "Did not go"}


def _ist(ts) -> str:
    """The Indian day of a stored time."""
    t = _dt.datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    return (t.astimezone(_dt.timezone(_dt.timedelta(hours=5, minutes=30))) if t.tzinfo else t).date().isoformat()


def tell(sends: list, receipts: list, said: list, today: _dt.date, owes: bool, credit: int = 30, late: int = 0,
         replied: str = "", notes: list = (), visits: list = ()) -> dict:
    """How one customer has behaved: what we sent, what they said, what they paid. Pure.

    sends: [{day, status}]; receipts: [{day, amount}]; said: promises [{day, kind, by, status}].
    -> {alert, facts: [text], events: [{day, what, note, tone}] newest first}. Facts are counts, never guesses."""
    out = [s for s in sends if s["status"] in WENT]
    days = sorted({s["day"] for s in out})
    sign = max([replied] + [x["day"] for x in receipts + said])
    quiet = ignored([(s["day"], s["status"]) for s in out], sign, credit, late, today) if owes else 0
    many = lambda n, one, more: f"{n} {one if n == 1 else more}"
    facts = []
    if out:
        opened = sum(s["status"] == "read" for s in out)
        facts.append(f"{many(len(out), 'follow-up', 'follow-ups')} sent" + (f", {opened} opened" if opened else "")
                     + f". Last on {_day(days[-1])}.")
    kept, broken = (sum(p["kind"] == "promise" and p["status"] == w for p in said) for w in ("kept", "broken"))
    if kept + broken:
        facts.append(f"Kept {kept} of {many(kept + broken, 'promise', 'promises')} to pay.")
    gaps = sorted((_dt.date.fromisoformat(r["day"]) - _dt.date.fromisoformat(max(d for d in days if d <= r["day"]))).days
                  for r in receipts if any(d <= r["day"] for d in days))
    if gaps:
        mid = gaps[len(gaps) // 2]
        facts.append(f"Paid {many(len(gaps), 'time', 'times')} after a follow-up, usually "
                     + ("the same day." if mid == 0 else f"{many(mid, 'day', 'days')} later."))
    elif out and owes:
        facts.append("No payment yet after a follow-up.")
    ev = [{"day": s["day"], "what": "Follow-up", "note": _SAW.get(s["status"], "Waiting to go"),
           "tone": "bad" if s["status"] == "failed" else ""} for s in sends]
    def after(day):                                                   # which follow-up this money came after
        before = [d for d in days if d <= day]
        n = (_dt.date.fromisoformat(day) - _dt.date.fromisoformat(before[-1])).days if before else 99
        return "" if n > 30 else "Same day as a follow-up" if n == 0 else f"{many(n, 'day', 'days')} after a follow-up"
    ev += [{"day": r["day"], "what": f"Paid {inr(r['amount'])}", "note": after(r["day"]), "tone": "good"} for r in receipts]
    ev += [{"day": n["day"], "what": ("Not reminded: " if n["why"] == "skip" else "On a call: ") + n["body"], "note": "", "tone": ""} for n in notes]
    ev += [{"day": v["day"], "what": "Salesman visited" + (f": {v['note']}" if v.get("note") else ""), "note": "", "tone": ""} for v in visits]
    what = {"promise": "Promised to pay", "paid_claim": "Said they have paid", "dispute": "Questioned the bill"}
    how = {"kept": ("Kept", "good"), "broken": ("Not kept", "bad"), "open": ("Waiting", "")}
    for p in said:
        note, tone = how.get(p["status"], ("", "")) if p["kind"] != "dispute" else ("", "")
        ev.append({"day": p["day"], "note": note, "tone": tone,
                   "what": what.get(p["kind"], "Replied") + (f" by {_day(p['by'])}" if p.get("by") else "")})
    return {"alert": f"{late} days late. {quiet} follow-ups, no reply and no payment. Please call them." if quiet else "",
            "facts": facts, "events": sorted(ev, key=lambda e: e["day"], reverse=True)[:40]}


def story(db, business_id: str, client_id: str, today: _dt.date, owes: bool, credit: int = 30, late: int = 0) -> dict:
    """tell() for one customer from the last six months. Empty on any error: the page still opens."""
    since = (today - _dt.timedelta(days=STORY_DAYS)).isoformat()
    try:
        mine = lambda table, cols: db.table(table).select(cols).eq("business_id", business_id).eq("client_id", client_id)
        def extra(table, cols):                                       # a newer table: without it the rest still shows
            try:
                return (mine(table, cols).gte("created_at", since).order("created_at", desc=True).limit(50).execute()).data or []
            except Exception:
                return []
        sends, rec, said, inb, notes, visits = together(
            lambda: (mine("messages", "created_at, delivery_status").eq("type", "reminder").neq("template_name", "cadence_marker")
                     .gte("created_at", since).order("created_at", desc=True).limit(200).execute()).data or [],
            lambda: (mine("tally_receipts", "receipt_date, amount").gte("receipt_date", since)
                     .order("receipt_date", desc=True).limit(200).execute()).data or [],
            lambda: (mine("payment_promises", "kind, promise_date, status, created_at").gte("created_at", since)
                     .in_("status", ["open", "kept", "broken"]).order("created_at", desc=True).limit(100).execute()).data or [],
            lambda: (mine("inbound_messages", "created_at").order("created_at", desc=True).limit(1).execute()).data or [],
            lambda: extra("party_notes", "why, body, created_at"),
            lambda: extra("salesman_visits", "note, created_at"))
        return tell([{"day": _ist(s["created_at"]), "status": s.get("delivery_status") or ""} for s in sends],
                    [{"day": str(r["receipt_date"])[:10], "amount": r.get("amount") or 0} for r in rec],
                    [{"day": _ist(p["created_at"]), "kind": p.get("kind"), "by": p.get("promise_date"), "status": p.get("status")}
                     for p in said], today, owes, credit, late, _ist(inb[0]["created_at"]) if inb else "",
                    [{**n, "day": _ist(n["created_at"])} for n in notes],
                    [{**v, "day": _ist(v["created_at"])} for v in visits])
    except Exception:
        log.debug("story failed for %s", client_id, exc_info=True)
        return {"alert": "", "facts": [], "events": []}
