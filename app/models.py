"""Enums and Pydantic schemas shared across the app.

The enum *values* mirror the Postgres enum types in
migrations/001_initial_schema.sql - keep them in sync.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


# --- Enums (mirror DB) -------------------------------------------------
class Plan(str, Enum):
    starter = "starter"
    growth = "growth"
    pro = "pro"
    max = "max"


class Lang(str, Enum):
    hi = "hi"
    gu = "gu"
    mr = "mr"


class BillStatus(str, Enum):
    pending = "pending"
    partial = "partial"
    paid = "paid"
    overdue = "overdue"


class MessageType(str, Enum):
    invoice = "invoice"
    reminder = "reminder"
    payment_confirmation = "payment_confirmation"
    eod_digest = "eod_digest"
    post_payment_pitch = "post_payment_pitch"
    low_stock = "low_stock"
    monthly_pnl = "monthly_pnl"
    welcome = "welcome"
    owner_alert = "owner_alert"
    bot_reply = "bot_reply"
    balance_confirm = "balance_confirm"


class SyncType(str, Enum):
    poll = "poll"
    eod_force = "eod_force"
    import_ = "import"
    inventory = "inventory"
    pnl = "pnl"


# Plan limits + monthly price (INR). The message limit is enforced atomically
# in Postgres via increment_usage_if_allowed(p_limit=...), where p_limit is
# read from here - so these numbers ARE the live cap. Client caps are set high
# enough not to block Tally imports.
# Plans are metered by ACTIVE DEBTORS - parties with an open bill + a WhatsApp
# number that ASVA actually reminds. That is what the owner understands ("kitne
# khaate baaki hain") AND what drives cost (messages ~= debtors x touches), so
# revenue and cost scale together and margin stays put at any shop size.
#
# Priced at ~Rs2.3 / active-debtor / month. On paid Meta (~Rs0.15/utility msg,
# ~5-6 touches/debtor) this holds ~55% margin worst-case and ~70%+ typical; on
# OpenWA today the marginal cost is ~0 (near-100% margin).
#
# "messages" is a SILENT anti-abuse ceiling (debtors x 8), set well above real
# use so it never throttles reminders inside a tier. "clients" is uncapped in
# practice so a full Tally import is never blocked.
# Plans (October 2026; trial 15 days since Nov 2026): a free trial on full features, then priced by
# ACTIVE DEBTORS (parties with a WhatsApp number and an open bill):
#   Lite     Rs699   -> 100 active debtors
#   Collect  Rs999   -> 250 active debtors   (same features as Lite)
#   Recover  Rs1499  -> 500 active debtors  (+ AI replies, Recovery file, multi-company)
#   Custom   -> above 500, priced on request (price 0 = "contact us")
# "bot" = the ASVA owner assistant (LIST/BILL/photo/digest on WhatsApp); every
# plan includes it, along with the pay link and payment reconciliation.
# "daily_cap" = how many customer reminders this plan may send PER DAY. It is a
# SAFETY drip (not a paywall the shop feels): on Baileys an over-sending number
# gets throttled/banned, so we spread a big backlog over days, most-urgent first
# (see reminder_sweep priority drip). A new number is warmed up UNDER this (ramp
# over ~7 days). Higher tiers clear a large debtor book faster.
PLAN_LIMITS: dict[Plan, dict[str, int]] = {
    Plan.starter: {"debtors": 100, "messages": 900, "clients": 1000000, "price": 699, "bot": 1, "daily_cap": 50},
    Plan.growth: {"debtors": 250, "messages": 2250, "clients": 1000000, "price": 999, "bot": 1, "daily_cap": 100},
    Plan.pro: {"debtors": 500, "messages": 4000, "clients": 1000000, "price": 1499, "bot": 1, "daily_cap": 150},
    Plan.max: {"debtors": 2000, "messages": 16000, "clients": 1000000, "price": 0, "bot": 1, "daily_cap": 300},
}

# ── Price lists (businesses.price_version, migration 066) ─────────────────
# 2026-10 = the monthly plans above; every shop that existed before 5 Nov 2026
# keeps them. 2026-11 = yearly + GST with WhatsApp messages INCLUDED: "messages"
# is now the monthly allowance a shop sees and buys add-ons beyond, not a silent
# ceiling. Debtor caps and daily caps are unchanged.
PRICE_MONTHLY = "2026-10"
PRICE_YEARLY = "2026-11"
PLAN_LIMITS_YEARLY: dict[Plan, dict[str, int]] = {
    Plan.starter: {**PLAN_LIMITS[Plan.starter], "messages": 500, "price": 7999},
    Plan.growth: {**PLAN_LIMITS[Plan.growth], "messages": 1500, "price": 10999},
    Plan.pro: {**PLAN_LIMITS[Plan.pro], "messages": 3000, "price": 14999},
    Plan.max: {**PLAN_LIMITS[Plan.max]},
}
# 2026-12 = the launch prices (20 Dec 2026): Lite Rs 549 a month or Rs 5,999 a year, + GST, 300 WhatsApp
# messages a month included (with email reminders). New purchases only: every shop already on 2026-10 or
# 2026-11 renews at its own price. Collect and Recover stay as on the yearly list.
PRICE_LAUNCH_MONTHLY = "2026-12"
PRICE_LAUNCH_YEARLY = "2026-12y"
PLAN_LIMITS_LAUNCH_YEARLY: dict[Plan, dict[str, int]] = {
    **PLAN_LIMITS_YEARLY, Plan.starter: {**PLAN_LIMITS_YEARLY[Plan.starter], "messages": 300, "price": 5999}}
PLAN_LIMITS_LAUNCH_MONTHLY: dict[Plan, dict[str, int]] = {
    **{p: {**v, "price": round(v["price"] / 11)} for p, v in PLAN_LIMITS_YEARLY.items()},  # 12 months for 11
    Plan.starter: {**PLAN_LIMITS_YEARLY[Plan.starter], "messages": 300, "price": 549}}
# "voice" = spoken commands a month (services/voice_quota.py), on every list sold since 20 Dec 2026: about 300, 650
# and 1,000 bills at 5 commands a bill. A list without it (the older shops') has no limit.
VOICE_A_MONTH = {Plan.starter: 1500, Plan.growth: 3250, Plan.pro: 5000, Plan.max: 20000}
for _list in (PLAN_LIMITS_LAUNCH_YEARLY, PLAN_LIMITS_LAUNCH_MONTHLY):
    for _p, _n in VOICE_A_MONTH.items():
        _list[_p] = {**_list[_p], "voice": _n}
# 2026-12b = Lite by e-mail only (0 WhatsApp messages), Collect with WhatsApp, Recover for a team of
# salesmen. On sale once the mail service is set up (routers/buy.py on_sale); older shops keep their list.
PRICE_MAIL_MONTHLY = "2026-12b"
PRICE_MAIL_YEARLY = "2026-12by"
# Those are the founder prices of Collect and Recover: for the first FOUNDER_SHOPS shops that pay (services/plans.py
# on_sale), who keep them when they renew. After them the 2026-12c list is sold; Lite costs the same on both.
PRICE_FULL_MONTHLY = "2026-12c"
PRICE_FULL_YEARLY = "2026-12cy"
FOUNDER_SHOPS = 50
# 2026-12v = voice first (docs/PRICING-2026-12-23.md): Tally Voice alone, or with the ASVA app add-on (owner app,
# one salesman). No WhatsApp messages included: they are bought as credits (REFILLS). Sold from 23 Dec 2026;
# Recover (pro) is not sold on it, extra salesmen are bought one by one. Older shops keep their own list.
PRICE_VOICE_MONTHLY = "2026-12v"
PRICE_VOICE_YEARLY = "2026-12vy"
VOICE_PLAN_COMMANDS = 1500


def _mail_list(lite: int, collect: int, recover: int) -> dict[Plan, dict[str, int]]:
    own = {Plan.starter: {"messages": 0, "price": lite}, Plan.growth: {"messages": 1000, "price": collect},
           Plan.pro: {"messages": 2000, "price": recover}, Plan.max: {}}
    return {p: {**PLAN_LIMITS[p], **o, "voice": VOICE_A_MONTH[p]} for p, o in own.items()}


def _voice_list(voice: int, with_app: int) -> dict[Plan, dict[str, int]]:
    own = {Plan.starter: {"price": voice}, Plan.growth: {"price": with_app, "salesmen": 0}, Plan.pro: {"price": with_app, "salesmen": 0}}
    # No debtor limit that matters: WhatsApp is paid per message, e-mail is free.
    return {**{p: {**PLAN_LIMITS[p], **o, "debtors": PLAN_LIMITS[Plan.max]["debtors"], "messages": 0,
                   "voice": VOICE_PLAN_COMMANDS} for p, o in own.items()},
            Plan.max: {**PLAN_LIMITS[Plan.max], "voice": VOICE_A_MONTH[Plan.max]}}


_PRICE_LISTS = {PRICE_YEARLY: PLAN_LIMITS_YEARLY, PRICE_LAUNCH_YEARLY: PLAN_LIMITS_LAUNCH_YEARLY,
                PRICE_LAUNCH_MONTHLY: PLAN_LIMITS_LAUNCH_MONTHLY,
                PRICE_MAIL_YEARLY: _mail_list(4999, 6999, 9999), PRICE_MAIL_MONTHLY: _mail_list(499, 699, 999),
                PRICE_FULL_YEARLY: _mail_list(4999, 7999, 12999), PRICE_FULL_MONTHLY: _mail_list(499, 799, 1299),
                PRICE_VOICE_YEARLY: _voice_list(2999, 4998), PRICE_VOICE_MONTHLY: _voice_list(299, 498)}


def is_yearly(price_version: str | None) -> bool:
    return price_version in (PRICE_YEARLY, PRICE_LAUNCH_YEARLY, PRICE_MAIL_YEARLY, PRICE_FULL_YEARLY, PRICE_VOICE_YEARLY)


def messages_included(price_version: str | None) -> bool:
    """Lists that include a month's messages + GST + add-ons (everything after the 2026-10 monthly list)."""
    return price_version in _PRICE_LISTS


