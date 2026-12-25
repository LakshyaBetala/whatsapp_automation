"""Reply capture pipeline: turn a customer's WhatsApp reply into an action.

One entry point, capture_reply(), called from the customer branch of the bot.

DESIGN (owner-in-the-loop): unless the owner switched on payment answers
(pay_answers.py: fixed words, strict limits), ASVA NEVER replies to the customer on the owner's
behalf. A shop's customer relationship is the owner's - an auto-reply in the
owner's voice can backfire (wrong tone, wrong facts, "why is a bot answering
me?"). So capture_reply always returns None (nothing is sent to the customer)
and instead NUDGES THE OWNER: what the customer said, what ASVA did about it,
and how to override. The owner decides whether and how to reply to the customer.

What ASVA *does* do on its own is INTERNAL and reversible only: pause that
party's reminders (with a grace window that auto-resumes, capped at
promise_max_hold_days). Pausing is invisible to the customer and safe; replying
is not, so we don't.

Order of understanding:
  1. keyword fast-path  (PAID / PAID <amount>) - zero cost, high trust
  2. a screenshot       - forwarded to the owner as proof, paused on grace
  3. Gemini classify    - for natural, multilingual free text
  4. confidence gate    - dispute / unclear / low confidence -> owner decides, no pause
Always returns None: the bot sends the customer nothing. The owner is nudged.
"""
from __future__ import annotations

import datetime as _dt
import logging
import re

from app.config import settings
from app.db import require_db
from app.models import Lang, MessageType, Plan
from app.services import ai_budget, conversations, intent, names, pay_answers, promises, reply_rules, whatsapp
from app.services import receipts_queue as rq
from app.services.templates import inr

log = logging.getLogger(__name__)
IST = _dt.timezone(_dt.timedelta(hours=5, minutes=30))

FYI = "reply_fyi"        # an owner notice that asks nothing of them
FYI_QUIET_HOURS = 6      # at most one of those per party in that window

_PAID_RE = re.compile(r"^\s*paid\b(.*)$", re.IGNORECASE)
_AMOUNT_RE = re.compile(r"(\d[\d,]*)\s*(k|hazaar|hazar|thousand)?", re.IGNORECASE)


def _now() -> _dt.datetime:
    return _dt.datetime.now(_dt.timezone.utc)


def _extract_amount(s: str):
    """Pull a rupee amount out of a short phrase: '20000'->20000, '20k'->20000."""
    m = _AMOUNT_RE.search(s or "")
    if not m:
        return None
    try:
        n = float(m.group(1).replace(",", ""))
    except ValueError:
        return None
    if m.group(2):                      # k / thousand
        n *= 1000
    return n if n > 0 else None


def _cap(dt: _dt.datetime) -> _dt.datetime:
    """No hold may silence reminders longer than promise_max_hold_days."""
    ceiling = _now() + _dt.timedelta(days=settings.promise_max_hold_days)
    return min(dt, ceiling)


def _grace_hold() -> _dt.datetime:
    return _cap(_now() + _dt.timedelta(days=max(1, settings.promise_grace_days)))


def _promise_hold(promise_date: str) -> _dt.datetime:
    """Hold until the end of the promised day (IST), floored to at least today's
    grace and capped at the max hold."""
    try:
        d = _dt.date.fromisoformat(str(promise_date)[:10])
    except (TypeError, ValueError):
        return _grace_hold()
    end_ist = _dt.datetime.combine(d, _dt.time(23, 59), tzinfo=IST)
    return _cap(max(end_ist.astimezone(_dt.timezone.utc), _grace_hold()))


DISPUTE_REPAUSE_DAYS = 30


def _disputed_recently(business_id: str, client_id: str | None) -> bool:
    """Has this customer already had a dispute pause in the last
    DISPUTE_REPAUSE_DAYS? Unknown counts as yes: no pause, the owner decides."""
    if not client_id:
        return True
    try:
        since = (_now() - _dt.timedelta(days=DISPUTE_REPAUSE_DAYS)).isoformat()
        r = (require_db().table("payment_promises").select("id")
             .eq("business_id", business_id).eq("client_id", client_id)
             .eq("kind", "dispute").gte("created_at", since).limit(1).execute())
        return bool(r.data)
    except Exception:
        return True


SHORT_PAUSE_DAYS = 2
PAUSE_RECORD_MIN = 3


