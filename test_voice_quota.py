"""Spoken commands a month: who has a number, what is counted, refills, and what never stops a shop."""
import datetime as dt
import json
import sys
from unittest.mock import MagicMock

import pytest

sys.modules.setdefault("weasyprint", MagicMock())

from fastapi.testclient import TestClient  # noqa: E402

from app import main  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import get_client  # noqa: E402,F401
from app.models import PRICE_MAIL_MONTHLY, PRICE_MAIL_YEARLY, REFILLS, Plan, plan_limits  # noqa: E402
from app.routers import admin, buy, mobile, ops, plan as plan_router  # noqa: E402
from app.services import llm, plans, voice_quota, whatsapp  # noqa: E402
from test_team import DB  # noqa: E402

AHEAD = (dt.date.today() + dt.timedelta(days=90)).isoformat()


class Shop(DB):
    """The fake database with migration 075's two functions."""

    def rpc(self, name, args):
        biz = next(b for b in self.t["businesses"] if b["id"] == args["p_business_id"])
        if name == "spend_voice":
            row = next((u for u in self.t["usage"] if u["period_month"] == voice_quota._month()), None)
            if not row:
                row = {"business_id": biz["id"], "period_month": voice_quota._month(), "voice_count": 0}
                self.t["usage"].append(row)
            row["voice_count"] += 1
            if row["voice_count"] > args["p_limit"] and biz.get("addon_voice"):
                biz["addon_voice"] -= 1
            out = {"used": row["voice_count"], "refill": biz.get("addon_voice") or 0}
        else:
            assert name == "add_voice_addon"
            biz["addon_voice"] = (biz.get("addon_voice") or 0) + args["p_count"]
            out = {"addon_voice": biz["addon_voice"]}
        return MagicMock(execute=lambda: MagicMock(data=out))


@pytest.fixture
def shop(monkeypatch, tmp_path):
    db = Shop()
    db.t["usage"] = []
    biz = db.t["businesses"][0]
    biz.update(plan="starter", price_version=PRICE_MAIL_YEARLY, plan_expires_on=AHEAD, subscription_status="active")
    monkeypatch.setenv("ASVA_VOICE_LOGS", str(tmp_path))
    for m in (mobile, admin, plan_router, ops):
        monkeypatch.setattr(m, "require_db", lambda: db)
    monkeypatch.setattr(plans.subs, "free_pilot_active", lambda today=None: False)
    for d in (mobile._voice_talk, mobile._voice_shops, mobile._voice_ai_used, voice_quota._day):
        d.clear()
    told = []

    async def notify(biz_id, text, **kw):
        told.append(text)
    monkeypatch.setattr(whatsapp, "notify_owner", notify)
    heard = {"text": "gupta ka balance"}

    async def generate(payload, **kw):
        return {"candidates": [{"content": {"parts": [{"text": json.dumps({"heard": heard["text"]})}]}}]}
    monkeypatch.setattr(llm, "generate", generate)
    db.biz, db.told, db.heard, db.web = biz, told, heard, TestClient(main.app)
    main._rl_hits.clear()
    return db


def speak(db, audio=True):
    part = {"inline_data": {"mime_type": "audio/wav", "data": "AAAA"}} if audio else {"text": "typed"}
    return db.web.post("/m/api/voice/ai", json={"token": "tok", "body": {"contents": [{"parts": [part]}]}}).status_code


def used(db):
    return sum(u.get("voice_count", 0) for u in db.t["usage"])


def test_the_plans_on_sale_and_their_numbers():
    for v in (PRICE_MAIL_YEARLY, PRICE_MAIL_MONTHLY):
        assert [plan_limits(p, v)["voice"] for p in (Plan.starter, Plan.growth, Plan.pro)] == [1500, 3250, 5000]
    assert [plan_limits(p, PRICE_MAIL_MONTHLY)["price"] for p in (Plan.starter, Plan.growth, Plan.pro)] == [499, 699, 999]
    assert "voice" not in plan_limits(Plan.starter, "2026-10") and "voice" not in plan_limits(Plan.pro, "2026-11")