ADDON_MESSAGES = 500
ADDON_PRICE = 199             # + GST; refills and credits keep 50%+ margin at worst-case cost (user, 23 Dec)
# Bought once, used after the month's own number, good for a year (migration 075). 23 Dec 2026 sizes.
REFILLS = {"voice": {"label": "1,000 voice commands", "count": 1000, "price": 159},
           "messages": {"label": "500 WhatsApp messages", "count": ADDON_MESSAGES, "price": ADDON_PRICE},
           "messages_2000": {"label": "2,000 WhatsApp messages", "count": 2000, "price": 749}}
EXTRA_SALESMAN_PRICE = 99     # a month, + GST, each salesman (with the ASVA app add-on; none included on 2026-12v)
TRIAL_MESSAGE_CAP = 100       # the whole trial, on the yearly price list
# Owner-facing sends (from ASVA's own number) never count against a shop's allowance.
OWNER_MESSAGE_TYPES = frozenset({MessageType.eod_digest, MessageType.owner_alert, MessageType.bot_reply,
                                 MessageType.welcome, MessageType.monthly_pnl, MessageType.low_stock})


def plan_limits(plan: Plan, price_version: str | None = None) -> dict[str, int]:
    """A shop's limits and price. Unknown or missing version = the monthly list."""
    return _PRICE_LISTS.get(price_version, PLAN_LIMITS)[plan]