def pause_for(business_id: str, client_id: str | None, base: _dt.datetime,
              usual: str) -> tuple[_dt.datetime, str]:
    """How long to pause this customer, and how to say it to the owner.

    A customer who kept fewer than half of at least PAUSE_RECORD_MIN earlier
    promises or "paid" claims gets SHORT_PAUSE_DAYS instead of `base`, never
    longer: their word has not been worth a full pause. Everyone else gets
    `base`, described as `usual`."""
    try:
        kept, total = promises.track_record(require_db(), business_id, client_id)
    except Exception:
        kept, total = 0, 0
    short = _now() + _dt.timedelta(days=SHORT_PAUSE_DAYS)
    if total >= PAUSE_RECORD_MIN and kept * 2 < total and short < base:
        return short, f"for {SHORT_PAUSE_DAYS} days only (they kept {kept} of {total} before)"
    return base, usual


async def _answered(client: dict, kind: str, **facts) -> str:
    """Answer the customer where the owner allows it; -> how to say so to the owner."""
    try:
        said = await pay_answers.answer(require_db(), client, kind, **facts)
    except Exception:
        said = ""
    return f'ASVA answered: "{said.splitlines()[0]}"' if said else f"nothing was replied to {client.get('name') or 'Customer'}"


async def _notify_owner(business_id: str, text: str) -> None:
    try:
        await whatsapp.notify_owner(business_id, text)
    except Exception:
        log.exception("owner notify failed (reply capture)")


def _told_about_recently(business_id: str, client_id: str | None) -> bool:
    """Has this owner already had a nothing-to-do notice about this party today?

    A party who types four half-sentences ("hello", "ok", "bhai", "dekho") would
    otherwise ring the owner's phone four times to say ASVA did nothing. Once is
    information; four times is why people mute a tool.
    """
    if not client_id:
        return False
    try:
        since = (_now() - _dt.timedelta(hours=FYI_QUIET_HOURS)).isoformat()
        r = (require_db().table("messages").select("id")
             .eq("business_id", business_id).eq("client_id", client_id)
             .eq("template_name", FYI).gte("created_at", since).limit(1).execute())
        return bool(r.data)
    except Exception:
        return False          # unknown: tell the owner rather than lose the reply


async def _fyi_owner(business_id: str, client_id: str | None, text: str) -> None:
    """An owner notice that carries no action for them beyond "have a look".

    Held to one per party per FYI_QUIET_HOURS. Everything ASVA actually DID
    (paused reminders, queued a payment, a dispute) goes through _notify_owner
    and is never held back.
    """
    if _told_about_recently(business_id, client_id):
        log.info("Reply FYI held back: owner already told about %s today", client_id)
        return
    try:
        await whatsapp.notify_owner(business_id, text, template_name=FYI,
                                    client_id=client_id)
    except Exception:
        log.exception("owner notify failed (reply capture)")


async def _forward_proof(business_id: str, name: str, media_b64: str, media_type: str,
                         caption: str) -> None:
    """Send the customer's payment screenshot to the owner as ONE message: the
    image WITH the full caption. This is the only owner nudge for a screenshot -
    we no longer send a second text alert (that caused the duplicate "they have
    paid, they have paid")."""
    try:
        db = require_db()
        biz = (db.table("businesses").select("whatsapp_number, plan")
               .eq("id", business_id).limit(1).execute()).data
        if not biz:
            return
        await whatsapp.send_message(
            business_id=business_id, to_number=biz[0]["whatsapp_number"],
            message_text=caption,
            plan=Plan(biz[0].get("plan") or "starter"),
            message_type=MessageType.owner_alert,
            image_base64=media_b64, image_media_type=media_type,
            language=Lang.hi, channel="platform")
    except Exception:
        log.exception("payment-proof forward failed")
        # Fallback: still ONE message (text only) if the image send failed.
        await _notify_owner(business_id, caption)


def _amt_phrase(amount) -> str:
    return f" ({inr(amount)})" if amount else ""


