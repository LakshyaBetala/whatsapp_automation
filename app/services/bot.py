"""WhatsApp bot command parser.

Handles inbound messages from business owners and their customers.
Commands are parsed with regex first. Gemini fallback is Phase 3.

# Owner-facing bot replies are simple English (20-70 age audience).
# Customer-facing messages follow the business/batch language.

Security rule (from CTO audit):
  - PAID from owner number → mark paid immediately
  - PAID from customer number → notify owner to confirm, do NOT auto-mark
"""
from __future__ import annotations

import asyncio
import difflib
import logging
import random
import re
import time
from decimal import Decimal

from datetime import date

from app.config import settings
from app.db import require_db
from app.models import DEFAULT_CREDIT_DAYS, Lang, MessageType, Plan, plan_has_bot
from app.services import checkpoint, i18n, names, promises, proof, replies
from app.services import payments as payments_service
from app.services import ai_budget, cloud_api, upi, whatsapp
from app.services.templates import apply_discount, days_late, due_status, inr


async def _forward_to_team(business_id: str, business_name: str, from_number: str, message: str) -> str:
    """Forward an owner's support request to the ASVA product team, and log it to
    the Command Center so the operator can see and manage every request."""
    from app.services import support
    try:
        support.record(require_db(), business_id=business_id, business_name=business_name,
                       from_number=from_number, message=message)
    except Exception:
        log.exception("Could not log support request (continuing)")
    team = settings.product_team_number
    if not team:
        return "Noted. The ASVA team will contact you soon."
    try:
        await whatsapp.send_message(
            business_id=business_id,
            to_number=team,
            message_text=f"[ASVA support] {business_name} ({from_number}): {message}",
            message_type=MessageType.owner_alert,
            channel="platform",
        )
    except Exception:
        log.exception("Failed to forward support message to team")
    return "Your message has been sent to the ASVA team.\nYou will get a reply soon."

log = logging.getLogger(__name__)

# Greeting / help keywords that should ALWAYS get a reply, even from a number
# we do not recognise (so a new customer or a pilot tester is never ghosted).
_GREETING = ("HI", "HELLO", "HELP", "MENU", "START", "?", "HEY", "NAMASTE")

# A non-owner who messages the ASVA marketing number (from the poster) saying any
# of these is a warm lead ready to sign up.
_JOIN_WORDS = {"YES", "HAAN", "HAA", "HA", "JOIN", "INTERESTED", "CHAHIYE", "SIGNUP"}
# Everyday chat openers: never read as a mistyped command.
_CHAT_WORDS = {"HELLO", "HI", "HEY", "HII", "HIII", "THANKS", "THANK", "THANKU", "OK", "OKAY",
               "OKK", "SIR", "BHAI", "NAMASTE", "GOOD", "GM", "YES", "NO", "HAAN", "JI"}

# Hindi/Hinglish first-word aliases so an owner types the way he speaks
# ("BAND Ramesh", "SOOCHI", "CHALU Ramesh"). Only unambiguous verbs, and NONE
# that collide with the checkpoint/photo words (OK/HOLD/RUKO/YES/HAAN), which are
# handled before this runs. Maps the leading verb to its canonical English command.
_CMD_ALIASES = {
    "BAND": "STOP", "SOOCHI": "LIST", "SUCHI": "LIST", "SUCHII": "LIST",
    "CHALU": "START", "SHURU": "START", "YAAD": "REMIND", "YAD": "REMIND",
}


# ── Verbs that moved to the phone app ──────────────────────────────────────
# The owner used to run ASVA by typing at this bot: LIST, STOP Ramesh,
# TERMS Suresh 45, REMIND, PAID. Every one of those is now a button in the
# phone app, where a thousand-party list can actually be read and a party can
# be paused without remembering a word.
#
# The handlers below are NOT deleted. The desktop and the app still call them,
# and the day the app cannot do something this is the fallback. What changed is
# that the bot no longer pretends to be the control panel: it does alerts, the
# morning and evening summary, and answering a question.
MOVED_TO_APP = frozenset({
    "APP", "LINK", "LOGIN",           # a fresh one-time sign-in link, e.g. for a new phone
    "LIST", "CHECK", "STOP", "START", "TERMS", "REMIND", "PROMISES", "CHASE",
    "EXCLUDE", "INCLUDE", "RECOVERED", "CASH", "FORECAST", "CARD",
    "REPORTCARD", "SCORE", "SCORECARD", "LETTER", "NOTICE", "SENT",
    "REMINDED", "REMINDERS", "RECOVERY",
})


LOGIN_HOURS = 72


def _app_link(token: str = "", db=None) -> str:
    """The owner's own one-tap link into the phone app.

    A bare /m link opens a sign-in asking for a code he has never seen, so he
    closes it and goes back to typing LIST: the link must sign him in. It never
    carries the shop's token itself (17 Dec 2026): a chat is read by family and
    staff, forwarded and backed up, and the token never expires. It carries a
    one-time login code instead (a pairing code: single use, 72 hours), which
    the app trades for the token once and then scrubs from the address bar. An
    old or forwarded link opens nothing. No code can be minted: a bare link.
    """
    from app.config import settings as _st
    base = (getattr(_st, "public_base_url", "") or "https://app.tryasva.com")
    url = base.rstrip("/") + "/m"
    code = _login_code(token, db) if token else ""
    return url + "?login=" + code if code else url


def _login_code(token: str, db=None) -> str:
    from app.services import pairing
    try:
        db = db or require_db()
        b = (db.table("businesses").select("id").eq("agent_token", token).limit(1).execute()).data or []
        return pairing.mint(db, b[0]["id"], ttl_hours=LOGIN_HOURS, note="phone-login")["code"] if b else ""
    except Exception:
        log.warning("could not mint a phone login code; sending a bare app link", exc_info=True)
        return ""


def _with_app_link(text: str, token: str = "") -> str:
    return text.replace("{app}", _app_link(token))


def _app_moved_reply(lang: str, token: str = "") -> str:
    """One line, and the link. Never a list of other verbs to try instead."""
    url = _app_link(token)
    if _is_en_lang(lang):
        return ("That is in the ASVA app on your phone now, where you can see "
                "every party and tap Remind, Stop or Check.\n\n" + url
                + "\n\nThis chat still sends your morning list, the evening "
                  "summary and any alert. Ask me anything here.")
    return ("Ab ye aapke phone ki ASVA app me hai. Wahan har party dikhti hai, "
            "aur Remind, Stop ya Check ek tap me.\n\n" + url
            + "\n\nYe chat subah ki list, shaam ka summary aur alerts bhejti "
              "rahegi. Kuch bhi poochh lijiye.")


def _is_en_lang(lang: str) -> bool:
    return str(lang or "english").lower().startswith("en")


def _canon_command(upper: str) -> str:
    """Rewrite a leading Hindi/Hinglish command verb to its English form, so the
    normal command dispatch below understands it. Only the first word is touched."""
    parts = upper.split(None, 1)
    if parts and parts[0] in _CMD_ALIASES:
        rest = f" {parts[1]}" if len(parts) > 1 else ""
        return (_CMD_ALIASES[parts[0]] + rest).strip()
    return upper


# Every command verb the owner can still type here, for "did you mean".
# Deliberately short now: suggesting a verb that only answers with "that is in
# the app" is worse than not suggesting anything, so the retired ones are gone.
_KNOWN_CMDS = [
    "PAID", "HISAB", "BILL", "DIGEST", "HOLD", "TEAM", "SUPPORT",
    "HELP", "MENU", "MORE",
]
# Verbs that take a party name, so the suggestion can show a real example.
_CMD_TAKES_NAME = {"PAID", "BILL"}


def _suggest_command(text: str, lang: str) -> str:
    """When the first word looks like a mistyped command, return a one-line
    'Did you mean X?' with a ready example. '' when nothing is close enough."""
    parts = (text or "").strip().split(None, 1)
    if not parts:
        return ""
    first = parts[0].upper()
    if first in _KNOWN_CMDS:               # spelled right (arg problem, not the verb)
        return ""
    if first.strip("!.,?") in _CHAT_WORDS:  # "hello sir" is a greeting, not a typo of HELP
        return ""
    # 0.75: real typos score high (CHEK 0.89, PAI 0.86, REMIDN 0.83); chat words
    # like HELLO (0.67 to HELP) do not.
    match = difflib.get_close_matches(first, _KNOWN_CMDS, n=1, cutoff=0.75)
    if not match:
        return ""
    cmd = match[0]
    rest = parts[1].strip() if len(parts) > 1 else ("Ramesh" if cmd in _CMD_TAKES_NAME else "")
    example = f"{cmd} {rest}".strip()
    if lang == "hinglish":
        return f"Shayad aapka matlab *{example}* tha? Wahi bhejein.\n\n"
    return f"Did you mean *{example}*? Send that.\n\n"


# ── Lead funnel (non-owner messages the ASVA bot number) ─────────────────────
# The bot number is also the founder's own WhatsApp, so only someone who clearly
# asks about ASVA gets an automated message. English only, one pitch with a YES
# call-to-action; a YES after it routes to the team.
FREE_TRIAL_TEXT = f"free for {settings.trial_days} days from the day you start"

# "Asks about ASVA": the word ASVA plus a reason to want it, or a short message
# that is mostly "ASVA" ("Hi ASVA", "ASVA?"). The website's WhatsApp button
# prefills "I want to try ASVA".
_ASVA_WORD = re.compile(r"\basva\b", re.IGNORECASE)
_ASVA_INTENT = re.compile(
    r"\b(try|trial|want|wanted|interested|demo|start|join|setup|set up|install|know|"
    r"details?|info|information|price|pricing|cost|charges?|free|use|using|need|"
    r"chahiye|karna|lena|kaise|how|plans?|register|sign ?up|buy|work|works)\b",
    re.IGNORECASE)


def _wants_asva(text: str) -> bool:
    t = text or ""
    if not _ASVA_WORD.search(t):
        return False
    if len(re.findall(r"[A-Za-z]+", t)) <= 3:
        return True
    return bool(_ASVA_INTENT.search(t))


def _owner_fallback(text: str, lang: str) -> str:
    """An owner's message that is not a command. The bot number is also the
    founder's own WhatsApp, where owners chat with him personally, so plain
    chat ("hello sir", "kal milte hai") gets NO automated reply. Only a
    mistyped command ("chek ramesh") gets the suggestion and the menu."""
    hint = _suggest_command(text, lang)
    return hint + i18n.t(lang, "help") if hint else ""


def _lead_pitch() -> str:
    return ("Hello! Thank you for your interest in ASVA. 🙏\n\n"
            "ASVA gets your outstanding payments back, automatically, from your own "
            "WhatsApp number, connected to your Tally:\n\n"
            "- Sends your customers their bills and polite payment reminders\n"
            "- Reads their replies and tells you who paid and who to chase\n"
            "- Puts payments back into Tally for you\n\n"
            f"ASVA is {FREE_TRIAL_TEXT}. Reply *YES* and you can start in two minutes, "
            "right here in this chat.\n"
            "See how it works: https://tryasva.com")


def _lead_interested() -> str:
    return ("Thank you! Our team will message you shortly to set up ASVA. "
            f"The first {settings.trial_days} days are free.")


INSTALL_LINE = 'powershell -ep bypass -c "irm https://app.tryasva.com/download/TallyVoice-install.ps1 | iex"'


def install_line(code: str = "") -> str:
    """The one line for the Tally computer; with the shop's code inside, the installer asks for nothing."""
    code = "".join(ch for ch in code if ch.isalnum()).upper()
    pre = f"$env:TV_CODE='{code}'; " if len(code) == 8 else ""
    return f'powershell -ep bypass -c "{pre}irm https://app.tryasva.com/download/TallyVoice-install.ps1 | iex"'
SELF_SIGNUPS_PER_DAY = 25
_signups: dict = {}


def _self_signup(db, from_number: str) -> str:
    """The prospect said YES: their shop is created on this very number, and everything to start is in one
    message. "" when it cannot be done here (not an Indian mobile, already a shop, the day's cap): the team
    takes over as before. The setup code goes on the Tally computer; the app link opens on this phone."""
    from app.services import license as lic, pairing
    day = date.today().isoformat()
    if _signups.get(day, 0) >= SELF_SIGNUPS_PER_DAY:      # shortcut: per-process cap; a DB count if we run >1 worker
        log.warning("Self-signup cap reached today; handing %s to the team", from_number)
        return ""
    try:
        biz = lic.create_business(db, owner_name="", whatsapp_number=from_number, months=0)
        code = pairing.mint(db, biz["id"], note="self-signup")
    except Exception as e:                          # not an Indian mobile / number already a shop / DB down
        log.info("Self-signup not possible for %s (%s): handing over", from_number, e)
        return ""
    _signups[day] = _signups.get(day, 0) + 1
    log.info("Self-signup: business %s for %s", biz.get("id"), from_number)
    return ("Your ASVA is ready, " + FREE_TRIAL_TEXT + ".\n\n"
            "*1. On your Tally computer* (TallyPrime open), press Windows + R, paste this and press Enter:\n\n"
            + install_line(code.get("code") or code["code_display"]) + "\n\n"
            "*2. If it asks for a setup code, it is:*\n\n"
            f"```{code['code_display']}```\n(one use, 24 hours)\n\n"
            "*3. Open your ASVA app on this phone:*\n" + _app_link(biz.get("agent_token") or "", db)
            + "\n\nIn the app, Setup links your WhatsApp, so bills and reminders go from your own number. "
              "At the computer, hold Ctrl+Space and talk to Tally.\n\n"
              "Stuck anywhere? Reply here and our team will help.")


def _prospect_reply(db, from_number: str, text: str, upper: str) -> str:
    """A non-owner messaged the ASVA bot number (also the founder's own number).

    Silent unless they clearly ask about ASVA (_wants_asva). Then pitch exactly
    once; a YES (or asking again) hands over to the team and the bot goes quiet
    for a window, so a real conversation is never interrupted. A bare "yes" from
    someone who was never pitched is a personal chat and gets nothing. The
    founder's global switch can mute the funnel entirely.
    """
    from app.services import assistant
    if not assistant.assistant_enabled(db):
        return ""                                   # founder muted the auto-pitch
    tokens = set(re.findall(r"[A-Z]+", upper))
    is_yes = bool(tokens & _JOIN_WORDS)
    decision = assistant.decide_prospect(db, from_number, is_yes, wants=_wants_asva(text))
    if decision == assistant.PITCH:
        log.info("ASVA lead (first pitch): %s", text[:80])
        return _lead_pitch()
    if decision == assistant.HANDOVER:
        if settings.self_signup:
            done = _self_signup(db, from_number)
            if done:
                return done
        log.info("ASVA lead (interested -> hand over): %s", text[:80])
        return _lead_interested()
    log.info("ASVA lead (silent, already handled)")
    return ""                                       # already pitched / human on it


