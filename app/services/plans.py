"""What each plan adds, beyond its party and message limits (models.PLAN_LIMITS).

Lite (starter): reminders and bills by e-mail, payments into Tally, phone app, Tally Voice.
Collect (growth): + the same on WhatsApp, and one salesman with the salesman app.
Recover (pro): + a team of 10 salesmen, and where they are and where each visit was logged.

The trial runs on Recover (license.create_business), so a new shop sees everything.
Only features added after the 2026-12 launch prices are gated here: nothing an existing
shop already uses is taken away.
"""
from __future__ import annotations

import logging
import time

from app.db import get_client
from app.models import (FOUNDER_SHOPS, PRICE_FULL_MONTHLY, PRICE_FULL_YEARLY, PRICE_LAUNCH_MONTHLY, PRICE_LAUNCH_YEARLY,
                        PRICE_MAIL_MONTHLY, PRICE_MAIL_YEARLY, Plan, plan_limits)
from app.services import subscription as subs

log = logging.getLogger(__name__)
_left = {"n": FOUNDER_SHOPS, "at": float("-inf")}            # the public price page asks often: counted every 5 minutes

FEATURES: dict[Plan, dict] = {
    Plan.starter: {"salesmen": 0, "visit_location": False},
    Plan.growth: {"salesmen": 1, "visit_location": False},
    Plan.pro: {"salesmen": 10, "visit_location": True},
    Plan.max: {"salesmen": 50, "visit_location": True},
}

UPGRADE_FOR = {"salesmen": "Collect", "visit_location": "Recover"}


def on_sale() -> tuple[str, str]:
    """(monthly, yearly) price lists sold now. The list whose Lite is e-mail only goes on sale by itself when
    the mail service is set up: a plan that could send nothing is never sold."""
    from app.services import mailer
    if not mailer.configured():
        return PRICE_LAUNCH_MONTHLY, PRICE_LAUNCH_YEARLY
    return (PRICE_MAIL_MONTHLY, PRICE_MAIL_YEARLY) if founders_left() else (PRICE_FULL_MONTHLY, PRICE_FULL_YEARLY)


def founders_left() -> int:
    """Founder places not taken: shops that paid for Collect or Recover at those prices (a trial takes none).
    When it cannot be counted the last number stands: a buyer is never asked the higher price by our mistake."""
    db = get_client()
    if db is not None and time.monotonic() - _left["at"] > 300:
        _left["at"] = time.monotonic()
        try:
            paid = (db.table("businesses").select("id", count="exact").in_("price_version", [PRICE_MAIL_MONTHLY, PRICE_MAIL_YEARLY])
                    .in_("plan", [Plan.growth.value, Plan.pro.value]).eq("subscription_status", "active").limit(1).execute())
            _left["n"] = max(0, FOUNDER_SHOPS - int(paid.count or 0))
        except Exception as e:
            log.warning("founder places not counted (%s)", type(e).__name__)
    return _left["n"]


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


def salesmen_allowed(db, biz: dict) -> int:
    """The plan's salesmen plus the ones bought one by one (businesses.extra_salesmen, migration 075)."""
    n = feature(biz, "salesmen")
    if not n:
        return 0
    try:
        row = (db.table("businesses").select("extra_salesmen").eq("id", biz["id"]).limit(1).execute().data or [{}])[0]
    except Exception:                                    # before migration 075
        return n
    return n + int(row.get("extra_salesmen") or 0)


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
    if not mailer.configured() or not mail_only(db, [business_id]):
        return set()
    return set(mailer.emails_for(db, [business_id]))
