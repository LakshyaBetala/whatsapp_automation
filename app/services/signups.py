"""A new shop proves its WhatsApp number by messaging ASVA from it.

The start page gives the browser a one-time word; the owner sends "START ASVA <word>" from their WhatsApp to the ASVA
number. The number the message comes from IS the shop's number: nothing to mistype, no OTP to pay for, and ASVA never
messages someone who did not write first. A number that already has a shop gets its new code only on that WhatsApp,
never in the browser: otherwise a stranger could talk an owner into sending their word and open the owner's shop.
"""
from __future__ import annotations

import datetime as _dt
import logging
import re
import secrets
import time

from app.services import license as lic
from app.services import pairing

log = logging.getLogger(__name__)

WAIT_S = 1800
CODE_HOURS = 72
PER_DAY = 40                # a stop for a flood of made-up shops
_WORD = re.compile(r"^\W*START ASVA ([A-Z0-9]{6})\b")
# shortcut: waits in this process's memory (one worker, 30 minutes); a restart means pressing the button once more.
# Move to a table if the backend ever runs more than one process.
_wait: dict[str, dict] = {}


_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def begin(shop: str, owner: str, ref: str = "") -> str:
    """A secret for this browser's cookie; get(key)["word"] is what the owner sends."""
    for k in [k for k, v in _wait.items() if time.monotonic() - v["at"] > WAIT_S]:
        _wait.pop(k, None)
    if len(_wait) >= 2000:
        raise RuntimeError("too many sign-ups waiting")
    key = secrets.token_urlsafe(24)
    _wait[key] = {"shop": shop, "owner": owner, "word": pairing.generate_code()[:6], "at": time.monotonic(),
                  "code": None, "has": False, "ref": ref if _UUID.match(ref or "") else ""}
    return key


def get(key: str) -> dict | None:
    w = _wait.get(key or "")
    return w if w and time.monotonic() - w["at"] <= WAIT_S else None


def heard(db, from_number: str, text: str, business: dict | None) -> str | None:
    """The reply to "START ASVA <word>" on ASVA's own number; None when the message is something else."""
    m = _WORD.match((text or "").upper())
    if not m:
        return None
    w = next((v for v in _wait.values() if v["word"] == m[1] and time.monotonic() - v["at"] <= WAIT_S), None)
    if not w or w["code"]:
        return "This link has expired. Open app.tryasva.com/start and press the button once more."
    phone = lic.normalize_wa_number(from_number)
    if not re.fullmatch(r"91[6-9]\d{9}", phone):
        return "ASVA works with Indian mobile numbers for now. Reply here and our team will help you."
    if business:
        w["has"] = True
        code = pairing.active_code(db, business["id"]) or pairing.mint(db, business["id"], CODE_HOURS, "self-again")
        return (f"This number already has ASVA for {business.get('business_name') or 'your shop'}. To set it up on a "
                f"computer again, use this code:\n\n*{code['code_display']}*\n\nIt opens your shop, so do not share it.")
    day = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=1)).isoformat()
    if len((db.table("businesses").select("id").gte("created_at", day).limit(PER_DAY).execute()).data or []) >= PER_DAY:
        log.warning("self sign-up: daily limit reached")
        return "Many shops are starting today. Our team will message you here and set yours up."
    biz = lic.create_business(db, owner_name=w["owner"], whatsapp_number=phone, business_name=w["shop"], months=0,
                              reserve_wa=False)
    if w.get("ref") and w["ref"] != biz["id"]:            # came from another shop's reminder: credit that shop
        try:
            db.table("businesses").update({"referred_by": w["ref"]}).eq("id", biz["id"]).execute()
            log.info("Self sign-up %s came from shop %s's reminder", biz["id"], w["ref"])
        except Exception:                                 # before migration 077, or a ref that is not a shop
            log.warning("could not record referred_by for %s", biz["id"])
    code = pairing.mint(db, biz["id"], CODE_HOURS, "self-signup")
    w["code"] = code["code"]
    log.info("Self sign-up: business %s", biz["id"])
    return (f"Welcome to ASVA. Your setup code for {w['shop']}:\n\n*{code['code_display']}*\n\nOn your Tally computer "
            "open tryasva.com/download, install ASVA and type this code. It works for 3 days. Do not share it.")