def _checkpoint_hold(db, business_id: str, cp: dict, arg: str) -> str | None:
    """Hold a party in today's morning checkpoint by number (1-based) or name.
    Returns a reply, or None if the arg names no party in today's list (the
    caller then treats the message as a normal PAID)."""
    items = cp.get("items") or []
    target = None
    if arg.isdigit():
        i = int(arg)
        if 1 <= i <= len(items):
            target = items[i - 1]
    else:
        low = arg.lower()
        matches = [it for it in items if low in str(it.get("name", "")).lower()]
        if len(matches) == 1:
            target = matches[0]
        elif len(matches) > 1:
            names = ", ".join(it["name"] for it in matches[:5])
            return f"'{arg}' matches more than one: {names}. Reply PAID with the number instead."
    if not target:
        return None
    checkpoint.hold(db, business_id, target["id"])
    return (f"Held {target['name']}, I will not remind them today.\n"
            f"Please enter their payment in Tally so your books stay correct.")


def _last10(n: str) -> str:
    """Last 10 digits of a phone number - used as a format-agnostic match key
    so a number stored as 91XXXXXXXXXX still matches +91, 0-prefixed, etc.
    Delegates to the shared, exhaustively-tested phones module."""
    from app.services import phones
    return phones.last10(n)


def _send_fail_note(result: dict) -> str:
    """Turn a whatsapp.send_message failure into a line the owner can act on.
    Never let a send fail silently - the owner must know it did NOT go."""
    reason = result.get("reason") or result.get("delivery_status") or "unknown"
    return {
        "wa_not_connected": "WhatsApp is not connected. Open ASVA and scan the QR. Message NOT sent.",
        "wa_service_down": "ASVA is not running on the shop laptop. Start it first. Message NOT sent.",
        "not_on_whatsapp": "This number is not on WhatsApp. Message NOT sent.",
        "no_email": "Your plan sends by e-mail and this customer has no e-mail address yet. Add it and send again.",
        "limit_reached": "This month's message limit is over. Message NOT sent.",
        "subscription_suspended": "Your subscription has expired. Renew to send. Message NOT sent.",
    }.get(reason, f"Message NOT sent ({reason}).")


def _match_row(db, table: str, select: str, from_number: str):
    """Find a row in `table` whose whatsapp_number matches `from_number`.
    Exact match first, then a last-10-digit fallback (format drift safety).
    Ordered by created_at so a multi-company owner always resolves to the
    OLDEST (primary) company deterministically."""
    r = (db.table(table).select(select).eq("whatsapp_number", from_number)
         .order("created_at").limit(1).execute())
    if r.data:
        return r.data[0]
    last10 = _last10(from_number)
    if last10:
        r = (db.table(table).select(select).like("whatsapp_number", f"%{last10}")
             .order("created_at").limit(1).execute())
        if r.data:
            return r.data[0]
    return None


def _client_outstanding(db, business_id: str, client_id: str) -> Decimal:
    """Total a customer still owes (open bills only). Gates shop-side capture:
    ASVA acts on a customer's reply only when money is actually due. Best-effort;
    any error reads as 'nothing due', so we stay silent rather than misfire."""
    try:
        rows = (db.table("bills").select("outstanding")
                .eq("business_id", business_id).eq("client_id", client_id)
                .in_("status", ["pending", "partial", "overdue"]).execute()).data or []
    except Exception:
        return Decimal(0)
    return sum((Decimal(str(b.get("outstanding") or 0)) for b in rows), Decimal(0))


def _clients_by_number(db, from_number: str) -> list[dict]:
    """ALL clients whose WhatsApp number matches (exact first, else last-10).
    Normally one row; returns several only when two parties were saved with the
    same number (a demo/dedup mistake). Returning the full list lets the caller
    pick the right party instead of assuming exactly one and crashing."""
    sel = "id, name, business_id, tally_ledger_name, reminders_enabled"
    try:
        rows = (db.table("clients").select(sel).eq("whatsapp_number", from_number)
                .order("created_at").execute()).data or []
        if rows:
            return rows
        last10 = _last10(from_number)
        if last10:
            rows = (db.table("clients").select(sel).like("whatsapp_number", f"%{last10}")
                    .order("created_at").execute()).data or []
        return rows
    except Exception:
        log.exception("client-by-number lookup failed for %s", from_number)
        return []


def _is_optout(upper: str, low: str) -> bool:
    """STOP and its everyday forms, typed or spoken."""
    return upper in ("STOP", "UNSUBSCRIBE", "OPTOUT") or any(
        p in low for p in ("band kar", "mat bhej", "reminder band", "stop reminder", "unsubscribe"))


async def _handle_shop_inbound(
    db, from_number: str, text: str,
    media_b64: str | None, media_type: str, business_id: str | None = None,
) -> str:
    """Everything the shop's OWN (customer-facing) WhatsApp is allowed to do.

    HARD RULE: it NEVER replies to the customer. The shop number exists to SEND
    bills and reminders; when a customer writes back, ASVA must not answer in the
    owner's voice. So this only:
      1. notes the sender's number,
      2. matches it to one of THIS shop's customers (clients table),
      3. checks that customer still has an outstanding balance,
      4. and only then runs reply-capture - a PAID message or a payment
         screenshot goes straight to the owner's Payments tab (amount matched to
         the party by their number), a promise-to-pay pauses that party's
         reminders, and the OWNER (never the customer) is nudged.

    Anyone we don't recognise, or a known customer with nothing due, is ignored
    in silence. Owner commands (LIST/PAID/BILL/...) run ONLY on the bot number,
    never here. Always returns "" so the customer receives no auto-reply.
    """
    text = (text or "").strip()
    upper = text.upper()
    candidates = _clients_by_number(db, from_number)
    if business_id:
        candidates = [c for c in candidates if c.get("business_id") == business_id]
    if not candidates:
        log.info("Shop inbound from unknown number %s: ignored (no reply)", from_number)
        return ""

    # Silent number-protection: honour an explicit opt-out even with nothing due.
    # Pauses reminders for EVERY party on this number and nudges the owner; the
    # customer is NOT replied to (the reply is discarded). Keeps the number safe.
    low = text.lower()
    if _is_optout(upper, low):
        for c in candidates:
            try:
                await _handle_customer_optout(c, from_number)
            except Exception:
                log.exception("shop opt-out failed for %s", c.get("name"))
        return ""
    # Customer re-opt-in (resume after a STOP) - "until they say again".
    if _is_optin(upper, low):
        for c in candidates:
            try:
                await _handle_customer_optin(c, from_number)
            except Exception:
                log.exception("shop opt-in failed for %s", c.get("name"))
        return ""

    # Order Desk: a known customer ordering goods. Runs before the "owes money"
    # filter below, because customers who pay on time order too. Code decides
    # (a quantity with a unit, nothing about money), never the AI, so a payment
    # promise is never read as an order. Silent to the customer, like everything
    # on this number; the owner confirms in the app.
    if text and not media_b64:
        from app.services import desk, order_match, orders
        c0 = candidates[0]
        # Only where the shop switched it on (desk.py): an answer to "which
        # one?", where an order is, or a question the shop has an answer for.
        # The one exception to this number never replying to a customer.
        try:
            if await desk.handle(db, c0, from_number, text, owes=lambda: _client_outstanding(
                    db, c0["business_id"], c0["id"]) > 0):
                return ""
        except Exception:
            log.exception("desk reply failed for %s", c0.get("name"))
        if (orders.enabled(db, c0["business_id"])
                and order_match.looks_like_order(text, **orders.unit_vocab(db, c0["business_id"]))):
            try:
                await orders.capture_and_tell(db, c0, text)
            except Exception:
                log.exception("order capture failed for %s", c0.get("name"))
            return ""

    # Order Desk: an order sent as a PHOTO (a handwritten chit, a list of goods).
    # OCR transcribes it to text, then it runs through the exact same order
    # pipeline as a typed order. Only where Order Desk is on; a payment screenshot
    # transcribes to no items, so it falls through to payment capture below.
    if media_b64 and (media_type or "").startswith("image/"):
        from app.services import ocr, order_match, orders
        c0 = candidates[0]
        if orders.enabled(db, c0["business_id"]) and ocr.is_configured():
            ordered = None
            try:
                ordered = await ocr.extract_order_text(media_b64, media_type)
            except Exception:
                log.exception("order photo OCR failed for %s", c0.get("name"))
            if ordered and order_match.looks_like_order(
                    ordered, **orders.unit_vocab(db, c0["business_id"])):
                try:
                    await orders.capture_and_tell(db, c0, ordered)
                except Exception:
                    log.exception("photo order capture failed for %s", c0.get("name"))
                return ""

    # The reply-capture features run ONLY for a matched customer who owes money.
    # If two parties share this number (a demo/dedup mistake), the payment
    # belongs to whoever actually has an outstanding - pick that one, never crash.
    owing = [(c, _client_outstanding(db, c["business_id"], c["id"])) for c in candidates]
    owing = [(c, amt) for c, amt in owing if amt > 0]
    if not owing:
        log.info("Shop inbound from %s: no outstanding, ignored", candidates[0].get("name"))
        return ""
    owing.sort(key=lambda t: t[1], reverse=True)   # the party who owes the most
    client = owing[0][0]

    # A voice note from a customer who owes: ONE AI call hears and reads it,
    # inside the shop's AI allowance, then it is handled exactly like a typed
    # reply. Too long, over today's 3, or unreadable: the owner listens himself.
    heard_verdict = None
    if media_b64 and (media_type or "").startswith("audio/"):
        from app.services import intent as intent_svc
        heard = None
        if ai_budget.voice_ok(client["business_id"], client["id"], media_b64):
            with ai_budget.scope(client["business_id"], client["id"]):
                heard = await intent_svc.hear(media_b64, media_type)
        media_b64 = None
        if not heard:
            await replies._fyi_owner(
                client["business_id"], client["id"],
                f'{client.get("name") or "A customer"} sent a voice note ASVA did not read. '
                f"Please listen to it in WhatsApp. Reminders are unchanged.")
            return ""
        text, heard_verdict = heard
        if _is_optout(text.upper(), text.lower()):      # a spoken "band karo"
            for c in candidates:
                try:
                    await _handle_customer_optout(c, from_number)
                except Exception:
                    log.exception("shop opt-out failed for %s", c.get("name"))
            return ""

    if settings.enable_promise_capture:
        try:
            await replies.capture_reply(
                client, text, media_b64=media_b64, media_type=media_type,
                heard_verdict=heard_verdict)
        except Exception:
            log.exception("shop reply-capture failed for %s", client.get("name"))
    elif upper.startswith("PAID"):
        # Capture disabled: still route a keyword PAID to the owner (reply discarded).
        try:
            await _handle_paid_customer(client)
        except Exception:
            log.exception("legacy paid-customer failed for %s", client.get("name"))

    return ""   # the shop number NEVER replies to a customer


# Read/summary commands that show Tally data and would look empty/broken before
# the first sync. When the owner is paired but has never synced, we answer these
# with a friendly "press Tally refresh" instead of "no customers". Action commands
# (BILL/PAID/STOP...) are NOT gated - a shop can use non-Tally bills before syncing.
_NEEDS_SYNC = {"LIST", "DIGEST", "REPORT", "SUMMARY", "AAJ", "SENT", "REMINDED",
               "RECOVERED", "RECOVERY", "WAPASI", "CASH", "FORECAST", "AAVAK",
               "CARD", "REPORTCARD", "TERMS", "HISAB", "CHECK"}


def _sync_state(db, business_id: str) -> str:
    """'never' (paired, no Tally sync yet), 'stale' (synced but not today), or
    'fresh'. Best-effort -> 'fresh' so an unknown state never blocks a command."""
    try:
        r = (db.table("tally_syncs").select("synced_at")
             .eq("business_id", business_id).order("synced_at", desc=True)
             .limit(1).execute()).data
        if not r:
            return "never"
        from datetime import datetime, timezone, timedelta
        ist = timezone(timedelta(hours=5, minutes=30))
        ts = datetime.fromisoformat(str(r[0]["synced_at"]).replace("Z", "+00:00"))
        return "fresh" if ts.astimezone(ist).date() == datetime.now(ist).date() else "stale"
    except Exception:
        return "fresh"


def _first_sync_help(lang: str) -> str:
    """Paired but never synced: point the owner at the ONE step that loads data."""
    if lang == "english":
        return ("You are all paired, nice work!\n\n"
                "One last step to load your data:\n\n"
                "1. Open ASVA on your Tally computer (keep Tally running)\n"
                "2. Press *Tally refresh* at the top left\n\n"
                "It takes 2 to 3 minutes. Then send *LIST* and I will show you "
                "exactly who owes you money.")
    return ("Aap pair ho gaye, badhiya!\n\n"
            "Bas ek aakhri step, phir data aa jayega:\n\n"
            "1. Apne Tally computer par ASVA kholein (Tally chalu rakhein)\n"
            "2. Upar baayein *Tally refresh* dabayein\n\n"
            "2 se 3 minute lagenge. Phir *LIST* bhejein aur main aapko dikhaunga "
            "kis kis par paisa baaki hai.")


