"""What ASVA may say back when a customer answers a reminder.

Off for every shop, with no switch (owner, 25 Dec 2026): customers say or tap "paid" and do not pay, and ASVA cannot
see the bank. Give it a switch only when a bank feed can confirm money. The rules, all in code:

  1. Fixed words only. No AI ever writes to a customer; it only reads what they said.
  2. Only facts from Tally and from their own message: the exact balance, the shop's own pay link, the date they gave.
  3. Never an agreement on the owner's behalf: no discount, no extra time, no "your bill was wrong", no copy promised.
  4. Only when sure: the reading must be a fixed rule or MIN_SURE by the AI. Unsure, a dispute told twice, or anything
     else: silence to the customer, and the owner is told.
  5. At most PER_DAY answers to one customer a day, so two robots can never talk to each other, and only to someone we
     reminded in the last REMINDED_DAYS.
"""
from __future__ import annotations

import datetime as _dt
import logging
from decimal import Decimal

from app.services import followup, names, upi
from app.services.templates import _MONTHS, inr

log = logging.getLogger(__name__)
IST = _dt.timezone(_dt.timedelta(hours=5, minutes=30))
TEMPLATE = "pay_answer"
PER_DAY = 2
REMINDED_DAYS = 30
MIN_SURE = 0.8


def words(kind: str, en: bool, *, day: str = "", total: Decimal = Decimal(0), pay: str = "", amount=None) -> str:
    """The fixed answer for one kind of reply, or "" when there is none. Pure."""
    if kind == "promise" and day:
        d = _dt.date.fromisoformat(day[:10])
        when = f"{d.day} {_MONTHS[d.month - 1]}"
        return f"Thank you. We have noted your payment for {when}." if en else f"Dhanyavaad. {when} ko payment, note kar liya."
    if kind == "promise_nodate":
        return ("Thank you. By which date should we expect it? Please reply with the date." if en
                else "Dhanyavaad. Kis date tak payment ho jayega? Bas date reply kar dein.")
    if kind == "paid_claim":
        if amount:
            return ("Thank you. We will check it and update your account." if en
                    else "Dhanyavaad. Hum check karke aapka hisaab update kar denge.")
        return ("Thank you. Please send the amount and date, or a screenshot, so we can update your account." if en
                else "Dhanyavaad. Amount aur date, ya screenshot bhej dein, hum hisaab update kar denge.")
    if kind == "dispute":
        return ("Noted. We will check the bill and get back to you." if en
                else "Theek hai. Hum bill check karke aapse baat karenge.")
    if kind == "balance_query" and total > 0:
        return ((f"Your balance is {inr(total)}." if en else f"Aapka kul baaki {inr(total)} hai.")
                + (f"\n{'See the bills and pay' if en else 'Bills dekhein aur payment karein'}: {pay}" if pay else ""))
    if kind == "payment_info" and pay:
        return ("You can pay here (UPI, GPay, PhonePe or bank):" if en
                else "Yahan payment kar sakte hain (UPI, GPay, PhonePe ya bank):") + f"\n{pay}"
    return ""


async def answer(db, client: dict, kind: str, *, sure: float = 1.0, day: str = "", amount=None) -> str:
    """Answer the customer if every rule allows it. -> what was sent, or "". Never raises."""
    bid, cid = client.get("business_id"), client.get("id")
    try:
        if not (bid and cid) or sure < MIN_SURE:
            return ""
        biz = ((db.table("businesses").select("*").eq("id", bid).limit(1).execute()).data or [{}])[0]
        if biz.get("payment_replies") is not True:
            return ""
        from app.services import batches, desk
        from app.services import license as lic
        from app.services import subscription as subs
        if lic.is_dormant(biz) or subs.effective_status(biz.get("plan_expires_on")) == "suspended":
            return ""
        c = ((db.table("clients").select("reminder_batch, excluded").eq("id", cid).eq("business_id", bid)
              .limit(1).execute()).data or [{}])[0]
        if c.get("excluded"):
            return ""
        now = _dt.datetime.now(_dt.timezone.utc)
        msgs = lambda: db.table("messages").select("id").eq("business_id", bid).eq("client_id", cid)
        if not (msgs().eq("type", "reminder").neq("template_name", "cadence_marker").in_("delivery_status", followup.WENT)
                .gte("created_at", (now - _dt.timedelta(days=REMINDED_DAYS)).isoformat()).limit(1).execute()).data:
            return ""
        midnight = now.astimezone(IST).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(_dt.timezone.utc)
        if len((msgs().eq("template_name", TEMPLATE).gte("created_at", midnight.isoformat()).limit(PER_DAY)
                .execute()).data or []) >= PER_DAY:
            return ""
        batch = batches.resolve_batch(biz, c.get("reminder_batch"))
        total, link = Decimal(0), ""
        if kind in ("balance_query", "payment_info"):
            rows = (db.table("bills").select("outstanding").eq("business_id", bid).eq("client_id", cid)
                    .in_("status", ["pending", "partial", "overdue"]).execute()).data or []
            total = sum((Decimal(str(r.get("outstanding") or 0)) for r in rows), Decimal(0))
            if total > 0 and batches.batch_payment(biz, batch)["primary"] == "upi" and batches.batch_payment(biz, batch)["vpa"]:
                link = upi.pay_page_url(bid, total, f"{len(rows)} bills", client_id=cid)
        text = words(kind, batch["lang"] == "english", day=day, total=total, pay=link, amount=amount)
        if not text:
            return ""
        text += f"\n{names.clean_business(biz.get('business_name') or '')}"
        return text if desk._ok(await desk.say(db, bid, cid, text, TEMPLATE)) else ""
    except Exception:
        log.warning("payment answer failed for %s", cid, exc_info=True)
        return ""