def _queue_payment(business_id: str, client: dict, amount, *, ocr_payer=None,
                   ocr_ref=None, ocr_confidence=None) -> bool:
    """A KNOWN customer reported a specific amount paid: put it straight in the
    owner's Payments tab (party matched by their number) so the owner just checks
    the account and posts it into Tally. The ocr_* hints (from a screenshot) are
    shown at confirm time as suggestions. Deduped per party by receipts_queue.
    Returns True if a receipt was queued. Best-effort - never breaks the reply."""
    try:
        amt = float(amount or 0)
    except (TypeError, ValueError):
        return False
    if amt <= 0:
        return False
    try:
        db = require_db()
        led = client.get("tally_ledger_name")
        if not led:
            r = (db.table("clients").select("tally_ledger_name, name")
                 .eq("id", client.get("id")).limit(1).execute()).data
            if r:
                led = r[0].get("tally_ledger_name") or r[0].get("name")
        disp = names.clean_display(client.get("name") or "") or (client.get("name") or "Customer")
        rq.create_pending(db, business_id, client_id=client.get("id"),
                          party_ledger=led or client.get("name") or disp,
                          party_display=disp, amount=amt,
                          ocr_payer=ocr_payer, ocr_ref=ocr_ref, ocr_confidence=ocr_confidence)
        # The customer's own evidence (PAID <amount> or a screenshot) closes the
        # "tapped Pay" they left open on the pay page; the pending row above now
        # carries the claim.
        try:
            from app.services import pay_signals
            pay_signals.resolve_for_receipt(db, business_id, client.get("id"), amt, "screenshot")
        except Exception:
            log.debug("pay signal resolve skipped", exc_info=True)
        return True
    except Exception:
        log.exception("could not queue customer-reported payment")
        return False