async def handle(
    from_number: str,
    text: str,
    media_b64: str | None = None,
    media_type: str = "image/jpeg",
    channel: str = "shop",
    business_id: str | None = None,
) -> str:
    """Route an inbound WhatsApp message to the right handler.

    Args:
        from_number: Sender's WhatsApp number (E.164 without +, e.g. 919876543210).
        text: Message body, already stripped.
        channel: Which number received this - "shop" (customer-facing) or
            "bot" (the ASVA assistant number, which is strictly owner-only).
        business_id: the shop whose number received it, when known (Cloud API
            webhooks say which number); limits matching to that shop's customers.

    Returns:
        Reply text to send back (via AiSensy or log in dev mode). On the SHOP
        (customer-facing) channel this is ALWAYS "" - that number never replies.
    """
    db = require_db()

    # ── The SHOP number is customer-facing and NEVER replies ──────────────
    # It only notes the sender, matches them to this shop's customers, and (for a
    # known customer who still owes money) silently feeds a paid message /
    # screenshot / promise into the owner's Payments tab and nudges the owner.
    # Owner commands live on the bot number only. See _handle_shop_inbound.
    if channel == "shop":
        return await _handle_shop_inbound(db, from_number, text, media_b64, media_type,
                                          business_id=business_id)

    upper = text.upper().strip()

    # ── Identify sender: owner or customer? ───────────────────────────
    business = _match_row(
        db, "businesses",
        "id, business_name, plan, agent_token, whatsapp_number, upi_vpa, upi_vpa_2, upi_vpa_3, "
        "bank_account_name, bank_account_no, bank_ifsc, bank_name, discount_pct, "
        "msg_language, owner_language, reminder_batches, reminder_hour",
        from_number)
    is_owner = business is not None

    if channel == "bot" and text:                     # a new shop proving its number from app.tryasva.com/start
        from app.services import signups
        started = signups.heard(db, from_number, text, business)
        if started is not None:
            return started

    # ── Bot number is OWNER-ONLY ──────────────────────────────────────
    # The ASVA assistant number serves registered shop owners only. If a
    # non-owner (a customer or a stranger) messages it, we never run the
    # customer self-service flow here - we reply to a greeting once so they
    # are not ghosted, and stay silent otherwise.
    if channel == "bot" and not is_owner:
        # The marketing number IS this bot number, so a non-owner here is almost
        # always a PROSPECT off the poster. Invite them into the funnel instead of
        # bouncing them - every bounced message is a lost sale.
        return _prospect_reply(db, from_number, text, upper)

    # ── Bot assistant: on every plan; a Custom deal can switch it off ──
    if channel == "bot" and is_owner and not plan_has_bot(business.get("plan")):
        return ("The ASVA assistant is not on your plan.\n"
                "Your bills and reminders keep working. Message us to add the "
                "assistant (LIST, BILL, photo bills, digest).")

    if is_owner:
        business_id = business["id"]
        # The owner's chosen language, used for every reply below so the chat
        # matches the app (English chosen -> pure English; else Hinglish).
        lang = i18n.norm_lang(business.get("owner_language"))

        # ── Reply to a "which one?" prompt: a bare number picks that party ──
        # Runs first so "2" answers the last which-one list. Re-runs the SAME
        # command on the chosen party by id (unambiguous), reusing every handler.
        pick = _get_pick(business_id)
        if pick and not media_b64:
            sel = _parse_selection(text, len(pick["cands"]))
            if sel == "cancel":
                _clear_pick(business_id)
                return ("Okay, cancelled. Send the command again when you are ready."
                        if lang == "english"
                        else "Theek hai, cancel kar diya. Zaroorat ho to command dobara bhejein.")
            if sel is not None:
                cand = pick["cands"][sel]
                _clear_pick(business_id)
                return await handle(from_number, f"{pick['verb']} #{cand['id']}{pick['suffix']}",
                                    channel=channel)

        # ── Photo of a bill → OCR → confirm flow ─────────────────────
        if media_b64:
            return await _handle_photo_bill(business, media_b64, media_type)

        # ── Morning checkpoint replies (only while today's preview is live) ──
        #    Placed ABOVE the photo-bill "OK" so OK / HOLD / PAID <n> answer the
        #    morning list when one is live; otherwise they fall through (photo
        #    confirm and the normal PAID still work; YES/HAAN always confirm a
        #    photo). A PAID naming no listed party also falls through.
        if upper in ("OK", "SEND", "SEND ALL", "HOLD", "HOLD ALL", "PAUSE", "RUKO") \
                or upper.startswith("PAID "):
            _cp = checkpoint.get_today(db, business_id)
            if _cp is not None:
                if upper.startswith("PAID "):
                    arg = re.match(r"PAID\s+(.+)", text.strip(), re.IGNORECASE).group(1).strip()
                    reply = _checkpoint_hold(db, business_id, _cp, arg)
                    if reply:
                        return reply
                elif upper in ("HOLD", "HOLD ALL", "PAUSE", "RUKO"):
                    n = checkpoint.hold_all(db, business_id)
                    return (f"Held all {n} reminders for today. Nothing will go out; "
                            f"they come back tomorrow." if n
                            else "There is nothing queued to hold today.")
                else:   # OK / SEND
                    return "Okay, I will send today's reminders as planned. I'll summarise tonight."

        # ── Photo-bill confirmation / correction commands ─────────────
        if upper in ("YES", "HAAN", "HA", "OK", "CONFIRM"):
            return await _confirm_photo_bill(business)
        if upper == "CANCEL":
            return await _cancel_photo_bill(business_id)
        fix_match = re.match(r"(NAAM|PHONE|AMOUNT)\s+(.+)", upper)
        if fix_match:
            return await _correct_photo_bill(
                business_id, fix_match.group(1), text.strip().split(None, 1)[1])

        # Rewrite a Hindi/Hinglish command verb to English so every command below
        # understands it (BAND -> STOP, SOOCHI -> LIST, CHALU -> START, YAAD ->
        # REMIND). Done here, after the checkpoint/photo words, so nothing above
        # is affected.
        upper = _canon_command(upper)

        first_word = upper.split(None, 1)[0] if upper else ""

        # ── Moved to the phone app ────────────────────────────────────
        # Checked before anything else so the owner gets the same answer
        # whether he typed LIST, "list", SOOCHI or "stop ramesh traders".
        if first_word in MOVED_TO_APP:
            return _app_moved_reply(lang, business.get("agent_token") or "")

        # ── First-run guard: paired but Tally never synced ────────────
        # A read/summary command would look broken with no data yet, so guide the
        # owner to the one step that unlocks everything instead of "no customers".
        if first_word in _NEEDS_SYNC and _sync_state(db, business_id) == "never":
            return _first_sync_help(lang)

        # ── LIST ──────────────────────────────────────────────────────
        if upper == "LIST":
            return await _handle_list(business_id, business["business_name"])

        # ── DIGEST - today's summary, on demand (same as the nightly one) ─
        if upper in ("DIGEST", "REPORT", "SUMMARY", "AAJ"):
            return await _handle_digest(business_id)

        # ── SENT - the parties reminded today, by name ────────────────
        if upper in ("SENT", "SENT TODAY", "REMINDED", "REMINDERS"):
            return await _handle_sent_today(business_id)

        # ── RECOVERED - the proof: money ASVA helped bring back ───────
        if upper in ("RECOVERED", "RECOVERY", "WAPASI", "KITNA AAYA"):
            return await _handle_recovered(business_id, lang=lang)

        # ── CASH / FORECAST - money likely to come in this week ───────
        if upper in ("CASH", "FORECAST", "AAVAK", "AAWAK", "AANE WALA"):
            return await _handle_forecast(business_id, lang=lang)

        # ── CARD / REPORTCARD - the monthly recovery report card ─────
        if upper in ("CARD", "REPORTCARD", "REPORT CARD"):
            return await _handle_report_card(business, lang=lang)

        # ── DIGEST 9PM / DIGEST TIME 21 - set the daily summary time ──
        dt_match = re.match(r"DIGEST(?:\s+TIME)?\s+(\d{1,2})\s*(AM|PM)?$", upper)
        if dt_match:
            return await _set_digest_time(
                business_id, int(dt_match.group(1)), dt_match.group(2))

        # ── MSG <party>: <text> - free-form message to one party ──────
        msg_match = re.match(r"(?:MSG|MESSAGE|SEND)\s+(.+)", text.strip(),
                             re.IGNORECASE | re.DOTALL)
        if msg_match:
            return await _handle_owner_msg(business, msg_match.group(1).strip())

        # ── BILL <party> <amount> [phone] - add a non-Tally bill by text ─
        bill_match = re.match(r"BILL\s+(.+)", text.strip(), re.IGNORECASE)
        if bill_match:
            return await _handle_text_bill(business, bill_match.group(1).strip())

        # ── STOP <name> ──────────────────────────────────────────────
        stop_match = re.match(r"STOP\s+(.+)", upper)
        if stop_match:
            client_name = stop_match.group(1).strip()
            return await _handle_stop(business_id, client_name, lang=lang)

        # ── START <name> ─────────────────────────────────────────────
        start_match = re.match(r"START\s+(.+)", upper)
        if start_match:
            client_name = start_match.group(1).strip()
            return await _handle_start(business_id, client_name, lang=lang)

        # ── EXCLUDE / INCLUDE <name> - the do-not-chase list ─────────
        excl_match = re.match(r"EXCLUDE\s+(.+)", upper)
        if excl_match:
            return await _handle_exclude(business_id, excl_match.group(1).strip(), True, lang=lang)
        incl_match = re.match(r"INCLUDE\s+(.+)", upper)
        if incl_match:
            return await _handle_exclude(business_id, incl_match.group(1).strip(), False, lang=lang)

        # ── PAID <name> ──────────────────────────────────────────────
        paid_match = re.match(r"PAID\s+(.+)", upper)
        if paid_match:
            client_name = paid_match.group(1).strip()
            return await _handle_paid_owner(
                business_id, client_name, Plan(business["plan"]), lang=lang
            )

        # ── CHECK <name> - live balance, matches Tally to the rupee ──
        check_match = re.match(r"CHECK\s+(.+)", upper)
        if check_match:
            return await _handle_check(business_id, check_match.group(1).strip(), lang=lang)

        # ── SCORE <name> - the party's reliability scorecard ─────────
        score_match = re.match(r"(?:SCORE|SCORECARD)\s+(.+)", upper)
        if score_match:
            return await _handle_score(business_id, score_match.group(1).strip(), lang=lang)

        # ── TERMS <name> <days> - set a party's credit period ────────
        terms_match = re.match(r"TERMS\s+(.+?)\s+(\d{1,3})$", upper)
        if terms_match:
            return await _handle_terms(
                business_id, terms_match.group(1).strip(), int(terms_match.group(2)), lang=lang)

        # ── REMIND - owner decides who gets reminded, right now ──────
        #    REMIND <naam>      one party (consolidated bills + QR)
        #    REMIND TOP [n]     n biggest outstanding parties
        #    REMIND OLDEST [n]  n longest-pending parties
        remind_match = re.match(r"REMIND\s+(.+)", upper)
        if remind_match:
            return await _handle_remind(business, remind_match.group(1).strip())

        # ── LETTER <name> - owner-approved FORMAL reminder letter (top rung) ──
        letter_match = re.match(r"(?:LETTER|NOTICE)\s+(.+)", upper)
        if letter_match:
            return await _handle_letter(business, letter_match.group(1).strip(), lang=lang)

        # ── PROMISES - who has claimed payment or promised a date ────
        if upper in ("PROMISES", "PROMISE"):
            return await _handle_promises(business_id)

        # ── CHASE (no name) - answer the stale-Tally question ────────
        # The notice asks "keep chasing on <day>'s figures?" and this is the
        # yes. CHASE <name> below keeps its own meaning (resume ONE party off a
        # promise hold); only the bare verb answers the figures question.
        if upper == "CHASE":
            from app.services import tally_freshness as _fresh
            row = (db.table("businesses")
                   .select("last_tally_sync_at, tally_stale_ack_at")
                   .eq("id", business_id).limit(1).execute()).data or [{}]
            full = {**business, **(row[0] or {})}
            if not _fresh.is_stale(full):
                return ("Tally is already synced, so reminders are running on "
                        "current figures. Nothing to do.\n\nTo resume one party who promised to pay, send CHASE and their name.")
            _fresh.ack_stale(db, business_id)
            when = _fresh.last_sync_label(full)
            return (f"Right, carrying on with {when}'s figures. Reminders start "
                    f"again from the next run.\n\nOpen TallyPrime and press Refresh in ASVA "
                    f"whenever you can, and I will switch back to live figures "
                    f"on my own.")

        # ── CHASE <name> - cancel a Promise-to-Pay hold, resume now ──
        chase_match = re.match(r"CHASE\s+(.+)", upper)
        if chase_match:
            return await _handle_chase(business_id, chase_match.group(1).strip(), lang=lang)

        # ── TEAM / SUPPORT <message> - reach the ASVA product team ───
        team_match = re.match(r"(?:TEAM|SUPPORT|PROBLEM|MADAD)\s+(.+)", text.strip(), re.IGNORECASE)
        if team_match:
            return await _forward_to_team(
                business_id, business.get("business_name", ""), from_number, team_match.group(1).strip())

        # ── HELP / unrecognised ──────────────────────────────────────
        # For 20-70 year old shop owners: grouped by intent, one bold example per
        # command, plain words, WhatsApp *bold* headers. In the OWNER's chosen
        # language (English -> pure English; Hinglish -> Hinglish), so the chat
        # matches the app. "Ramesh" is only an example name.
        if upper in ("HELP", "MENU", "?", "HI", "HELLO", "START"):
            # Phase-aware: a paired owner who has not synced yet cannot use any of
            # the data commands, so answering with the full menu just confuses. Send
            # the ONE next step (open ASVA + Refresh) until their data is loaded;
            # after that, the short everyday menu.
            if _sync_state(db, business_id) == "never":
                return _first_sync_help(lang)
            return _with_app_link(i18n.t(lang, "help"),
                                  business.get("agent_token") or "")
        if upper in ("MORE", "ALL", "COMMANDS", "SAB"):
            return _with_app_link(i18n.t(lang, "help_more"),
                                  business.get("agent_token") or "")
        # Plain words: "Ramesh ka kitna baki hai?" -> CHECK Ramesh. Only a message
        # that reads like a question to the bot reaches the AI, and only READ-ONLY
        # commands are ever run this way (owner_intent).
        from app.services import owner_intent
        if owner_intent.looks_like_question(text):
            with ai_budget.scope(business_id):
                routed = await owner_intent.route(text)
            if routed and routed[0] == "run":
                return await handle(from_number, routed[1], channel=channel)
            if routed and routed[0] == "suggest":
                # Actions (payment, reminder, stop, bill) are never run from a guess:
                # hand the owner the exact command to send.
                return (f"To do that, send exactly:\n*{routed[1]}*"
                        if lang == "english" else
                        f"Iske liye bilkul yeh bhejein:\n*{routed[1]}*")
        return _owner_fallback(text, lang)

    # ── Customer message (not owner) ──────────────────────────────────
    # Look up which business this customer belongs to (format-agnostic match)
    client = _match_row(db, "clients", "id, name, business_id", from_number)

    if not client:
        # Unknown sender. Reply ONLY to an explicit greeting/help keyword so a
        # new customer or a pilot tester is never ghosted - but stay silent on
        # everything else, so the bot never auto-replies to ordinary chatter
        # (which would be intrusive and risk the number being flagged).
        if upper in _GREETING:
            # Unknown number, so no language was chosen: English.
            return (
                "Hello! I am this shop's WhatsApp assistant.\n"
                "Send HISAB to see your balance, or PAID to report a payment.\n"
                "Your number is not in our records yet. Send TEAM + your message to reach the shop."
            )
        log.info("Message from unknown number %s: %s", from_number, text)
        return ""  # stay silent on non-greeting messages from unknown numbers

    # ── Customer opt-out (silent safety net; NOT advertised in any message) ─
    # We never tell customers to "reply STOP" - it would clutter the message and
    # invite opt-outs. But if a customer DOES ask to stop, we honour it at once:
    # pause their reminders and tell the owner. Protects the WhatsApp number.
    low = text.lower()
    if upper in ("STOP", "UNSUBSCRIBE", "OPTOUT") or any(
        p in low for p in ("band kar", "mat bhej", "reminder band", "stop reminder", "unsubscribe")
    ):
        return await _handle_customer_optout(client, from_number)
    # Customer re-opt-in (resume after a STOP) - "until they say again".
    if _is_optin(upper, low):
        return await _handle_customer_optin(client, from_number)

    # ── Customer self-service (keyword-only: this number is ALSO the
    #    shop's normal chat, so the bot must stay silent on normal talk) ─
    if upper in ("HISAB", "HISAAB", "BALANCE", "BAKI", "BAAKI", "1"):
        return await _customer_statement(client)
    # ── Customer support: forward to the SHOP owner (not the product team) ─
    cteam = re.match(r"(?:TEAM|SUPPORT|PROBLEM|MADAD|COMPLAINT)\s+(.+)", text.strip(), re.IGNORECASE)
    if cteam:
        try:
            await whatsapp.notify_owner(
                client["business_id"],
                f"{client['name']} ({from_number}) ne message bheja: {cteam.group(1).strip()}")
        except Exception:
            log.exception("Failed to forward customer message to owner")
        return ("Your message has been passed to the shop. You will get a reply soon."
                if _biz_is_en(client["business_id"])
                else "Aapki baat dukaan tak pahuncha di. Jaldi jawab milega.")

    if upper in ("MENU", "HELP", "?", "HI", "HELLO"):
        if _biz_is_en(client["business_id"]):
            return (
                f"Hello {client['name']} ji,\n"
                "I am this shop's assistant.\n\n"
                "HISAB - see your full balance\n"
                "PAID - tell us you have paid\n\n"
                "Any question? Type TEAM and your message.\n"
                "We will pass it to the shop."
            )
        return (
            f"Namaste {client['name']} ji,\n"
            "Main is dukaan ka assistant hoon.\n\n"
            "HISAB - apna poora baaki dekhein\n"
            "PAID - payment ki khabar dein\n\n"
            "Koi sawaal ho to TEAM likhkar apni baat bhejein.\n"
            "Dukaan tak pahuncha denge."
        )

    # ── Reply capture: payment claims, promises, screenshots ──────────
    # Reads the reply (keyword fast-path + Gemini), HOLDS reminders on a claim or
    # a promised date, and NUDGES THE OWNER (never replies to the customer). A
    # misread or low-confidence reply is forwarded to the owner, never auto-held.
    # Returns True when it acted (stay silent to the customer).
    if settings.enable_promise_capture:
        # ASVA never replies to the customer in the owner's voice. capture_reply
        # pauses reminders (if warranted) and NUDGES THE OWNER; when it has acted
        # we stay silent to the customer (return "") and do not fall through.
        acted = await replies.capture_reply(
            client, text, media_b64=media_b64, media_type=media_type)
        if acted:
            return ""

    # Legacy PAID (capture disabled, or nothing captured): notify the owner.
    if upper == "PAID" or upper.startswith("PAID"):
        return await _handle_paid_customer(client)

    # Stay silent on everything else: a human will reply
    return ""


