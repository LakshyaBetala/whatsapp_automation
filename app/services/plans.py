"""What each plan adds, beyond its party and message limits (models.PLAN_LIMITS).

Tally Voice (starter): voice in Tally, reminders by e-mail, WhatsApp by bought credits. No salesmen.
Voice + ASVA app (growth): owner app; salesmen bought one by one (Rs 99 a month each, none included on 2026-12v).
Voice + ASVA team (pro, the older Recover, not sold since 23 Dec): 10 salesmen, where each visit was logged.

The trial runs on Recover (license.create_business), so a new shop sees everything.
Only features added after the 2026-12 launch prices are gated here: nothing an existing
shop already uses is taken away.
"""
from __future__ import annotations

import logging

from app.models import PRICE_VOICE_MONTHLY, PRICE_VOICE_YEARLY, Plan, plan_limits
from app.services import subscription as subs

log = logging.getLogger(__name__)

FEATURES: dict[Plan, dict] = {
    Plan.starter: {"salesmen": 0, "visit_location": False},
    Plan.growth: {"salesmen": 1, "visit_location": False},
    Plan.pro: {"salesmen": 10, "visit_location": True},
    Plan.max: {"salesmen": 50, "visit_location": True},
}

UPGRADE_FOR = {"salesmen": "a salesman add-on (Rs 99 a month)", "visit_location": "Voice + ASVA team"}


def on_sale() -> tuple[str, str]:
    """(monthly, yearly) price lists sold now: voice first since 23 Dec 2026 (models.PRICE_VOICE_*). Every plan on
    it works without the mail service (voice is the product; WhatsApp credits are bought), so it is always sold."""
    return PRICE_VOICE_MONTHLY, PRICE_VOICE_YEARLY


def plan_of(biz: dict) -> Plan:
    if subs.free_pilot_active():
        return Plan.pro
    try:
        return Plan(biz.get("plan") or "starter")
    except ValueError:
        return Plan.starter


def feature(biz: dict, name: str):
    if subs.live_status(biz.get("plan_expires_on")) == "suspended":      # the free tier after a trial or a lapsed plan
        return type(FEATURES[Plan.starter][name])()
    return FEATURES[plan_of(biz)][name]


def owner_app(biz: dict) -> bool:
    """The owner app is the ASVA app add-on on the voice list (2026-12v): Tally Voice alone, or a lapsed shop, has it
    locked. A trial has everything; every older list keeps the app it always had. biz needs plan, price_version,
    plan_expires_on, subscription_status."""
    if subs.free_pilot_active() or biz.get("price_version") not in (PRICE_VOICE_MONTHLY, PRICE_VOICE_YEARLY):
        return True
    live = subs.live_status(biz.get("plan_expires_on")) in ("active", "grace")
    if live and biz.get("subscription_status") == "trial":
        return True
    return live and plan_of(biz) != Plan.starter


def salesmen_allowed(db, biz: dict) -> int:
    """The plan's salesmen plus the ones bought one by one (businesses.extra_salesmen, migration 075)."""
    n = feature(biz, "salesmen")
    if not n:
        return 0
    try:
        row = (db.table("businesses").select("extra_salesmen, price_version").eq("id", biz["id"]).limit(1)
               .execute().data or [{}])[0]
    except Exception:                                    # before migration 075
        return n
    included = plan_limits(plan_of(biz), row.get("price_version")).get("salesmen", n)   # 0 on 2026-12v: each one bought
    return included + int(row.get("extra_salesmen") or 0)


def mail_only(db, business_ids) -> set:
    """Shops whose plan has no WhatsApp messages (Lite on 2026-12b) and no bought pack left."""
    if subs.free_pilot_active() or not business_ids:
        return set()
    try:
        rows = (db.table("businesses").select("id, plan, price_version, subscription_status, addon_messages")
                .in_("id", list(business_ids)).execute().data or [])
    except Exception:                                    # before migration 066
        return set()
    return {r["id"] for r in rows if r.get("subscription_status") != "trial" and not (r.get("addon_messages") or 0)
            and plan_limits(plan_of(r), r.get("price_version"))["messages"] == 0}


def mail_reach(db, business_id: str) -> set:
    """Customers a mail-only shop can reach: those with an e-mail address. Empty for every other shop."""
    from app.services import mailer
    if not mailer.can_send(mailer.shops(db, [business_id]).get(business_id, {})) or not mail_only(db, [business_id]):
        return set()
    return set(mailer.emails_for(db, [business_id]))