def debtor_cap(biz: dict) -> int:
    """How many parties a shop's plan reminds, on its own price list."""
    try:
        plan = Plan(biz.get("plan") or "starter")
    except ValueError:
        plan = Plan.starter
    return int(plan_limits(plan, biz.get("price_version")).get("debtors", PLAN_LIMITS[plan]["debtors"]))


def price_text(plan: Plan, price_version: str | None = None) -> str:
    """'Rs 999 a month' or 'Rs 10,999 a year + GST'; '' for a Custom plan."""
    price = int(plan_limits(plan, price_version).get("price", 0))
    if not price:
        return ""
    if is_yearly(price_version):
        return f"Rs {price:,} a year + GST"
    return f"Rs {price:,} a month + GST" if messages_included(price_version) else f"Rs {price:,} a month"

# ── Trade categories -> default credit period ─────────────────────────────
# Tally rarely carries a per-ledger credit period, so when it is missing ASVA
# falls back to the norm for the shop's trade (owner picks it once at setup and
# can override the number). A REAL Tally BillCreditPeriod always wins per party.
# Keys are the stored values; the labels are what the owner sees. "other" (and a
# blank/unknown category) defaults to 30 days. These are sensible starting points
# for Indian wholesale distribution, not hard rules - the owner can change the
# number, and Tally overrides per party.
CATEGORY_CREDIT_DAYS: dict[str, int] = {
    "electricals": 60,   # lighting / electrical goods - 2 months is normal
    "chemicals": 45,
    "hardware": 45,      # building hardware, sanitary, paints
    "pharma": 30,        # medical / pharma distribution - faster cycle
    "textiles": 60,      # cloth / garments - longer credit
    "fmcg": 15,          # groceries / fast-moving - short credit
    "electronics": 30,   # consumer electronics / mobiles - not electricals
    "auto_parts": 45,    # spares, tyres, lubricants
    "building_materials": 30,  # steel, cement, plywood, tiles
    "agri_inputs": 90,   # fertiliser, seeds, pesticides - paid after harvest
    "food_grains": 15,   # rice, dal, grain wholesale - daily rates
    "jewellery": 15,     # gold / silver - daily metal rate, short credit
    "other": 30,
}