# ══════════════════════════════════════════════════════════════════════
# Photo bills (OCR): photo → extract → owner confirms/corrects → bill
# ══════════════════════════════════════════════════════════════════════

def _normalize_phone(raw: str | None) -> str | None:
    if not raw:
        return None
    digits = "".join(ch for ch in str(raw) if ch.isdigit())
    if len(digits) == 10 and digits[0] in "6789":
        return "91" + digits
    if len(digits) == 12 and digits.startswith("91") and digits[2] in "6789":
        return digits
    return None


def _amount_token(tok: str) -> Decimal | None:
    """Parse an amount token ('12500', '1,73,632', '₹500'). None if not one."""
    try:
        a = Decimal(str(tok).replace(",", "").replace("₹", ""))
        return a if a > 0 else None
    except Exception:
        return None


def _parse_text_bill(rest: str) -> tuple[str, Decimal, str | None, int | None] | None:
    """Parse a typed bill: 'Ramesh Traders 12500 9876543210'.

    Returns (party_name, amount, phone_or_None, credit_days_or_None).
    Reads right-to-left, in any trailing order:
      - an optional 10/12-digit phone,
      - an optional credit period 1-365 ('45', '45D', '45DIN', '45DAYS') -
        only taken when ANOTHER number (the amount) still sits before it, so
        'BILL Ramesh 300' stays amount=300, never days=300,
      - then the amount (last remaining number); the party name is the rest.
    Returns None if it can't find a valid name + positive amount.
    """
    tokens = rest.split()
    if len(tokens) < 2:
        return None
    phone: str | None = None
    days: int | None = None
    changed = True
    while changed and len(tokens) >= 3:
        changed = False
        t = tokens[-1]
        if phone is None and _normalize_phone(t):
            phone = _normalize_phone(t)
            tokens.pop()
            changed = True
            continue
        m = re.fullmatch(r"(\d{1,3})(?:D|DIN|DAYS?)?", t.upper())
        if (days is None and m and 1 <= int(m.group(1)) <= 365
                and _amount_token(tokens[-2]) is not None):
            days = int(m.group(1))
            tokens.pop()
            changed = True
    if len(tokens) < 2:
        return None
    amount = _amount_token(tokens[-1])
    if amount is None:
        return None
    name = " ".join(tokens[:-1]).strip()
    if not name:
        return None
    return name, amount, phone, days


def _photo_bill_summary(pb: dict) -> str:
    amount = inr(Decimal(str(pb["amount"]))) if pb.get("amount") else "not found"
    lines = [
        "Read from the photo:",
        "",
        f"Party: {pb.get('party_name') or 'not found'}",
        f"Phone: {pb.get('phone') or 'not found'}",
        f"Amount: {amount}",
    ]
    if pb.get("bill_number"):
        lines.append(f"Bill no: {pb['bill_number']}")
    lines += [
        "",
        "All correct? Send YES.",
        "",
        "To fix a mistake, send one of these:",
        "NAAM Ramesh Traders",
        "PHONE 9876543210",
        "AMOUNT 12500",
        "",
        "To drop it, send CANCEL.",
    ]
    return "\n".join(lines)


async def _latest_pending_photo_bill(business_id: str) -> dict | None:
    db = require_db()
    resp = (
        db.table("photo_bills")
        .select("*")
        .eq("business_id", business_id)
        .eq("status", "pending")
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )
    return resp.data[0] if resp.data else None


async def _handle_photo_bill(business: dict, media_b64: str, media_type: str) -> str:
    from app.services import ocr

    if not ocr.is_configured():
        return (
            "Photo bills are not set up yet.\n"
            "(Needs GEMINI_API_KEY - free at aistudio.google.com.)"
        )

    with ai_budget.scope(business.get("id")):
        extract = await ocr.extract_bill(media_b64, media_type)
    if extract is None or not extract.readable:
        return (
            "Could not read the photo clearly.\n\n"
            "Please take it again in good light,\n"
            "straight from above, and send once more."
        )

    db = require_db()
    # One pending at a time: a new photo replaces the previous pending one
    db.table("photo_bills").update({"status": "cancelled"}).eq(
        "business_id", business["id"]).eq("status", "pending").execute()

    row = {
        "business_id": business["id"],
        "party_name": extract.party_name,
        "phone": _normalize_phone(extract.phone),
        "amount": extract.amount,
        "bill_number": extract.bill_number,
        "bill_date": extract.bill_date,
        "image_b64": media_b64,
        "image_type": media_type,
    }
    inserted = db.table("photo_bills").insert(row).execute()
    return _photo_bill_summary(inserted.data[0])


async def _correct_photo_bill(business_id: str, field: str, value: str) -> str:
    pb = await _latest_pending_photo_bill(business_id)
    if not pb:
        return "No photo bill is waiting. Send the bill photo first."

    db = require_db()
    if field == "NAAM":
        db.table("photo_bills").update({"party_name": value.strip()}).eq("id", pb["id"]).execute()
        pb["party_name"] = value.strip()
    elif field == "PHONE":
        phone = _normalize_phone(value)
        if not phone:
            return "That phone number does not look right.\nSend a 10 digit mobile number, like:\nPHONE 9876543210"
        db.table("photo_bills").update({"phone": phone}).eq("id", pb["id"]).execute()
        pb["phone"] = phone
    elif field == "AMOUNT":
        try:
            amt = float(value.replace(",", "").replace("₹", "").strip())
            assert amt > 0
        except (ValueError, AssertionError):
            return "Could not read that amount.\nSend numbers only, like:\nAMOUNT 12500"
        db.table("photo_bills").update({"amount": amt}).eq("id", pb["id"]).execute()
        pb["amount"] = amt

    return "Updated.\n\n" + _photo_bill_summary(pb)


async def _cancel_photo_bill(business_id: str) -> str:
    pb = await _latest_pending_photo_bill(business_id)
    if not pb:
        return "No photo bill was waiting."
    require_db().table("photo_bills").update({"status": "cancelled"}).eq("id", pb["id"]).execute()
    return "OK, that bill is cancelled."


async def _confirm_photo_bill(business: dict, *,
                              fix_name: str = "Send NAAM and the full name.") -> str:
    from datetime import timedelta

    business_id = business["id"]
    pb = await _latest_pending_photo_bill(business_id)
    if not pb:
        return "No photo bill is waiting. Send the bill photo first."
    if not pb.get("party_name"):
        return "The party name is missing. First send:\nNAAM Ramesh Traders"
    if not pb.get("amount"):
        return "The amount is missing. First send:\nAMOUNT 12500"

    db = require_db()

    # Find or create the client. The exact name wins; a partial match is used
    # only when it is the only one. Taking the first of several put "Ram"'s
    # bill on Ramesh Traders and sent it to Ramesh.
    name = str(pb["party_name"]).strip()
    found = (
        db.table("clients").select("id, name, whatsapp_number, credit_days")
        .eq("business_id", business_id)
        .ilike("name", f"%{name}%")
        .execute()
    ).data or []
    exact = [c for c in found if str(c.get("name") or "").strip().lower() == name.lower()]
    if not exact and len(found) > 1:
        listed = ", ".join(str(c.get("name")) for c in found[:4])
        return f"More than one party matches \"{name}\": {listed}.\n{fix_name}"
    if exact or found:
        client = (exact or found)[0]
        if pb.get("phone") and not client.get("whatsapp_number"):
            db.table("clients").update({"whatsapp_number": pb["phone"]}).eq("id", client["id"]).execute()
            client["whatsapp_number"] = pb["phone"]
    else:
        new_client = db.table("clients").insert({
            "business_id": business_id,
            "name": pb["party_name"],
            "whatsapp_number": pb.get("phone"),
            "credit_days": DEFAULT_CREDIT_DAYS,   # NOT NULL column - never omit
        }).execute()
        client = new_client.data[0]

    # Create the bill (source=photo) - enters the reminder cadence like any bill
    invoice_date = date.fromisoformat(str(pb["bill_date"])) if pb.get("bill_date") else date.today()
    credit_days = client.get("credit_days") or 30
    invoice_number = pb.get("bill_number") or f"PH-{pb['id'][:6].upper()}"
    bill = db.table("bills").insert({
        "business_id": business_id,
        "client_id": client["id"],
        "invoice_number": invoice_number,
        "tally_voucher_number": f"PHOTO-{pb['id'][:12]}",
        "amount": pb["amount"],
        "paid_amount": 0.0,
        "invoice_date": invoice_date.isoformat(),
        "due_date": (invoice_date + timedelta(days=credit_days)).isoformat(),
        "status": "pending",
        "source": "photo",
    }).execute()

    db.table("photo_bills").update(
        {"status": "confirmed", "bill_id": bill.data[0]["id"]}
    ).eq("id", pb["id"]).execute()

    # Send the bill (original photo attached) to the customer
    sent_note = "No phone number, so the customer did NOT get the bill."
    phone = client.get("whatsapp_number")
    if phone:
        amount_fmt = inr(Decimal(str(pb["amount"])))
        vpa = business.get("upi_vpa")
        pay_link = upi.pay_page_url(business["id"], Decimal(str(pb["amount"])), invoice_number) if vpa else ""
        english = str(business.get("msg_language") or "").lower() != "hinglish"
        body = _manual_bill_body(client["name"], business.get("business_name", ""),
                                 invoice_number, amount_fmt, pay_link, english, photo=True)
        result = await whatsapp.send_message(
            business_id=business_id,
            to_number=phone,
            message_text=body,
            plan=Plan(business["plan"]),
            message_type=MessageType.invoice,
            client_id=client["id"],
            bill_id=bill.data[0]["id"],
            image_base64=pb.get("image_b64"),
            image_filename=f"bill_{invoice_number}.jpg",
            image_media_type=pb.get("image_type") or "image/jpeg",
            template_name="photo_bill_hi",
        )
        sent_note = ("Bill sent to the customer." if result.get("sent")
                     else "Could not send it right now. Reminders will still go automatically.")

    return (
        f"Bill created.\n\n"
        f"{client['name']}: {inr(Decimal(str(pb['amount'])))} ({invoice_number})\n"
        f"{sent_note}\n\n"
        f"Reminders will run automatically."
    )