def test_only_words_that_were_heard_are_counted(shop):
    assert speak(shop) == 200 and used(shop) == 1
    shop.heard["text"] = " "                                   # room noise
    assert speak(shop) == 200 and used(shop) == 1
    shop.heard["text"] = "typed words"
    assert speak(shop, audio=False) == 200 and used(shop) == 1


def test_used_up_then_a_refill_then_spent_one_by_one(shop, monkeypatch):
    shop.t["usage"] = [{"business_id": "b1", "period_month": voice_quota._month(), "voice_count": 1499}]
    assert speak(shop) == 200 and "this month's 1,500 voice commands are used" in shop.told[-1]
    assert speak(shop) == 429 and used(shop) == 1500
    assert speak(shop, audio=False) == 200                     # typing still works
    monkeypatch.setattr(ops, "_key_ok", lambda k: True)
    uid = "11111111-1111-1111-1111-111111111111"
    for rows in shop.t.values():
        for r in rows:
            for k in ("id", "business_id"):
                if r.get(k) == "b1":
                    r[k] = uid
    mobile._voice_shops.clear()
    mobile._voice_talk.clear()
    assert speak(shop) == 429
    r = shop.web.post("/ops/addon", json={"admin_key": "k", "business_id": uid, "packs": 1, "item": "voice"})
    assert r.status_code == 200 and shop.biz["addon_voice"] == 1000
    assert speak(shop) == 200 and shop.biz["addon_voice"] == 999      # at once, not after 5 minutes
    assert shop.web.get("/m/api/voice/plan", params={"token": "tok"}).json()["talk"]["left"] == 999


def test_the_owner_hears_it_once_at_80_percent(shop):
    shop.t["usage"] = [{"business_id": "b1", "period_month": voice_quota._month(), "voice_count": 1198}]
    for _ in range(4):
        assert speak(shop) == 200
    assert len(shop.told) == 1 and "1,200 of this month's 1,500" in shop.told[0] and "Rs 129 + GST" in shop.told[0]


def test_an_old_refill_is_gone_and_a_live_one_counts(shop):
    shop.biz.update(addon_voice=100, addon_voice_expires_on=(dt.date.today() - dt.timedelta(days=1)).isoformat())
    assert voice_quota.monthly(shop, "b1")["left"] == 1500
    shop.biz["addon_voice_expires_on"] = AHEAD
    assert voice_quota.monthly(shop, "b1")["left"] == 1600


def test_older_shops_and_our_own_trouble_never_stop_anyone(shop, monkeypatch):
    shop.biz["price_version"] = "2026-11"
    shop.t["usage"] = [{"business_id": "b1", "period_month": voice_quota._month(), "voice_count": 99999}]
    assert speak(shop) == 200 and used(shop) == 99999
    shop.biz["price_version"] = PRICE_MAIL_YEARLY
    mobile._voice_talk.clear()
    monkeypatch.setattr(voice_quota, "plan_limits", lambda *a: 1 / 0)      # cannot be read
    assert speak(shop) == 200


def test_a_count_that_fails_still_answers(shop, monkeypatch):
    monkeypatch.setattr(Shop, "rpc", lambda *a: 1 / 0)
    assert speak(shop) == 200 and speak(shop) == 200 and not shop.told


def test_trial_and_free_have_a_number_a_day(shop, monkeypatch):
    shop.biz["subscription_status"] = "trial"
    monkeypatch.setitem(voice_quota.PER_DAY, "trial", 2)
    assert [speak(shop) for _ in range(3)] == [200, 200, 429]
    shop.biz["subscription_status"] = "active"                # they paid: at once when the page is read again
    mobile._voice_talk.clear()
    assert speak(shop) == 200
    shop.biz["plan_expires_on"] = "2026-01-01"
    voice_quota._day.clear()
    mobile._voice_talk.clear()
    got = shop.web.get("/m/api/voice/plan", params={"token": "tok"}).json()
    assert got["plan"] == "free" and got["talk"]["limit"] == 10 and got["talk"]["per"] == "day"