# Owner-facing labels for the trade picker (order preserved for the UI).
CATEGORY_LABELS: dict[str, str] = {
    "electricals": "Electricals & lighting",
    "chemicals": "Chemicals",
    "hardware": "Hardware / sanitary / paints",
    "pharma": "Pharma / medical",
    "textiles": "Textiles / garments",
    "fmcg": "FMCG / groceries",
    "electronics": "Electronics / mobiles",
    "auto_parts": "Auto parts / tyres",
    "building_materials": "Steel / cement / plywood",
    "agri_inputs": "Fertiliser / seeds / pesticides",
    "food_grains": "Grains / pulses / kirana wholesale",
    "jewellery": "Jewellery / gold / silver",
    "other": "Other",
}

DEFAULT_CREDIT_DAYS = 30


def credit_days_for_category(category: str | None) -> int:
    """The fallback credit period for a trade. Unknown/blank -> 30 ('other')."""
    return CATEGORY_CREDIT_DAYS.get((category or "").strip().lower(), DEFAULT_CREDIT_DAYS)


def resolve_default_credit_days(business: dict | None) -> int:
    """The effective fallback credit period for a shop: an explicit
    default_credit_days wins; else the trade category's norm; else 30.
    Used everywhere a party has no Tally BillCreditPeriod."""
    if not business:
        return DEFAULT_CREDIT_DAYS
    explicit = business.get("default_credit_days")
    try:
        if explicit is not None and int(explicit) > 0:
            return int(explicit)
    except (TypeError, ValueError):
        pass
    return credit_days_for_category(business.get("category"))


# Owner-facing plan labels (the enum values stay stable in the DB).
PLAN_LABELS: dict[Plan, str] = {
    Plan.starter: "Tally Voice",
    Plan.growth: "Voice + ASVA app",
    Plan.pro: "Voice + ASVA team",
    Plan.max: "Custom",
}


def plan_has_bot(plan_value) -> bool:
    """Does this plan include the ASVA owner assistant (bot)? Every current plan
    does; the flag stays so a Custom deal can switch it off."""
    try:
        p = plan_value if isinstance(plan_value, Plan) else Plan(plan_value or "starter")
    except ValueError:
        p = Plan.starter
    return bool(PLAN_LIMITS[p].get("bot", 0))

# Tier order, cheapest first - used to recommend the right plan for a shop.
PLAN_ORDER: tuple[Plan, ...] = (Plan.starter, Plan.growth, Plan.pro, Plan.max)


def recommend_plan(active_debtors: int) -> Plan:
    """Smallest plan whose debtor cap covers this shop's active debtors."""
    for p in PLAN_ORDER:
        if active_debtors <= PLAN_LIMITS[p]["debtors"]:
            return p
    return Plan.max

# Reminder cadence (days after due date). Credit period is handled by due_date.
REMINDER_DAYS: tuple[int, ...] = (7, 15, 30, 45, 60)


# --- Payloads from the Tally agent ------------------------------------
class TallyVoucher(BaseModel):
    """A sales voucher the agent detected in Tally."""
    voucher_number: str
    ledger_name: str                 # debtor - matched to clients.tally_ledger_name
    amount: Decimal
    date: date
    invoice_number: Optional[str] = None


class TallyReceipt(BaseModel):
    """A payment receipt the agent detected in Tally."""
    ledger_name: str
    amount: Decimal
    date: date
    voucher_number: Optional[str] = None


class TallyOutstandingRow(BaseModel):
    """One bill-wise outstanding row from the one-click import."""
    ledger_name: str
    invoice_number: Optional[str] = None
    amount: Decimal
    invoice_date: date
    days_overdue: int = 0


class TallySyncPayload(BaseModel):
    """What the Windows agent POSTs to /tally/sync each poll."""
    business_id: str
    sync_type: SyncType = SyncType.poll
    vouchers: list[TallyVoucher] = Field(default_factory=list)
    receipts: list[TallyReceipt] = Field(default_factory=list)
    outstanding: list[TallyOutstandingRow] = Field(default_factory=list)


class TallySyncResult(BaseModel):
    bills_created: int = 0
    payments_applied: int = 0
    clients_created: int = 0
    errors: list[str] = Field(default_factory=list)


# --- Inbound WhatsApp (AiSensy webhook) -------------------------------
class InboundMessage(BaseModel):
    from_number: str
    text: str
    received_at: datetime = Field(default_factory=datetime.utcnow)
