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
from decimal import Decimal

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


def is_silent(sends: list, paid: bool, promised: bool) -> bool:
    """Messages are not working on this customer: 3+ reminders in the window, 2+ of them reached the phone
    (delivered or read), and no payment and no promise since. A call from the owner is the next step: the one
    escalation reminders alone can't do. sends: delivery statuses in the window. Pure; unit tested."""
    reached = sum(1 for s in sends if s in ("delivered", "read"))
    return len(sends) >= 3 and reached >= 2 and not paid and not promised


def silent(db, business_id: str, today: _dt.date) -> list[dict]:
    """Customers who ignore every reminder, most reminded first: [{client_id, sent, opened}]. [] on any error."""
    since = (today - _dt.timedelta(days=SILENT_DAYS)).isoformat()
    try:
        sends: dict = {}
        for r in paged(lambda: db.table("messages").select("client_id, created_at, delivery_status")
                       .eq("business_id", business_id).eq("type", "reminder").neq("template_name", "cadence_marker")
                       .in_("delivery_status", WENT).gte("created_at", since).order("created_at")):
            if r.get("client_id"):
                sends.setdefault(r["client_id"], []).append(r.get("delivery_status") or "")
        cands = [c for c, ss in sends.items() if len(ss) >= 3]
        moved: set = set()
        for i in range(0, len(cands), 100):
            some = cands[i:i + 100]
            for table, col in (("tally_receipts", "receipt_date"), ("payment_promises", "created_at")):
                moved |= {r["client_id"] for r in paged(lambda: db.table(table).select("client_id")
                          .eq("business_id", business_id).in_("client_id", some).gte(col, since).order("client_id"))}
    except Exception:
        log.debug("silent customers failed for %s", business_id, exc_info=True)
        return []
    out = [{"client_id": c, "sent": len(sends[c]), "opened": sends[c].count("read")}
           for c in cands if is_silent(sends[c], False, c in moved)]
    return sorted(out, key=lambda r: -r["sent"])


def calls(db, business_id: str, today: _dt.date, owed: dict) -> list[dict]:
    """Who is worth a phone call today, biggest money first: [{client_id, why, text}].

    owed: {client_id: amount} of parties who still owe and were not taken off the list; anyone else is left out."""
    out: dict = {}
    for p in promises.at_risk(db, business_id, today):
        when = "today" if str(p.get("promise_date"))[:10] == today.isoformat() else "tomorrow"
        out[p["client_id"]] = {"why": "promise", "text": f"Said they will pay {when}, but kept {p['kept']} of {p['total']} "
                                                         "promises before. Call to confirm."}
    for s in silent(db, business_id, today):
        seen = f", opened {s['opened']}" if s["opened"] else ""
        out.setdefault(s["client_id"], {"why": "silent", "text": f"{s['sent']} reminders{seen}, no reply and no payment. "
                                                                 "A call works better now."})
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
