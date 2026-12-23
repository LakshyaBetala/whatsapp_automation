"""Whose phone our messages do not get to.

A shop's WhatsApp had 17 customers failing every hour for days (Dec 2026), most of them numbers that used to work, and
nobody told the owner. The sweep now rests such a number (e-mail still goes, if there is one), and the owner sees the
name in Today and in the morning message: a wrong number is the one thing only the owner can fix.

Judged by phone number, from the send queue: a corrected number has no failures, so it is messaged at the next sweep.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone

log = logging.getLogger(__name__)

IST = timezone(timedelta(hours=5, minutes=30))
LOOKBACK = 14
REST_NO_WHATSAPP, REST_FAILING = 7, 3          # days


def key(phone) -> str:
    """The last ten digits: the queue and the customer card write the country code differently."""
    return "".join(ch for ch in str(phone or "") if ch.isdigit())[-10:]


def judge(rows: list, today: date) -> dict:
    """{phone key: {"bad", "rest"}} for numbers whose latest attempts failed. rows: queue rows {phone, status,
    last_error, created_at}, any order. bad = tell the owner: no WhatsApp on it, or failing on 2+ days. rest = do not
    try today. An expired row is the shop's own WhatsApp being off, not the number. Pure."""
    fails: dict = {}
    for r in sorted(rows, key=lambda r: str(r["created_at"])):
        k = key(r.get("phone"))
        if r.get("status") == "sent":
            fails.pop(k, None)
        elif k and r.get("status") == "failed" and not str(r.get("last_error") or "").startswith("expired"):
            day = datetime.fromisoformat(str(r["created_at"]).replace("Z", "+00:00")).astimezone(IST).date()
            f = fails.setdefault(k, {"days": set(), "none": False})
            f["days"].add(day)
            f["none"] = r.get("last_error") == "not_on_whatsapp"
    out = {}
    for k, f in fails.items():
        bad = f["none"] or len(f["days"]) >= 2
        rest = REST_NO_WHATSAPP if f["none"] else REST_FAILING if bad else 1
        out[k] = {"bad": bad, "rest": (today - max(f["days"])).days < rest}
    return out


def for_businesses(db, business_ids: list, today: date) -> dict:
    """{business_id: judge()} over the last LOOKBACK days. {} on any error: then nobody rests and nobody is named."""
    if not business_ids:
        return {}
    try:
        rows = (db.table("wa_outbox").select("business_id, phone:payload->>phone, status, last_error, created_at")
                .in_("business_id", list(business_ids)).in_("status", ["sent", "failed"])
                .gte("created_at", (today - timedelta(days=LOOKBACK)).isoformat()).execute()).data or []
        by_shop: dict = {}
        for r in rows:
            by_shop.setdefault(r["business_id"], []).append(r)
        return {bid: judge(rs, today) for bid, rs in by_shop.items()}
    except Exception:
        log.warning("could not read which numbers fail", exc_info=True)
        return {}


def bad_phones(db, business_id: str, today: date) -> set:
    """Phone keys of one shop the owner should correct."""
    return {k for k, v in for_businesses(db, [business_id], today).get(business_id, {}).items() if v["bad"]}
