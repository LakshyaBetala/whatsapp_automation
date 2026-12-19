"""What each plan adds, beyond its party and message limits (models.PLAN_LIMITS).

Lite (starter): reminders on WhatsApp and e-mail, payments into Tally, phone app, Tally Voice.
Collect (growth): + salesmen - each gets a phone link to their parties, logs visits and cash.
Recover (pro): + where each visit was logged, and more salesmen.

The trial runs on Recover (license.create_business), so a new shop sees everything.
Only features added after the 2026-12 launch prices are gated here: nothing an existing
shop already uses is taken away.
"""
from __future__ import annotations

from app.models import Plan
from app.services import subscription as subs

FEATURES: dict[Plan, dict] = {
    Plan.starter: {"salesmen": 0, "visit_location": False},
    Plan.growth: {"salesmen": 3, "visit_location": False},
    Plan.pro: {"salesmen": 10, "visit_location": True},
    Plan.max: {"salesmen": 50, "visit_location": True},
}

UPGRADE_FOR = {"salesmen": "Collect", "visit_location": "Recover"}


def plan_of(biz: dict) -> Plan:
    if subs.free_pilot_active():
        return Plan.pro
    try:
        return Plan(biz.get("plan") or "starter")
    except ValueError:
        return Plan.starter


def feature(biz: dict, name: str):
    return FEATURES[plan_of(biz)][name]