def test_your_plan_page_and_a_refill_order(shop, monkeypatch):
    shop.biz.update(plan="growth", business_name="Gupta <b>", addon_messages=0, extra_salesmen=2)
    shop.t["usage"] = [{"business_id": "b1", "period_month": voice_quota._month(), "voice_count": 812, "message_count": 40}]
    page = shop.web.get("/admin/plan", params={"token": "tok"}).text
    assert "Voice + ASVA app plan" in page and "Rs 6,999 a year + GST" in page and "812 of 3,250" in page and "of 1,000" in page
    assert "0 of 3<" in page and "Gupta <b>" not in page and "—" not in page      # 1 salesman in the plan + 2 bought
    noted = []
    monkeypatch.setattr(buy, "record", lambda *a: noted.append(a))
    monkeypatch.setattr(settings, "operator_upi_id", "asva@ybl")
    monkeypatch.setattr(settings, "gst_rate_pct", 18)
    r = shop.web.post("/admin/plan/refill", data={"token": "tok", "item": "voice"}, follow_redirects=False)
    assert r.status_code == 303 and "tok" not in r.headers["location"] and "b1" in noted[0][2]
    pay = shop.web.get(r.headers["location"]).text
    assert "1,000 voice commands" in pay and "&#8377;129" in pay and "am=152" in pay and "we add it" in pay
    assert shop.web.post("/admin/plan/refill", data={"token": "tok", "item": "gold"}).status_code == 400


def test_a_trial_and_a_lapsed_shop_see_the_plans_not_refills(shop):
    shop.biz["subscription_status"] = "trial"
    page = shop.web.get("/admin/plan", params={"token": "tok"}).text
    assert "Free trial" in page and "/admin/plan/refill" not in page and "See the plans" in page
    shop.biz["plan_expires_on"] = "2026-01-01"
    page = shop.web.get("/admin/plan", params={"token": "tok"}).text
    assert "Free plan" in page and "0 of 10" in page and "e-mail, free" in page and "/admin/plan/refill" not in page


def test_extra_salesmen_only_on_a_plan_that_has_salesmen(shop):
    shop.biz.update(plan="pro", extra_salesmen=3)
    assert plans.salesmen_allowed(shop, shop.biz) == 13
    shop.biz.update(plan="growth", price_version="2026-12v")          # voice list: none included, each one bought
    assert plans.salesmen_allowed(shop, shop.biz) == 3
    shop.biz["plan"] = "starter"
    assert plans.salesmen_allowed(shop, shop.biz) == 0


def test_the_price_list_says_what_is_included():
    body = TestClient(main.app).get("/api/prices").json()
    assert [p["voice"] for p in body["plans"]] == [1500, 1500] and [p["salesmen"] for p in body["plans"]] == [0, 0]
    assert {r["item"]: r["price"] for r in body["refills"]} == {k: r["price"] for k, r in REFILLS.items()} == {
        "voice": 129, "messages": 199, "messages_2000": 749}


def test_the_owner_app_is_the_add_on_on_the_voice_list(monkeypatch):
    from app.services import subscription
    monkeypatch.setattr(subscription, "free_pilot_active", lambda *a: False)
    ahead = AHEAD
    shop = lambda **k: {"plan": "starter", "price_version": "2026-12vy", "plan_expires_on": ahead,
                        "subscription_status": "active", **k}
    assert not plans.owner_app(shop())                                         # Tally Voice alone
    assert plans.owner_app(shop(plan="growth"))                                # + the ASVA app
    assert plans.owner_app(shop(plan="pro", subscription_status="trial"))      # a trial has everything
    assert not plans.owner_app(shop(plan="growth", plan_expires_on="2026-01-01"))   # lapsed: the free tier
    assert plans.owner_app(shop(price_version="2026-12b"))                    # older lists keep their app
    assert plans.owner_app(shop(price_version=None))