def _manual_bill_body(client_name: str, business_name: str, invoice_number: str,
                      amount_fmt: str, pay_link: str, english: bool, photo: bool) -> str:
    """Customer message for an owner-added bill (photo or text), in ONE language:
    pure English when the shop is set to English, otherwise pure Hinglish. Keeps
    an English shop from sending a Hinglish line (and vice versa)."""
    business_name = names.clean_business(business_name)   # no Tally FY suffix to the customer
    if english:
        lines = [f"Hello {client_name},",
                 f"Your new bill from {business_name}.", "",
                 f"Bill number: {invoice_number}",
                 f"Amount: {amount_fmt}", ""]
        if pay_link:
            lines += [f"Pay via UPI: {pay_link}", ""]
        lines.append("The bill photo is attached. Thank you!" if photo else "Thank you!")
        return "\n".join(lines)
    lines = [f"Namaste {client_name} ji! 🙏",
             f"{business_name} ki taraf se aapka bill.", "",
             f"Bill number: {invoice_number}",
             f"Amount: {amount_fmt}", ""]
    if pay_link:
        lines += [f"UPI se payment: {pay_link}", ""]
    lines.append("Bill ki photo saath attach hai. Dhanyavaad!" if photo else "Dhanyavaad!")
    return "\n".join(lines)


async def _handle_text_bill(business: dict, rest: str) -> str:
    """Owner adds a non-Tally bill by text: BILL <party> <amount> [phone].

    Unlike the photo path there is no confirm step - the typed line is already
    structured - so the bill is created directly, enters the reminder cadence
    like any bill, and is sent to the customer if a phone number is on file.
    """
    from datetime import timedelta
    import uuid

    parsed = _parse_text_bill(rest)
    if not parsed:
        return (
            "To add a bill, type it like this:\n\n"
            "BILL Ramesh Traders 12500\n"
            "BILL Ramesh Traders 12500 45 (45 days credit)\n"
            "BILL Ramesh Traders 12500 9876543210 (with phone)\n\n"
            "First the party name, then the amount."
        )
    party_name, amount, phone, days = parsed
    business_id = business["id"]
    db = require_db()

    # Find or create the client (same fuzzy match as the photo path)
    client_resp = (
        db.table("clients").select("id, name, whatsapp_number, credit_days")
        .eq("business_id", business_id)
        .ilike("name", f"%{party_name}%")
        .execute()
    )
    if client_resp.data:
        client = client_resp.data[0]
        if phone and not client.get("whatsapp_number"):
            db.table("clients").update({"whatsapp_number": phone}).eq("id", client["id"]).execute()
            client["whatsapp_number"] = phone
    else:
        client = db.table("clients").insert({
            "business_id": business_id,
            "name": party_name,
            "whatsapp_number": phone,
            "credit_days": DEFAULT_CREDIT_DAYS,   # NOT NULL column - never omit
        }).execute().data[0]

    invoice_date = date.today()
    # Priority: days typed in THIS command > the party's saved credit_days > 30.
    credit_days = days or client.get("credit_days") or 30
    due_date = invoice_date + timedelta(days=credit_days)
    invoice_number = f"TX-{uuid.uuid4().hex[:6].upper()}"
    bill = db.table("bills").insert({
        "business_id": business_id,
        "client_id": client["id"],
        "invoice_number": invoice_number,
        "tally_voucher_number": f"TEXT-{uuid.uuid4().hex[:12]}",
        "amount": float(amount),
        "paid_amount": 0.0,
        "invoice_date": invoice_date.isoformat(),
        "due_date": due_date.isoformat(),
        "status": "pending",
        # 'manual' = typed by the owner (bills_source_check allows only
        # tally/photo/manual - 'text' violates the constraint).
        "source": "manual",
    }).execute()

    # Send the bill to the customer if we have a number
    amount_fmt = inr(amount)
    phone = client.get("whatsapp_number")
    if phone:
        vpa = business.get("upi_vpa")
        pay_link = upi.pay_page_url(business["id"], amount, invoice_number) if vpa else ""
        english = str(business.get("msg_language") or "").lower() != "hinglish"
        body = _manual_bill_body(client["name"], business.get("business_name", ""),
                                 invoice_number, amount_fmt, pay_link, english, photo=False)
        result = await whatsapp.send_message(
            business_id=business_id,
            to_number=phone,
            message_text=body,
            plan=Plan(business["plan"]),
            message_type=MessageType.invoice,
            client_id=client["id"],
            bill_id=bill.data[0]["id"],
        )
        if result.get("queued"):
            sent_note = "Bill is in the queue. It will reach the customer from your shop number."
        elif result.get("sent"):
            sent_note = "Bill sent to the customer."
        else:
            sent_note = _send_fail_note(result)
    else:
        sent_note = "No phone number, so the customer did NOT get the bill."

    return (
        f"Bill created.\n\n"
        f"{client['name']}: {amount_fmt} ({invoice_number})\n"
        f"Due: {due_date.strftime('%d-%m-%Y')} ({credit_days} days credit)\n"
        f"{sent_note}\n\n"
        f"Reminders will run automatically."
    )


async def _handle_list(business_id: str, business_name: str) -> str:
    """Return a summary of outstanding bills grouped by client."""
    db = require_db()
    bills_resp = (
        db.table("bills")
        .select("client_id, outstanding, clients(name)")
        .eq("business_id", business_id)
        .in_("status", ["pending", "partial", "overdue"])
        .order("outstanding", desc=True)
        .execute()
    )

    if not bills_resp.data:
        return f"{business_name}: nothing pending. All clear!"

    # Group by client (key on the raw name so distinct parties stay separate;
    # the clean display name is used only when showing the line).
    client_totals: dict[str, dict] = {}
    for row in bills_resp.data:
        client_name = (row.get("clients") or {}).get("name") or "Unknown"
        outstanding = Decimal(str(row["outstanding"]))
        if client_name in client_totals:
            client_totals[client_name]["total"] += outstanding
            client_totals[client_name]["count"] += 1
        else:
            client_totals[client_name] = {"total": outstanding, "count": 1}

    # Sort by total outstanding descending
    sorted_clients = sorted(
        client_totals.items(), key=lambda x: x[1]["total"], reverse=True
    )

    grand_total = sum(c["total"] for c in client_totals.values())
    lines = [f"*{business_name}* - who owes you:", ""]
    for i, (name, data) in enumerate(sorted_clients[:20], 1):
        disp = names.clean_display(name) or name
        lines.append(f"{i}. {disp}: {inr(data['total'])} ({data['count']} bills)")

    if len(sorted_clients) > 20:
        lines.append(f"\n...and {len(sorted_clients) - 20} more")

    lines.append(f"\n*Total: {inr(grand_total)}*")
    return "\n".join(lines)


# ── Shared party resolver (forgiving, area-aware, bilingual) ─────────────────
# Every owner command that names a party goes through this instead of a raw
# `ilike %query%`. It fetches the business's parties and lets names.resolve do
# the forgiving match (case/typo/prefix tolerant, same-name families kept
# distinct, asks when unsure). One place = one behaviour across all commands.
def _resolve_party(db, business_id: str, query: str, select: str = "id, name"):
    """Return (status, rows): ("one", [row]) | ("many", rows) | ("none", []).

    A query of the form ``#<client_id>`` resolves that exact party directly (used
    when the owner picks a number from a which-one prompt) - unambiguous even for
    two parties with identical names."""
    q = (query or "").strip()
    try:
        if q.startswith("#") and len(q) > 1:
            # Command routing upper-cases the text, so lower-case the id back
            # (client ids are lower-case uuids) before the exact-id lookup.
            cid = q[1:].strip().lower()
            r = (db.table("clients").select(select)
                 .eq("business_id", business_id).eq("id", cid).limit(1).execute()).data
            return ("one", [r[0]]) if r else ("none", [])
        rows = (db.table("clients").select(select)
                .eq("business_id", business_id).execute()).data or []
    except Exception:
        return "none", []
    if not rows:
        return "none", []
    res = names.resolve(q, [r.get("name") or "" for r in rows])
    if res["status"] == "one":
        return "one", [rows[res["index"]]]
    if res["status"] == "many":
        return "many", [rows[i] for i in res["indices"]]
    return "none", []


# ── Which-one selection: remember the shortlist so the owner can reply a NUMBER ─
# In-memory (single web worker), short-lived. The owner sees a numbered list and
# replies "2"; we re-run the SAME command on candidate #2 by its id. Lost on a
# restart -> the owner just re-types the name. Keyed by the owner's number.
_PENDING_PICK: dict[str, dict] = {}
_PICK_TTL_S = 600


def _set_pick(key: str, verb: str, suffix: str, rows: list) -> None:
    _PENDING_PICK[key] = {
        "verb": verb, "suffix": suffix or "",
        "cands": [{"id": r.get("id"), "name": r.get("name") or ""} for r in rows[:9]],
        "ts": time.time(),
    }


def _get_pick(key: str) -> dict | None:
    p = _PENDING_PICK.get(key)
    if not p:
        return None
    if time.time() - p["ts"] > _PICK_TTL_S:
        _PENDING_PICK.pop(key, None)
        return None
    return p


def _clear_pick(key: str) -> None:
    _PENDING_PICK.pop(key, None)


def _parse_selection(text: str, n: int):
    """Read a reply to a which-one prompt: a bare number 1..n -> its 0-based index;
    'cancel'/'0'/'no' -> 'cancel'; anything else -> None (not a selection)."""
    t = (text or "").strip().lower()
    if t in ("cancel", "0", "no", "nahi", "rehne do", "chhodo", "chhod do"):
        return "cancel"
    m = re.fullmatch(r"#?\s*(\d{1,2})", t)
    if m:
        i = int(m.group(1))
        if 1 <= i <= n:
            return i - 1
    return None


def _numbered_pick(query: str, rows: list, lang: str) -> str:
    """A clean, tap-friendly which-one prompt: one party per line, numbered, with
    the distinguishing area/branch highlighted so identical stems are told apart."""
    disp = [names.clean_display(r.get("name") or "") for r in rows[:9]]
    tails = names.distinguisher([r.get("name") or "" for r in rows[:9]])
    lines = []
    for i, (full, tail) in enumerate(zip(disp, tails), 1):
        # Show the full name; if a short distinguisher exists and differs, hint it.
        extra = f"  ({tail})" if tail and tail.lower() not in full.lower() else ""
        lines.append(f"{i}. {full}{extra}")
    body = "\n".join(lines)
    if lang == "hinglish":
        return (f"'{query}' se milte-julte {len(disp)} parties hain. "
                f"Number reply karein (jaise 1):\n\n{body}\n\n"
                f"Ya poora naam likhein. Cancel ke liye 0 bhejein.")
    return (f"'{query}' matches {len(disp)} parties. Reply with the number (e.g. 1):\n\n"
            f"{body}\n\nOr type the fuller name. Send 0 to cancel.")


def _party_pick_msg(status: str, query: str, rows: list, lang: str,
                    *, pick_key: str | None = None, verb: str | None = None,
                    suffix: str = "") -> str:
    """The bilingual which-one / no-match reply. On 'many', when a pick_key + verb
    are given, it REMEMBERS the shortlist so the owner can reply with a number and
    we re-run `verb` on the chosen party."""
    if status == "many":
        if pick_key and verb:
            _set_pick(pick_key, verb, suffix, rows)
            return _numbered_pick(query, rows, lang)
        listing = ", ".join(names.clean_display(r.get("name") or "") for r in rows[:6])
        return i18n.t(lang, "which_one", q=query, list=listing)
    if pick_key:
        _clear_pick(pick_key)
    return i18n.t(lang, "no_match", q=query)


async def _handle_stop(business_id: str, client_name: str, *, lang: str = "english") -> str:
    """Pause reminders for a client (forgiving name match, owner's language)."""
    db = require_db()
    status, rows = _resolve_party(db, business_id, client_name, "id, name, reminders_enabled")
    if status != "one":
        return _party_pick_msg(status, client_name, rows, lang,
                               pick_key=business_id, verb="STOP")
    client = rows[0]
    disp = names.clean_display(client["name"])
    if not client["reminders_enabled"]:
        return i18n.t(lang, "already_off", name=disp)
    db.table("clients").update({"reminders_enabled": False}).eq("id", client["id"]).execute()
    return i18n.t(lang, "stopped", name=disp)


async def _handle_start(business_id: str, client_name: str, *, lang: str = "english") -> str:
    """Resume reminders for a client (forgiving name match, owner's language)."""
    db = require_db()
    status, rows = _resolve_party(db, business_id, client_name, "id, name, reminders_enabled")
    if status != "one":
        return _party_pick_msg(status, client_name, rows, lang,
                               pick_key=business_id, verb="START")
    client = rows[0]
    disp = names.clean_display(client["name"])
    if client["reminders_enabled"]:
        return i18n.t(lang, "already_on", name=disp)
    # Selection day = today: the overdue track restarts from the day the owner
    # switches a party ON (see reminder_anchor in the sweep).
    db.table("clients").update(
        {"reminders_enabled": True, "reminder_anchor": date.today().isoformat()}
    ).eq("id", client["id"]).execute()
    return i18n.t(lang, "started", name=disp)


async def _handle_recovered(business_id: str, *, lang: str = "english") -> str:
    """The proof-of-value reply: what ASVA recovered this month + what is still
    out. This is the number that renews subscriptions and fuels referrals."""
    db = require_db()
    p = proof.build_proof(db, business_id)
    out = inr(p["outstanding"])
    if p["recovered_this_month"] <= 0:
        return i18n.t(lang, "recovered_zero", out=out)
    delta = ""
    if p["recovered_last_month"] > 0:
        delta = i18n.t(lang, "recovered_delta", last=inr(p["recovered_last_month"]))
    return i18n.t(lang, "recovered", this=inr(p["recovered_this_month"]),
                  out=out, month=p["month"], delta=delta)


async def _handle_score(business_id: str, client_name: str, *, lang: str = "english") -> str:
    """SCORE <name> - the party's intra-shop reliability scorecard, on WhatsApp.
    Uses the same forgiving name resolver as every other party command."""
    from app.services import scorecard
    db = require_db()
    status, rows = _resolve_party(db, business_id, client_name, "id, name, tally_ledger_name")
    if status != "one":
        return _party_pick_msg(status, client_name, rows, lang,
                               pick_key=business_id, verb="SCORE")
    sc = scorecard.build_scorecard(db, business_id, rows[0])
    return scorecard.scorecard_text(sc, rows[0].get("name") or "", en=(lang == "english"))