async def capture_reply(client: dict, text: str, *, media_b64: str | None = None,
                        media_type: str = "image/jpeg",
                        heard_verdict: dict | None = None) -> bool:
    """The pipeline. The customer is NEVER replied to. Returns True when ASVA
    acted (paused reminders and/or nudged the owner) so the bot stays silent to
    the customer; False to fall through to the bot's other handling.
    heard_verdict: a voice note already read by intent.hear (text = what was
    said), so it is not sent to the AI a second time."""
    business_id = client.get("business_id")
    client_id = client.get("id")
    name = client.get("name") or "Customer"
    text = (text or "").strip()

    # Remember every inbound reply (best-effort, before we act on it) so the
    # party's story on the tracker accrues. Images are labelled generically here;
    # only after classification (below) do we know if it was really a payment.
    _has_img = bool(media_b64) and len(text) < 4
    row_id = None
    try:
        row_id = conversations.record(require_db(), business_id, client_id,
                                      "[image]" if _has_img else
                                      (f"[voice note] {text}" if heard_verdict else text),
                                      intent="image" if _has_img else None)
    except Exception:
        pass

    # 1. An image with no clear instruction. It might be a payment screenshot -
    #    but it might just as easily be a product photo, a selfie, or a bill they
    #    were sent. Classify FIRST; only treat it as a payment (queue + pause) when
    #    it genuinely is one. Anything else is forwarded to the owner untouched,
    #    with reminders LEFT RUNNING - so an unrelated photo never silences a debtor
    #    or drops a bogus amount into the Payments tab.
    if media_b64 and len(text) < 4:
        pe = None
        try:
            from app.services import ocr
            with ai_budget.scope(business_id, client_id):
                pe = await ocr.extract_payment(media_b64, media_type)
        except Exception:
            log.exception("screenshot OCR failed")

        # (a) Could not classify (OCR off / call failed): we have NO evidence this
        #     is a payment, so do not pause. Show the owner and let them decide.
        if pe is None:
            await _forward_proof(business_id, name, media_b64, media_type,
                f"{name} sent a photo. ASVA could not read it to tell if it is a payment, "
                f"so reminders are UNCHANGED. Have a look - if they did pay, reply PAID {name} "
                f"to record it; otherwise reply to {name} yourself.")
            return True

        # (b) Classified as NOT a payment (product photo, selfie, bill, etc.):
        #     never pause, never queue. Just surface it to the owner.
        if not pe.is_payment:
            what = {"bill": "a bill/invoice", "other": "a photo"}.get(pe.kind or "other", "a photo")
            await _forward_proof(business_id, name, media_b64, media_type,
                f"{name} sent {what} (not a payment proof). Reminders are UNCHANGED. "
                f"Have a look - if it is actually a payment, reply PAID {name} to record it.")
            return True

        # (c) A genuine payment proof. Pause on grace + log the claim.
        amount, payer, ref, conf = pe.amount, pe.payer, pe.ref, pe.confidence
        until, how = pause_for(business_id, client_id, _grace_hold(), f"for {settings.promise_grace_days} days")
        promises.create(require_db(), business_id, client_id, kind="paid_claim",
                        hold_until=until, amount=amount,
                        raw_text="[payment screenshot]", source="screenshot")
        if amount and _queue_payment(business_id, client, amount, ocr_payer=payer,
                                     ocr_ref=ref, ocr_confidence=conf):
            caption = (
                f"{name} sent a payment screenshot for {inr(amount)}. It is in your "
                f"Payments tab - check the account and post it into Tally. Reminders "
                f"paused {how}. Reply CHASE {name} to resume.")
        else:
            # A payment proof we could not read an amount off: forward it, pause on
            # grace, but never queue a guessed amount.
            caption = (
                f"{name} sent a payment screenshot but ASVA could not read the amount. "
                f"Reminders paused {how} (nothing was replied "
                f"to {name}). Check the image, then reply PAID {name} <amount> to record it "
                f"(you confirm the account in the app, then it posts to Tally). "
                f"Reply CHASE {name} to resume now.")
        await _forward_proof(business_id, name, media_b64, media_type, caption)
        return True

    if not text:
        return False

    # 2. Keyword fast-path: PAID / PAID <amount>. High trust, no AI.
    m = _PAID_RE.match(text)
    if m:
        amount = _extract_amount(m.group(1))
        until, how = pause_for(business_id, client_id, _grace_hold(), f"for {settings.promise_grace_days} days")
        promises.create(require_db(), business_id, client_id, kind="paid_claim",
                        hold_until=until, amount=amount, raw_text=text,
                        source="keyword")
        queued = _queue_payment(business_id, client, amount)
        said = await _answered(client, "paid_claim", amount=amount)
        if queued:
            await _notify_owner(business_id,
                f'{name} says they paid {inr(amount)}. It is in your Payments tab - '
                f"check the account and post it into Tally. Reminders paused "
                f"{how} ({said}). Reply CHASE {name} to resume.")
            return True
        await _notify_owner(business_id,
            f'{name} replied: "{text[:200]}". ASVA read this as "already paid"'
            f'{_amt_phrase(amount)} and PAUSED their reminders {how} '
            f"({said}). When it lands, reply PAID {name} to record "
            f"it (confirm the amount + account in the app, then it posts to Tally). "
            f"Reply CHASE {name} to resume reminders now.")
        return True

    # 3. Preset rules first (no AI call), then Gemini for the rest (multilingual).
    with ai_budget.scope(business_id, client_id):
        verdict = reply_rules.match(text) or heard_verdict or await intent.classify(text)
    if verdict is None:
        # AI off, rate-limited or failing: never guess, never pause, never reply
        # to the customer - but show the owner the exact words so the reply is
        # not silently lost.
        await _fyi_owner(business_id, client_id,
            f'{name} replied: "{text[:300]}". ASVA could not read it automatically '
            f"right now, so reminders are unchanged. Message {name} yourself, or reply "
            f"CHASE {name} / STOP {name}.")
        return True

    kind = verdict["intent"]
    conf = verdict["confidence"]
    amount = verdict.get("amount")
    try:
        conversations.set_intent(require_db(), row_id, kind)
    except Exception:
        pass

    # An order the AI recognised but code could not read on its own ("bhaiya
    # wahi wala finolex bhej do"): Order Desk keeps it, with the line left for
    # the owner to fix, instead of it being dropped as it was before.
    if kind == "order":
        from app.services import orders
        if orders.enabled(require_db(), business_id):
            await orders.capture_and_tell(require_db(), client, text)
            return True

    # Not about money owed (greeting, order, a business auto-reply): nothing to
    # do here; the owner sees it on their own phone.
    if kind in ("chatter", "order", "auto_greeting"):
        return False

    # Asking for facts: tell the owner (on Recover, step 3 answers these
    # automatically with the exact figures).
    asks = {"balance_query": "their balance", "statement_request": "a statement",
            "bill_request": "a bill copy", "payment_info": "your payment details"}
    if kind in asks and conf >= settings.promise_confidence_threshold:
        said = await _answered(client, kind, sure=conf)
        await _notify_owner(business_id,
            f'{name} is asking for {asks[kind]}: "{text[:200]}". ' + (said + "." if said.startswith("ASVA") else
            f"Reply to them, or send REMIND {name} to send their full balance with the pay link."))
        return True

    # 4a. A clear dispute ("bill galat hai", "maal wapas kiya") pauses that
    #     customer: chasing someone who says the bill is wrong only hardens them.
    #     Nothing is sent to the customer. The hold is kind 'dispute', so it never
    #     counts as a kept or broken promise (promise_followup closes it 'cancelled').
    #     Once per customer per DISPUTE_REPAUSE_DAYS: a debtor must not be able
    #     to stall forever by typing "no dues" every week. A repeat goes to 4b.
    if (kind == "dispute" and conf >= settings.promise_confidence_threshold
            and not _disputed_recently(business_id, client_id)):
        promises.create(require_db(), business_id, client_id, kind="dispute",
                        hold_until=_cap(_now() + _dt.timedelta(days=settings.dispute_hold_days)),
                        raw_text=text, source="text", confidence=conf)
        said = await _answered(client, "dispute", sure=conf)
        await _notify_owner(business_id,
            f'{name} disputes the bill: "{text[:300]}". ASVA PAUSED their reminders for '
            f"{settings.dispute_hold_days} days ({said}). Sort it out "
            f"with them, then reply CHASE {name} to resume, or STOP {name}.")
        return True

    # "I will pay" with no date: nothing to hold on to yet, so ask for the date (once; the owner hears either way).
    if verdict.get("nodate"):
        said = await _answered(client, "promise_nodate", sure=verdict["nodate"])
        if said.startswith("ASVA"):
            await _fyi_owner(business_id, client_id,
                f'{name} replied: "{text[:200]}". No date in it, so {said}. Reminders are unchanged.')
            return True

    # 4b. Confidence gate: unclear / low confidence -> owner decides, no pause.
    if kind in ("dispute", "unclear") or conf < settings.promise_confidence_threshold:
        msg = (f'{name} replied: "{text[:300]}". ASVA did NOT act on this (it needs your '
               f"eye). Reminders are unchanged. Message {name} yourself, or reply "
               f"CHASE {name} / STOP {name}.")
        if kind == "dispute":
            await _notify_owner(business_id, msg)   # a complaint always reaches the owner
        else:
            await _fyi_owner(business_id, client_id, msg)
        return True

    # Confident paid_claim.
    if kind == "paid_claim":
        until, how = pause_for(business_id, client_id, _grace_hold(), f"for {settings.promise_grace_days} days")
        promises.create(require_db(), business_id, client_id, kind="paid_claim",
                        hold_until=until, amount=amount, raw_text=text,
                        source="text", confidence=conf)
        said = await _answered(client, "paid_claim", sure=conf, amount=amount)
        if _queue_payment(business_id, client, amount):
            await _notify_owner(business_id,
                f'{name} says they paid {inr(amount)} ("{text[:120]}"). It is in your '
                f"Payments tab - check the account and post it into Tally. Reminders "
                f"paused {how} ({said}). Reply CHASE {name} to resume.")
            return True
        await _notify_owner(business_id,
            f'{name} replied: "{text[:200]}". ASVA read this as "already paid"'
            f'{_amt_phrase(amount)} and PAUSED their reminders {how} '
            f"({said}). When it lands, reply PAID {name} to record "
            f"it (confirm the amount + account in the app, then it posts to Tally). "
            f"Reply CHASE {name} to resume reminders now.")
        return True

    # Confident promise with a date.
    if kind == "promise":
        pdate = verdict["promise_date"]
        until, how = pause_for(business_id, client_id, _promise_hold(pdate), "till then")
        promises.create(require_db(), business_id, client_id, kind="promise",
                        hold_until=until, amount=amount,
                        promise_date=pdate, raw_text=text, source="text", confidence=conf)
        said = await _answered(client, "promise", sure=conf, day=pdate)
        await _notify_owner(business_id,
            f'{name} replied: "{text[:200]}". ASVA read this as a promise to pay by '
            f"{pdate}{_amt_phrase(amount)} and PAUSED their reminders {how} ({said}). "
            f"Enter it in Tally when it lands. Reply CHASE {name} to "
            f"resume reminders now.")
        return True

    return False