async def _handle_forecast(business_id: str, *, lang: str = "english") -> str:
    """CASH / FORECAST - money likely to arrive in the next 7 days. Turns ASVA
    into a cash-flow view: promised (customer said paid / gave a date) + bills
    coming due this week, with nothing double-counted."""
    from app.services import forecast
    db = require_db()
    en = lang == "english"
    f = forecast.cash_in_forecast(db, business_id)
    if (f.get("total") or 0) <= 0:
        return ("Nothing is expected in the next 7 days yet.\n"
                "As customers promise a date or bills come due, it will show here.\n\n"
                "Send LIST to see who owes you." if en else
                "Agle 7 din mein abhi kuch expected nahi.\n"
                "Jaise customer date dega ya bill due hoga, yahan dikhega.\n\n"
                "LIST bhejein - kaun kitna baaki hai dekhne ke liye.")
    head = forecast.forecast_line(f, en=en)
    counts = []
    if f.get("promised_count"):
        counts.append((f"{f['promised_count']} promised" if en
                       else f"{f['promised_count']} ne promise kiya"))
    if f.get("due_count"):
        counts.append((f"{f['due_count']} due this week" if en
                       else f"{f['due_count']} is hafte due"))
    detail = ("\n" + ", ".join(counts)) if counts else ""
    tail = ("\n\nSend PROMISES to see who promised, or LIST for everyone." if en
            else "\n\nPROMISES bhejein - kisne promise kiya; ya LIST sabke liye.")
    return head + detail + tail


async def _handle_report_card(business: dict, *, lang: str = "english") -> str:
    """CARD / REPORTCARD - the monthly recovery report card on demand (same one
    that auto-sends on the last day of the month)."""
    from app.services import report_card
    db = require_db()
    return report_card.build_card(
        db, business["id"], business.get("business_name") or "", en=(lang == "english"))


async def _handle_check(business_id: str, client_name: str, *, lang: str = "english") -> str:
    """Instant per-party statement - the anti-'sync is broken' command.

    Answers with open bills + total + last sync time so the owner can
    verify against Tally to the rupee, any time, in 5 seconds.
    """
    db = require_db()
    status, rows = _resolve_party(
        db, business_id, client_name, "id, name, whatsapp_number, reminders_enabled")
    if status != "one":
        return _party_pick_msg(status, client_name, rows, lang,
                               pick_key=business_id, verb="CHECK")
    client = rows[0]
    bills_resp = (
        db.table("bills")
        .select("invoice_number, outstanding, due_date, status")
        .eq("business_id", business_id)
        .eq("client_id", client["id"])
        .in_("status", ["pending", "partial", "overdue"])
        .order("due_date")
        .execute()
    )
    open_bills = bills_resp.data or []

    from datetime import date as _date
    lines = [names.clean_display(client["name"])]
    if not open_bills:
        lines.append("Nothing pending. All clear.")
    else:
        total = Decimal(0)
        for b in open_bills[:8]:
            amt = Decimal(str(b["outstanding"]))
            total += amt
            overdue = ""
            if b.get("due_date"):
                days = (_date.today() - _date.fromisoformat(str(b["due_date"]))).days
                if days > 0:
                    overdue = f" ({days} days late)"
            lines.append(f"• {b.get('invoice_number') or '-'}: {inr(amt)}{overdue}")
        if len(open_bills) > 8:
            rest = sum(Decimal(str(b["outstanding"])) for b in open_bills[8:])
            total += rest
            lines.append(f"• ...and {len(open_bills) - 8} more bills: {inr(rest)}")
        lines.append(f"Total due: {inr(total)}")

    phone = client.get("whatsapp_number")
    lines.append(f"WhatsApp: {phone if phone else 'number missing'}")
    lines.append(f"Reminders: {'ON' if client.get('reminders_enabled', True) else 'OFF'}")

    # Last sync time - proof of freshness
    sync_resp = (
        db.table("tally_syncs")
        .select("synced_at")
        .eq("business_id", business_id)
        .order("synced_at", desc=True)
        .limit(1)
        .execute()
    )
    if sync_resp.data:
        lines.append(f"Last Tally sync: {str(sync_resp.data[0]['synced_at'])[:16]}")
    return "\n".join(lines)


async def _open_bills_by_client(business_id: str) -> dict[str, dict]:
    """Aggregate open bills per client: {client_id: {client, bills, total, oldest_days}}."""
    db = require_db()
    resp = (
        db.table("bills")
        .select("id, invoice_number, outstanding, invoice_date, due_date, "
                "client_id, clients(id, name, whatsapp_number, reminders_enabled, language, reminder_batch)")
        .eq("business_id", business_id)
        .in_("status", ["pending", "partial", "overdue"])
        .order("invoice_date")
        .execute()
    )
    agg: dict[str, dict] = {}
    today = date.today()
    for b in resp.data or []:
        cid = b["client_id"]
        entry = agg.setdefault(cid, {
            "client": b.get("clients") or {},
            "bills": [],
            "total": Decimal(0),
            "oldest_days": 0,
        })
        entry["bills"].append(b)
        entry["total"] += Decimal(str(b["outstanding"]))
        inv_date = date.fromisoformat(str(b["invoice_date"]))
        entry["oldest_days"] = max(entry["oldest_days"], (today - inv_date).days)
    return agg


async def _send_consolidated_reminder(business: dict, entry: dict, *, priority: bool = False,
                                      dry_run: bool = False):
    """One reminder covering ALL of a party's open bills (single bill →
    bill number shown; multiple → itemised up to 4 + total). Returns
    (sent, summary-line-for-owner).

    dry_run returns the composed text instead of sending it, so the owner's
    Preview can show THIS message rather than a copy of it that drifts. The
    composing above the send is untouched by the flag, which is the point:
    a preview that is built differently from the send is how the preview ends
    up showing a message the shop has not sent in months.
    """
    client = entry["client"]
    name = client.get("name", "Customer")
    phone = client.get("whatsapp_number")
    if not phone:
        return False, f"{name}: no phone number"

    total = entry["total"]
    bills = entry["bills"]
    today = date.today()
    # Customer-facing: strip any Tally FY/date suffix so the message reads
    # "from ACME TRADERS", never "from ACME TRADERS - (from 1-Apr-2019)".
    biz_name = names.clean_business(business.get("business_name", ""))
    # Professional copy in the party's reminder-batch language (English unless Hinglish was chosen).
    from app.services.batches import resolve_batch
    batch = resolve_batch(business, client.get("reminder_batch"))
    en = batch["lang"] == "english"

    # Each bill is described against its DUE date ("due 20 Nov", "due today",
    # "12 days overdue"). It used to be its age since the invoice - "Rs 18,400
    # outstanding (3 days)" - which reads as late to a buyer still inside the
    # credit period the shop gave them.
    def _st(b) -> str:
        return due_status(b, today, en)

    def _amount_line(no, amount_text, b) -> str:
        if days_late(b, today) > 0:
            return (f"Invoice {no}: {amount_text} outstanding ({_st(b)})." if en
                    else f"Bill {no} ka {amount_text} baaki hai ({_st(b)}).")
        return (f"Invoice {no}: {amount_text}, {_st(b)}." if en
                else f"Bill {no} ka {amount_text} {_st(b)} hai.")

    # Tone is DELIBERATELY constant and polite on every cadence send. ASVA never
    # escalates the tone on its own - a firmer, formal message goes out ONLY when
    # the owner explicitly triggers it (LETTER <name>). The cadence itself (e.g. a
    # reminder every 7 days while overdue) is what repeats; the wording does not
    # get harsher automatically.
    if en:
        lines = [f"Dear {name},", f"A payment reminder from {biz_name}.", ""]
        if len(bills) == 1:
            b = bills[0]
            lines.append(_amount_line(b.get('invoice_number') or '-', inr(total), b))
        else:
            lines.append(f"You have {len(bills)} pending invoices:")
            for b in bills[:4]:
                lines.append(f"- {b.get('invoice_number') or '-'}: {inr(Decimal(str(b['outstanding'])))} ({_st(b)})")
            if len(bills) > 4:
                lines.append(f"- and {len(bills) - 4} more")
            lines.append(f"Total outstanding: {inr(total)}")
    else:
        lines = [f"Namaste {name} ji,", f"{biz_name} ki taraf se payment ka vinamra reminder.", ""]
        if len(bills) == 1:
            b = bills[0]
            lines.append(_amount_line(b.get('invoice_number') or '-', inr(total), b))
        else:
            lines.append(f"Aapke {len(bills)} bills baaki hain:")
            for b in bills[:4]:
                lines.append(f"- {b.get('invoice_number') or '-'}: {inr(Decimal(str(b['outstanding'])))} ({_st(b)})")
            if len(bills) > 4:
                lines.append(f"- aur {len(bills) - 4} bills")
            lines.append(f"Kul baaki: {inr(total)}")
    # What they did after the last reminder: a part payment is thanked, a missed date is asked for again.
    from app.services import followup
    said = followup.opening(require_db(), business["id"], client.get("id"), today, en)
    if said:
        lines.insert(2, said)

    # Early-payment discount from the batch: QR + line reflect the discount
    # (line appears only when the batch actually sets one).
    pay_amount, discount_line = apply_discount(total, batch["disc"], batch["lang"])
    from app.services.batches import batch_payment
    pay = batch_payment(business, batch)
    vpa, bank = pay["vpa"], pay["bank"]
    qr_b64 = pay_link = None

    def _upi_lines() -> list[str]:
        """Payment heading + a TAPPABLE link (+ a QR line when one attaches).

        The message used to carry the raw "upi://pay?..." deep link. WhatsApp
        does not linkify custom schemes, so customers saw dead grey text and
        told shop owners "the link does not work". We send an https link to the
        pay page instead; it holds the real UPI button, the QR and the bank
        details. The QR still rides along for anyone who prefers to scan.
        """
        nonlocal qr_b64, pay_link
        # The reference is what the shop sees on its bank statement, so make it
        # the invoice number when there is exactly one bill.
        ref = (str(bills[0].get("invoice_number") or "").strip()
               if len(bills) == 1 else f"{len(bills)} bills")
        qr_b64 = upi.qr_png_base64(upi.upi_link(vpa, biz_name, pay_amount, ref))
        link = pay_link = upi.pay_page_url(business["id"], pay_amount, ref,
                                           client_id=client.get("id"))
        out = [("Pay online (UPI, GPay, PhonePe or bank transfer):"
                if en else "Online payment (UPI, GPay, PhonePe ya bank transfer):"), link]
        if qr_b64:
            out.append("Or scan the QR below with any UPI app."
                       if en else "Ya neeche ka QR kisi bhi UPI app se scan karein.")
        return out

    # Payment instructions, by the batch's collection method. One clean block with
    # single-blank spacing; the QR image rides along only when UPI is offered.
    if pay["primary"] == "cash":
        # Cash batch: NO UPI link, NO QR, NO bank details - a cash customer gets no
        # digital trail. Just how to hand over the cash (shared line, see batches).
        from app.services.batches import cash_line as _cash_line
        lines += ["", _cash_line(en)]
    elif pay["primary"] == "bank":
        # Bank batch: lead with bank/NEFT/RTGS + cheque, then still offer UPI.
        if bank:
            block = ["", ("Pay by bank transfer (NEFT / RTGS / IMPS):"
                          if en else "Bank transfer (NEFT / RTGS / IMPS) se payment:")]
            if bank["name"]:
                block.append((f"Name: {bank['name']}" if en else f"Naam: {bank['name']}"))
            block.append(f"A/c: {bank['no']}")
            if bank["ifsc"]:
                block.append(f"IFSC: {bank['ifsc']}")
            if bank["bank"]:
                block.append(f"Bank: {bank['bank']}")
            block.append((f"Cheque: in favour of {biz_name}"
                          if en else f"Cheque: {biz_name} ke naam"))
            lines += block
        # A bank-transfer batch is self-sufficient: the account number and IFSC
        # ARE the instruction, and the payer starts the NEFT/RTGS/IMPS from
        # their own bank app. No link and no UPI QR here - a UPI QR on a bank
        # message just invites the wrong rail. Owners who want the one-tap UPI
        # option put those parties in a UPI batch.
    else:  # upi
        if vpa:
            lines += [""] + _upi_lines()

    if discount_line:
        lines += ["", discount_line]
    # The batch's own line if it has one, else the shop's saved closing line.
    # The second half was being dropped: Settings stores reminder_custom_line
    # and shows it back, but nothing put it in the message.
    closing = (batch.get("line") or business.get("reminder_custom_line") or "").strip()
    if closing:
        lines += ["", closing]
    lines += ["", ("Once paid, kindly reply PAID. Thank you."
                   if en else "Payment ho jaye to PAID reply karein. Dhanyavaad.")]

    if dry_run:
        return "\n".join(lines)
    result = await whatsapp.send_template(
        business_id=business["id"],
        to_number=phone,
        campaign_name="manual_remind_hi",
        template_params=[name, biz_name, inr(total)],
        business_name=biz_name,
        plan=Plan(business["plan"]),
        message_type=MessageType.reminder,
        client_id=client.get("id"),
        bill_id=bills[0]["id"],
        language=Lang(client.get("language") or "hi"),
        message_text="\n".join(lines),
        image_base64=qr_b64,
        image_filename="payment_qr.png",
        priority=priority,   # owner pressed Send Now / typed REMIND -> deliver now
        # Cloud API shops: the utility template. No discount or closing line -
        # either would make Meta bill it as marketing.
        cloud_template=(cloud_api.REMINDER, cloud_api.reminder_params(
            name, biz_name, inr(total), bills, cloud_api.pay_line(pay, pay_link), today)),
    )
    # The sweep links its cadence markers to the real message (markers.settle).
    entry["db_id"] = result.get("db_id")
    entry["queued"] = bool(result.get("queued"))
    if result.get("queued"):
        return True, f"{name}: {inr(total)} ({len(bills)} bills) - in queue, goes from your shop number"
    if result.get("sent"):
        return True, f"{name}: {inr(total)} ({len(bills)} bills) - sent"
    return False, f"{name}: {_send_fail_note(result)}"


async def _bulk_remind(business: dict, entries: list[dict], n: int, header: str) -> str:
    """Send up to n consolidated reminders with human-like pacing between
    sends (bursts are the main WhatsApp ban trigger). Shared by REMIND
    TOP/OLDEST/BATCH. Reports every party's outcome, including failures."""
    results = []
    sent_count = 0
    for entry in entries:
        if sent_count >= n:
            break
        if not entry["client"].get("reminders_enabled", True):
            continue
        if not entry["client"].get("whatsapp_number"):
            continue
        # Only pause between actual sends, not before the first.
        if sent_count > 0:
            await asyncio.sleep(random.uniform(settings.send_gap_min_s, settings.send_gap_max_s))
        ok, line = await _send_consolidated_reminder(business, entry, priority=True)
        results.append(line)
        if ok:
            sent_count += 1
    if not results:
        return "No one to remind. Parties need a WhatsApp number and reminders ON."
    return header + "\n" + "\n".join(results)


def _batch_label(i: int, b: dict) -> str:
    lang = "English" if b["lang"] == "english" else "Hindi"
    return f"{i + 1}. {b['name']} ({lang}, {b['hour']:02d}:00)"


async def _handle_remind(business: dict, arg: str) -> str:
    """REMIND <naam> | REMIND TOP [n] | REMIND OLDEST [n] | REMIND BATCH 1[,2]
    - the owner chooses exactly who gets nudged and in which order."""
    from app.services.batches import get_batches

    business_id = business["id"]
    agg = await _open_bills_by_client(business_id)
    if not agg:
        return "No pending bills. All clear!"

    # ── REMIND BATCH 1  /  REMIND BATCH 1,2 ──────────────────────────
    bmatch = re.match(r"BATCH(?:ES)?\s*([\d,\s]+)$", arg)
    if bmatch:
        batches = get_batches(business)
        try:
            want = sorted({int(x) for x in re.split(r"[\s,]+", bmatch.group(1).strip()) if x})
        except ValueError:
            want = []
        if not want or any(i < 1 or i > len(batches) for i in want):
            listing = "\n".join(_batch_label(i, b) for i, b in enumerate(batches))
            return ("That batch number is not right. Type it like:\n"
                    "REMIND BATCH 1 or REMIND BATCH 1,2\n\nYour batches:\n" + listing)
        idxs = {i - 1 for i in want}
        entries = [e for e in agg.values()
                   if int(e["client"].get("reminder_batch") or 0) in idxs]
        if not entries:
            return ("Batch " + ",".join(map(str, want)) +
                    " has no pending parties.")
        entries.sort(key=lambda e: e["total"], reverse=True)
        cap = settings.daily_reminder_cap
        header = "Batch " + ",".join(map(str, want)) + (
            f" - reminders to {len(entries)} parties:" if len(entries) <= cap
            else f" - {len(entries)} parties, first {cap} today:")
        return await _bulk_remind(business, entries, min(len(entries), cap), header)

    # ── REMIND TOP [n] / REMIND OLDEST [n] ───────────────────────────
    bulk = re.match(r"(TOP|OLDEST|OLD)\s*(\d+)?$", arg)
    if bulk:
        n = min(int(bulk.group(2) or 5), 20)
        entries = list(agg.values())
        if bulk.group(1) == "TOP":
            entries.sort(key=lambda e: e["total"], reverse=True)  # biggest first
            header = f"Reminders to your top {n} dues:"
        else:
            entries.sort(key=lambda e: e["oldest_days"], reverse=True)  # oldest first
            header = f"Reminders to the {n} oldest dues:"
        return await _bulk_remind(business, entries, n, header)

    # Single party by name
    matches = [e for e in agg.values() if arg.lower() in (e["client"].get("name") or "").lower()]
    if not matches:
        return f"No pending bills for '{arg}'. Try: CHECK {arg}"
    if len(matches) > 1:
        names = ", ".join(e["client"].get("name", "?") for e in matches[:5])
        return f"'{arg}' matches more than one party: {names}. Type the full name."
    ok, line = await _send_consolidated_reminder(business, matches[0], priority=True)
    return ("Reminder sent:\n" if ok else "") + line


async def _handle_letter(business: dict, arg: str, *, lang: str = "english") -> str:
    """LETTER <name>: owner-approved FORMAL reminder letter to one party (the top
    rung of the escalation ladder). The owner explicitly triggers it, so it is
    never an automated legal threat - just a firm, businesslike letter."""
    from app.services import escalation
    from datetime import date as _date
    business_id = business["id"]
    agg = await _open_bills_by_client(business_id)
    if not agg:
        return "No pending bills. All clear!"
    matches = [e for e in agg.values() if arg.lower() in (e["client"].get("name") or "").lower()]
    if not matches:
        return f"No pending bills for '{arg}'. Try: CHECK {arg}"
    if len(matches) > 1:
        names = ", ".join(e["client"].get("name", "?") for e in matches[:5])
        return f"'{arg}' matches more than one party: {names}. Type the full name."
    entry = matches[0]
    client = entry["client"]
    phone = client.get("whatsapp_number")
    if not phone:
        return f"{client.get('name','This party')} has no WhatsApp number saved."
    today = _date.today()
    def _od(b) -> int:
        dd = b.get("due_date")
        try:
            return (today - _date.fromisoformat(str(dd)[:10])).days if dd else int(entry.get("oldest_days") or 0)
        except (TypeError, ValueError):
            return int(entry.get("oldest_days") or 0)
    max_od = max((_od(b) for b in entry["bills"]), default=int(entry.get("oldest_days") or 0))
    en = _biz_is_en(business_id)
    shop = names.clean_business(business.get("business_name", ""))
    letter = escalation.formal_letter_text(
        shop, client.get("name", "Customer"), inr(entry["total"]), max_od, en=en)
    result = await whatsapp.send_template(
        business_id=business_id, to_number=phone, campaign_name="manual_remind_hi",
        template_params=[client.get("name", ""), shop, inr(entry["total"])],
        business_name=shop, plan=Plan(business["plan"]),
        message_type=MessageType.reminder, client_id=client.get("id"),
        bill_id=entry["bills"][0]["id"], language=Lang(client.get("language") or "hi"),
        message_text=letter, priority=True)
    who = client.get("name", "the party")
    if result.get("queued"):
        return f"Formal letter to {who} is queued, it will go from your shop number shortly."
    if result.get("sent"):
        return f"Formal letter sent to {who}."
    return f"Could not send the letter to {who}: {_send_fail_note(result)}"


async def letter_for_client(business: dict, client_id: str, *, send: bool) -> dict:
    """Build (send=False) or send (send=True) the owner-approved FORMAL reminder
    for ONE party, identified by client_id (the desktop Escalate button uses this,
    so there is never the name ambiguity the LETTER command can hit).

    send=False returns a preview the owner reads and decides on; send=True actually
    delivers it. Escalation is ALWAYS owner-initiated here - ASVA never sends this
    on its own and never escalates the tone by itself. Mirrors _handle_letter."""
    from app.services import escalation
    from datetime import date as _date
    business_id = business["id"]
    agg = await _open_bills_by_client(business_id)
    entry = agg.get(client_id)
    if not entry:
        return {"ok": False, "detail": "No pending bills for this party. Nothing to escalate."}
    client = entry["client"]
    today = _date.today()

    def _od(b) -> int:
        dd = b.get("due_date")
        try:
            return (today - _date.fromisoformat(str(dd)[:10])).days if dd else int(entry.get("oldest_days") or 0)
        except (TypeError, ValueError):
            return int(entry.get("oldest_days") or 0)

    max_od = max((_od(b) for b in entry["bills"]), default=int(entry.get("oldest_days") or 0))
    en = _biz_is_en(business_id)
    shop = names.clean_business(business.get("business_name", ""))
    amount = inr(entry["total"])
    name = client.get("name", "Customer")
    tier = escalation.tier_for(max_od)
    letter = escalation.formal_letter_text(shop, name, amount, max_od, en=en)
    phone = client.get("whatsapp_number")

    if not send:
        return {"ok": True, "name": name, "amount": amount, "days_overdue": max_od,
                "tier": tier, "text": letter, "has_number": bool(phone)}

    if not phone:
        return {"ok": False,
                "detail": f"{name} has no WhatsApp number saved. Add a number first."}
    result = await whatsapp.send_template(
        business_id=business_id, to_number=phone, campaign_name="manual_remind_hi",
        template_params=[name, shop, amount],
        business_name=shop, plan=Plan(business["plan"]),
        message_type=MessageType.reminder, client_id=client.get("id"),
        bill_id=entry["bills"][0]["id"], language=Lang(client.get("language") or "hi"),
        message_text=letter, priority=True)
    if result.get("queued"):
        return {"ok": True, "queued": True,
                "detail": f"Formal reminder to {name} is queued, it will go from your shop number shortly."}
    if result.get("sent"):
        return {"ok": True, "sent": True, "detail": f"Formal reminder sent to {name}."}
    return {"ok": False, "detail": f"Could not send to {name}: {_send_fail_note(result)}"}


def _fmt_hour12(h: int) -> str:
    """23 -> '11 PM', 9 -> '9 AM', 0 -> '12 AM'."""
    ampm = "AM" if h < 12 else "PM"
    h12 = h % 12 or 12
    return f"{h12} {ampm}"


async def _set_digest_time(business_id: str, hour: int, ampm: str | None) -> str:
    """DIGEST 9PM - the owner sets their daily summary time from WhatsApp."""
    if ampm == "PM" and hour < 12:
        hour += 12
    elif ampm == "AM" and hour == 12:
        hour = 0
    if not 0 <= hour <= 23:
        return ("That time did not work.\n\n"
                "Type it like this: DIGEST 9PM")
    require_db().table("businesses").update(
        {"digest_hour": hour}).eq("id", business_id).execute()
    return (f"Done.\n\n"
            f"Your daily summary will now come at {_fmt_hour12(hour)} every day.")


async def _handle_digest(business_id: str) -> str:
    """DIGEST - today's summary on demand (same numbers as the nightly one).
    Comes back as the bot's reply, so it works even if outbound sends are
    down."""
    from app.jobs import eod_digest
    try:
        p = await eod_digest.preview(business_id)
    except Exception:
        log.exception("On-demand digest failed for %s", business_id)
        return "Could not build the summary. Please send DIGEST again in a minute."
    if not p.get("would_send"):
        return "Today's summary: no new bills and no payments. All quiet."
    return p.get("rendered_message") or "The summary came back empty. Please try again in a minute."


def _day_start_utc_iso() -> str:
    """Start of TODAY in the business timezone, as a UTC ISO string. messages
    stores created_at in UTC, so we compute the local midnight then convert -
    otherwise 'today' would drift by the UTC offset (5.5h for IST)."""
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo
    local = datetime.now(ZoneInfo(settings.timezone))
    midnight = local.replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight.astimezone(timezone.utc).isoformat()


def sent_today(db, business_id: str) -> tuple[dict[str, int], int, int]:
    """({party name: reminders sent today}, queued, failed). Shared by the SENT
    command and the phone's Today tab, so both name the same parties."""
    rows = (
        db.table("messages")
        .select("client_id, delivery_status, template_name, clients(name)")
        .eq("business_id", business_id)
        .eq("type", MessageType.reminder.value)
        .gte("created_at", _day_start_utc_iso())
        .execute()
    ).data or []

    delivered: dict[str, int] = {}
    queued = 0
    failed = 0
    for r in rows:
        if r.get("template_name") == "cadence_marker":
            continue                       # bookkeeping row, not a message

        name = (r.get("clients") or {}).get("name") or "Unknown"
        status = r.get("delivery_status")
        if status in ("sent", "delivered"):
            delivered[name] = delivered.get(name, 0) + 1
        elif status == "queued":
            queued += 1
        elif status in ("failed", "limit_reached", "suspended"):
            failed += 1
    return delivered, queued, failed


async def _handle_sent_today(business_id: str) -> str:
    """SENT - the parties ASVA reminded today, BY NAME. The digest gives only a
    count; owners asked to see exactly who was chased, so they can eyeball the
    list and catch a wrong send before a customer complains."""
    delivered, queued, failed = sent_today(require_db(), business_id)
    if not delivered:
        if queued:
            return (f"No reminders have gone out yet today.\n"
                    f"{queued} are in the queue and will send from your shop number.")
        return "No reminders have gone out today yet."

    total = sum(delivered.values())
    lines = [f"Reminders sent today ({total}):", ""]
    for i, (name, n) in enumerate(sorted(delivered.items()), 1):
        if i > 30:
            lines.append(f"...and {len(delivered) - 30} more parties")
            break
        lines.append(f"{i}. {name}" + (f" (x{n})" if n > 1 else ""))
    tail = []
    if queued:
        tail.append(f"{queued} more waiting to send")
    if failed:
        tail.append(f"{failed} could not be sent")
    if tail:
        lines.append("\n" + ", ".join(tail) + ".")
    return "\n".join(lines)


async def _handle_owner_msg(business: dict, rest: str) -> str:
    """MSG <party>: <text> - owner sends a free-form WhatsApp message to one
    party through ASVA. Colon separates name from message; without a colon
    the first word is taken as the name."""
    if ":" in rest:
        name_part, msg_part = rest.split(":", 1)
    else:
        parts = rest.split(None, 1)
        if len(parts) < 2:
            return ("To send a message, type it like this:\n\n"
                    "MSG Ramesh Traders: your goods are ready\n\n"
                    "(Name, then a colon, then your message.)")
        name_part, msg_part = parts
    name_part = name_part.strip()
    msg_part = msg_part.strip()
    if not name_part or not msg_part:
        return ("To send a message, type it like this:\n\n"
                "MSG Ramesh Traders: your goods are ready")

    db = require_db()
    matches = (
        db.table("clients")
        .select("id, name, whatsapp_number")
        .eq("business_id", business["id"])
        .ilike("name", f"%{name_part}%")
        .limit(6)
        .execute()
    ).data or []
    if not matches:
        return f"'{name_part}' - no party found with that name."
    if len(matches) > 1:
        names = ", ".join(c["name"] for c in matches[:5])
        return (f"'{name_part}' se kai clients mile: {names}.\n"
                f"Type the full name, like: MSG {matches[0]['name']}: your message")
    client = matches[0]
    if not client.get("whatsapp_number"):
        return f"{client['name']} has no WhatsApp number saved. Cannot send."

    result = await whatsapp.send_message(
        business_id=business["id"],
        to_number=client["whatsapp_number"],
        message_text=msg_part,
        plan=Plan(business["plan"]),
        message_type=MessageType.bot_reply,
        client_id=client["id"],
    )
    if result.get("queued"):
        return f"Message for {client['name']} is in the queue. It will go from your shop number."
    if result.get("sent"):
        return f"Message sent to {client['name']}."
    return f"{client['name']}: {_send_fail_note(result)}"


_PAID_AMT_RE = re.compile(
    r"^(.*?)[\s,]+(?:rs\.?\s*|₹\s*)?(\d[\d,]*(?:\.\d{1,2})?)\s*(?:/-)?\s*$",
    re.IGNORECASE)


def _split_paid_amount(arg: str):
    """Pull a trailing rupee amount off a PAID command:
    "Ramesh Electricals 5000" -> ("Ramesh Electricals", Decimal(5000)).
    Tolerates "rs 5000", "5,000", "5000/-". Returns (name, amount|None); the
    caller falls back to the whole string when the leftover name does not match a
    party (so a party name that ends in a number is not mangled)."""
    m = _PAID_AMT_RE.match((arg or "").strip())
    if not m:
        return (arg or "").strip(), None
    name = m.group(1).strip()
    if not name:                       # "PAID 5000" with no name is not a party
        return (arg or "").strip(), None
    try:
        return name, Decimal(m.group(2).replace(",", ""))
    except Exception:
        return name, None


async def _handle_paid_owner(
    business_id: str, client_name: str, plan: Plan, *, lang: str = "english"
) -> str:
    """Owner confirms a customer paid: PAID <name> [amount].

    This QUEUES the receipt for the app - it does not mark anything blindly. The
    owner opens ASVA, checks the amount + deposit account (their Cash/bank) and
    the bill it clears, then posts it into Tally with one tap. Tally stays the
    single source of truth (no double counting): the next sync reflects it back
    into the dashboard. A queued receipt also resolves any open promise/claim."""
    from app.services import receipts_queue as rq
    db = require_db()

    # Split an optional trailing amount: "PAID Ramesh Electricals 5000" ->
    # name="Ramesh Electricals", amt=5000 (also "rs 5000", "5,000", "5000/-").
    sel = "id, name, tally_ledger_name"
    raw = (client_name or "").strip()
    name_try, amount = _split_paid_amount(raw)
    status, rows = _resolve_party(db, business_id, name_try, sel)
    # If stripping the number left a name that does not resolve, the digits may
    # be part of the party name (e.g. a shop literally called "SHOP 21"): retry
    # with the whole string and no amount.
    if status != "one" and amount is not None:
        s2, r2 = _resolve_party(db, business_id, raw, sel)
        if s2 == "one":
            status, rows, amount = s2, r2, None
    if status != "one":
        # Remember the amount so picking a number re-runs "PAID #<id> <amount>".
        suffix = f" {amount}" if amount is not None else ""
        return _party_pick_msg(status, name_try, rows, lang,
                               pick_key=business_id, verb="PAID", suffix=suffix)
    client = rows[0]

    # Outstanding drives the default amount (owner can edit it in the popup).
    bill_resp = (
        db.table("bills").select("outstanding")
        .eq("business_id", business_id).eq("client_id", client["id"])
        .in_("status", ["pending", "partial", "overdue"])
        .order("invoice_date", desc=False).execute())
    open_total = sum(Decimal(str(b.get("outstanding") or 0)) for b in (bill_resp.data or []))
    if amount is None:
        amount = open_total
    if amount is None or amount <= 0:
        return f"{client['name']} has no pending amount to record."

    disp = names.clean_display(client["name"])
    ledger = client.get("tally_ledger_name") or client["name"]
    try:
        row = rq.create_pending(
            db, business_id, client_id=client["id"], party_ledger=ledger,
            party_display=disp, amount=amount)
    except ValueError:
        return f"{client['name']}: amount must be more than zero."
    if not row:
        return "Could not queue that right now. Please try again."
    # The owner has recorded this party's payment: close their open "tapped
    # Pay" on the pay page, whatever the amount.
    try:
        from app.services import pay_signals
        pay_signals.resolve_for_client(db, business_id, client["id"], "owner")
    except Exception:
        log.debug("pay signal resolve skipped", exc_info=True)

    # A queued receipt supersedes any promise/claim hold (it's being handled).
    try:
        promises.close_for_client(db, business_id, client["id"], "kept")
    except Exception:
        pass

    if lang == "hinglish":
        return (f"{disp} ka {inr(amount)} receipt app mein add kar diya. "
                f"ASVA kholein, deposit account (Cash/bank) check karke Tally mein post karein.")
    return (f"Queued {inr(amount)} from {disp}. Open ASVA, check the deposit "
            f"account (Cash/bank) and post it into Tally with one tap.")


async def _handle_terms(business_id: str, client_name: str, days: int, *, lang: str = "english") -> str:
    """TERMS <name> <days>: set the party's credit period. The reminder
    cadence scales with it automatically (90 din -> nudges at 9/21/45/
    63/90), and open bills' due dates are recomputed."""
    if not 1 <= days <= 365:
        return i18n.t(lang, "terms_range")
    db = require_db()
    status, rows = _resolve_party(db, business_id, client_name, "id, name, credit_days")
    if status != "one":
        return _party_pick_msg(status, client_name, rows, lang,
                               pick_key=business_id, verb="TERMS", suffix=f" {days}")
    client = rows[0]
    db.table("clients").update({"credit_days": days}).eq("id", client["id"]).execute()

    # Recompute due dates on open bills so the new cadence applies to them
    from datetime import timedelta
    open_resp = (
        db.table("bills")
        .select("id, invoice_date, is_opening_balance")
        .eq("business_id", business_id)
        .eq("client_id", client["id"])
        .in_("status", ["pending", "partial", "overdue"])
        .execute()
    )
    updated = 0
    for b in open_resp.data or []:
        if b.get("is_opening_balance"):
            continue  # OB bills stay due-on-FY-start
        new_due = (date.fromisoformat(str(b["invoice_date"])) + timedelta(days=days)).isoformat()
        db.table("bills").update({"due_date": new_due}).eq("id", b["id"]).execute()
        updated += 1

    return i18n.t(lang, "terms_set", name=names.clean_display(client["name"]),
                  days=days, updated=updated)


def _biz_is_en(business_id: str) -> bool:
    """Does this business message its customers in English? (yes unless it chose Hinglish)"""
    try:
        r = (require_db().table("businesses").select("msg_language")
             .eq("id", business_id).limit(1).execute())
        return not (r.data and r.data[0].get("msg_language") == "hinglish")
    except Exception:
        return True


async def _customer_statement(client: dict) -> str:
    """A customer asked HISAB: their own bills, in the shop's message language.
    Short lines, generous spacing - readable at any age."""
    db = require_db()
    bills_resp = (
        db.table("bills")
        .select("invoice_number, outstanding, invoice_date, status")
        .eq("business_id", client["business_id"])
        .eq("client_id", client["id"])
        .in_("status", ["pending", "partial", "overdue"])
        .order("invoice_date")
        .execute()
    )
    open_bills = bills_resp.data or []
    en = _biz_is_en(client["business_id"])
    if not open_bills:
        if en:
            return (f"Hello {client['name']} ji,\n\n"
                    "You have no pending bills.\n"
                    "All clear. Thank you!")
        return (f"Namaste {client['name']} ji,\n\n"
                "Aapka koi bill baaki nahi hai.\n"
                "Sab clear. Dhanyavaad!")

    total = Decimal(0)
    lines = ([f"Hello {client['name']} ji,", "Your account with us:", ""]
             if en else
             [f"Namaste {client['name']} ji,", "Aapka hisaab:", ""])
    for b in open_bills[:6]:
        amt = Decimal(str(b["outstanding"]))
        total += amt
        d = date.fromisoformat(str(b["invoice_date"])).strftime("%d-%m-%Y")
        lines.append(f"Bill {b.get('invoice_number') or '-'}: {inr(amt)} ({d})")
    if len(open_bills) > 6:
        rest = sum(Decimal(str(b["outstanding"])) for b in open_bills[6:])
        total += rest
        lines.append((f"...and {len(open_bills) - 6} more bills: {inr(rest)}") if en
                     else (f"...aur {len(open_bills) - 6} bills: {inr(rest)}"))
    if en:
        lines += ["", f"Total due: {inr(total)}", "",
                  "If you have already paid, reply PAID.", "Thank you!"]
    else:
        lines += ["", f"Kul baaki: {inr(total)}", "",
                  "Payment ho gaya ho to PAID reply karein.", "Dhanyavaad!"]
    return "\n".join(lines)


async def _handle_customer_optout(client: dict, from_number: str) -> str:
    """A customer asked to stop reminders. Pause them and notify the owner.
    Not advertised anywhere - this only fires if the customer initiates it."""
    db = require_db()
    try:
        db.table("clients").update({"reminders_enabled": False}).eq("id", client["id"]).execute()
    except Exception:
        log.exception("opt-out pause failed for %s", client.get("name"))
    try:
        await whatsapp.notify_owner(
            client["business_id"],
            f"{client['name']} ({from_number}) asked to stop reminders. "
            f"ASVA has paused them. To resume, tick the party on the Dashboard.")
    except Exception:
        log.exception("opt-out owner notify failed")
    if _biz_is_en(client["business_id"]):
        return ("OK. We will not send you payment reminders now.\n"
                "You can always talk to the shop directly. Thank you.")
    return ("Theek hai, aapko ab payment reminder nahi bhejenge.\n"
            "Zaroorat ho to dukaan se baat kar sakte hain. Dhanyavaad.")


# Customer re-opt-in words: a party who STOPped can turn reminders back on
# themselves ("they say again"), no owner action needed.
_OPTIN_WORDS = ("START", "CHALU", "SHURU", "RESUME", "CONTINUE", "SHURI")
_OPTIN_PHRASES = ("chalu kar", "shuru kar", "reminder chalu", "phir se bhej", "dobara bhej")


def _is_optin(upper: str, low: str) -> bool:
    return upper in _OPTIN_WORDS or any(p in low for p in _OPTIN_PHRASES)


async def _handle_customer_optin(client: dict, from_number: str) -> str:
    """A customer who previously STOPped asks to resume ("they say again").
    Turn reminders back on and tell the owner. Only acts if they were actually
    opted out, so a stray 'start' never nags the owner. Mirror of opt-out."""
    db = require_db()
    try:
        cur = (db.table("clients").select("reminders_enabled")
               .eq("id", client["id"]).limit(1).execute()).data
    except Exception:
        cur = None
    was_off = bool(cur) and cur[0].get("reminders_enabled") is False
    if not was_off:
        return ""  # not opted out - nothing to resume; stay silent
    try:
        db.table("clients").update({"reminders_enabled": True}).eq("id", client["id"]).execute()
    except Exception:
        log.exception("opt-in resume failed for %s", client.get("name"))
        return ""
    try:
        await whatsapp.notify_owner(
            client["business_id"],
            f"{client['name']} ({from_number}) asked to resume reminders. "
            f"ASVA has turned them back on.")
    except Exception:
        log.exception("opt-in owner notify failed")
    if _biz_is_en(client["business_id"]):
        return "Done. We will send you payment reminders again. Thank you."
    return "Theek hai, aapko phir se payment reminder bhejenge. Dhanyavaad."


async def _find_client_by_name(business_id: str, name: str) -> dict | None:
    """Find one client by the forgiving matcher. Returns the confident single
    match, or None (including when the name is ambiguous - the caller should
    prefer _resolve_party to show a which-one prompt)."""
    db = require_db()
    status, rows = _resolve_party(db, business_id, name)
    return rows[0] if status == "one" else None


async def _handle_exclude(business_id: str, name: str, exclude: bool, *, lang: str = "english") -> str:
    """Move a party on/off the do-not-chase list. Excluded parties get no more
    reminders and do not appear in the morning 'who to chase' checkpoint."""
    db = require_db()
    status, rows = _resolve_party(db, business_id, name)
    if status != "one":
        return _party_pick_msg(status, name, rows, lang, pick_key=business_id,
                               verb="EXCLUDE" if exclude else "INCLUDE")
    c = rows[0]
    disp = names.clean_display(c["name"])
    try:
        db.table("clients").update({"excluded": bool(exclude)}).eq("id", c["id"]).execute()
    except Exception:
        return "Could not update that right now. Please try again."
    return i18n.t(lang, "excluded_on" if exclude else "excluded_off", name=disp)


async def _handle_chase(business_id: str, name: str, *, lang: str = "english") -> str:
    """Owner override: cancel a Promise-to-Pay hold and resume reminders now."""
    db = require_db()
    status, rows = _resolve_party(db, business_id, name)
    if status != "one":
        return _party_pick_msg(status, name, rows, lang,
                               pick_key=business_id, verb="CHASE")
    c = rows[0]
    disp = names.clean_display(c["name"])
    if promises.close_for_client(db, business_id, c["id"], "cancelled"):
        return i18n.t(lang, "chase_resumed", name=disp)
    return i18n.t(lang, "chase_none", name=disp)


async def _handle_promises(business_id: str) -> str:
    """Owner view: the open promise-to-pay ledger (who claimed paid / gave a date)."""
    db = require_db()
    rows = promises.open_for_business(db, business_id)
    if not rows:
        return ("No open promises right now. When a customer says they have paid "
                "or gives a date, it will show here.")
    names = {}
    try:
        ids = list({r["client_id"] for r in rows})
        cr = (db.table("clients").select("id, name").in_("id", ids).execute()).data or []
        names = {c["id"]: c.get("name") for c in cr}
    except Exception:
        pass
    lines = ["*Open promises*"]
    for r in rows[:20]:
        nm = names.get(r["client_id"]) or "A customer"
        when = (f"by {r['promise_date']}" if r.get("kind") == "promise" and r.get("promise_date")
                else "says paid")
        amt = f" {inr(r['amount'])}" if r.get("amount") else ""
        lines.append(f"- {nm}: {when}{amt}")
    lines.append("\nReply *CHASE <name>* to resume reminders for anyone.")
    return "\n".join(lines)


async def _handle_paid_customer(client: dict) -> str:
    """Customer claimed payment - do NOT auto-mark. Notify owner to confirm.

    Security: anyone who knows the WhatsApp number could send PAID.
    Only the owner can actually mark bills as paid.
    """
    db = require_db()
    business_id = client["business_id"]

    # Notify owner on the company number. Tally is the source of truth now, so
    # nudge them to record it there - the next sync updates the dashboard/amount
    # automatically (works for partial payments too). The quick bot command
    # still exists as a fallback.
    await whatsapp.notify_owner(
        business_id,
        f"{client['name']} says PAID. If the money has come, enter the receipt "
        f"in Tally - ASVA updates automatically. Or send PAID {client['name']} "
        f"here to mark it right now.",
    )

    if _biz_is_en(business_id):
        return ("Thank you! We have noted your payment.\n"
                "The shop has been informed.")
    return ("Shukriya! Aapka payment note kar liya hai.\n"
            "Dukaan ko inform kar diya hai.")
