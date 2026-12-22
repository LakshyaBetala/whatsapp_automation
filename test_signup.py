"""Start free: the shop proves its number on WhatsApp, gets a code, and the right prices; and what a lapsed shop keeps."""
import datetime as dt
import sys
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.modules.setdefault("weasyprint", MagicMock())

from app.config import settings  # noqa: E402
from app.models import PRICE_VOICE_YEARLY  # noqa: E402
from app.routers import signup  # noqa: E402
from app.services import mailer, plans, signups, wa_server  # noqa: E402
from test_team import DB  # noqa: E402

GOOD = {"business_name": "Gupta <Traders>", "owner_name": "Ramesh"}
PHONE = "919840011111"


def browser(app):
    return TestClient(app, base_url="https://app.test")


@pytest.fixture
def web(monkeypatch):
    db = DB()
    monkeypatch.setattr(signups, "_wait", {})
    monkeypatch.setattr(wa_server, "request_server", lambda *a: pytest.fail("a sign-up must not start a WhatsApp process"))
    app = FastAPI()
    app.include_router(signup.router)
    return db, browser(app)


def word():
    return list(signups._wait.values())[-1]["word"]


def test_nothing_is_made_until_the_shop_writes_from_its_own_number(web):
    db, c = web
    page = c.post("/start/new", data=GOOD)
    assert page.url.path == "/start/verify" and f"START ASVA {word()}" in page.text and "Gupta &lt;Traders&gt;" in page.text
    assert len(db.t["businesses"]) == 1 and not db.t.get("pairing_codes")
    assert c.get("/start/state").json() == {"next": "", "has": False}

    reply = signups.heard(db, PHONE, f"start asva {word().lower()} ", None)
    biz, code = db.t["businesses"][-1], db.t["pairing_codes"][0]
    shown = f"{code['code'][:4]}-{code['code'][4:]}"
    assert shown in reply and biz["whatsapp_number"] == PHONE and biz["business_name"] == "Gupta <Traders>"
    assert biz["subscription_status"] == "trial" and biz["plan"] == "pro"
    assert biz["plan_expires_on"] == (dt.date.today() + dt.timedelta(days=settings.trial_days)).isoformat()
    assert c.get("/start/state").json()["next"] == "/start/ready"
    ready = c.get("/start/ready")
    assert shown in ready.text and f"TV_CODE=&#x27;{code['code']}" in ready.text and biz["agent_token"] not in ready.text
    signups._wait.clear()
    assert shown in c.get("/start/ready").text                                       # a restart does not lose it
    assert browser(c.app).get("/start/ready").url.path == "/start"                   # another browser sees nothing


def test_one_word_makes_one_shop(web):
    db, c = web
    c.post("/start/new", data=GOOD)
    signups.heard(db, PHONE, f"START ASVA {word()}", None)
    assert "expired" in signups.heard(db, "919840022222", f"START ASVA {word()}", None)
    assert "expired" in signups.heard(db, "919840022222", "START ASVA ZZZZZZ", None)
    assert len(db.t["businesses"]) == 2


def test_an_owner_talked_into_sending_a_word_gives_nothing_to_that_browser(web):
    db, c = web
    c.post("/start/new", data=GOOD)
    reply = signups.heard(db, PHONE, f"START ASVA {word()}", db.t["businesses"][0])
    code = db.t["pairing_codes"][0]["code"]
    assert code[:4] in reply and "already has ASVA for Rishab" in reply and len(db.t["businesses"]) == 1
    assert c.get("/start/state").json() == {"next": "", "has": True}
    assert code[:4] not in c.get("/start/verify").text and c.get("/start/ready").url.path == "/start"


@pytest.mark.parametrize("text", ["hi", "I want to start ASVA", "LIST", "", "START ASVA"])
def test_other_messages_are_left_to_the_bot(web, text):
    assert signups.heard(web[0], PHONE, text, None) is None


def test_foreign_numbers_old_words_and_floods_make_nothing(web, monkeypatch):
    db, c = web
    c.post("/start/new", data=GOOD)
    say = f"START ASVA {word()}"
    assert "Indian mobile" in signups.heard(db, "14155550100", say, None)
    monkeypatch.setattr(signups, "PER_DAY", 1)                                       # the fixture's own shop is one
    assert "Our team" in signups.heard(db, PHONE, say, None)
    list(signups._wait.values())[0]["at"] -= signups.WAIT_S + 1
    assert "expired" in signups.heard(db, PHONE, say, None)
    assert len(db.t["businesses"]) == 1


@pytest.mark.parametrize("bad", [{"business_name": " "}, {"owner_name": ""}, {"website": "x"}])
def test_bad_forms_and_robots_start_nothing(web, bad):
    web[1].post("/start/new", data={**GOOD, **bad})
    assert not signups._wait


def test_the_bot_number_answers_it_and_the_shop_number_never_does(web, monkeypatch):
    import asyncio

    from app.services import bot
    db, c = web
    c.post("/start/new", data=GOOD)
    say = f"START ASVA {word()}"
    monkeypatch.setattr(bot, "require_db", lambda: db)
    monkeypatch.setattr(bot, "_match_row", lambda *a, **k: None)

    async def shop(*a, **k):
        return ""
    monkeypatch.setattr(bot, "_handle_shop_inbound", shop)
    assert asyncio.run(bot.handle(PHONE, say, channel="shop")) == "" and len(db.t["businesses"]) == 1
    assert "Welcome to ASVA" in asyncio.run(bot.handle(PHONE, say, channel="bot"))


def test_a_new_shop_is_quoted_the_prices_on_sale(web, monkeypatch):
    db, c = web
    for on, want in ((False, PRICE_VOICE_YEARLY), (True, PRICE_VOICE_YEARLY)):      # voice first: mail or not
        monkeypatch.setattr(mailer, "configured", lambda on=on: on)
        c.post("/start/new", data=GOOD)
        signups.heard(db, PHONE, f"START ASVA {word()}", None)
        assert db.t["businesses"][-1]["price_version"] == want


def test_salesmen_stop_when_the_trial_is_over(monkeypatch):
    monkeypatch.setattr(plans.subs, "free_pilot_active", lambda today=None: False)
    day = lambda n: (dt.date.today() + dt.timedelta(days=n)).isoformat()
    assert plans.feature({"plan": "pro", "plan_expires_on": day(1)}, "salesmen") == 10
    over = {"plan": "pro", "plan_expires_on": day(-30)}
    assert plans.feature(over, "salesmen") == 0 and plans.feature(over, "visit_location") is False


def test_every_page_promises_the_same_trial():
    from app import site
    from app.config import settings
    assert f"{settings.trial_days}-day free trial" in site._nav("/") and "15" not in site._nav("/")


def test_a_shop_that_starts_from_a_reminder_is_credited_to_the_sender(web):
    """The credit chain (22 Dec 2026): the pay page's "Start free" carries ?ref=<the shop that sent the reminder>."""
    db, c = web
    sender = db.t["businesses"][0]["id"] = "050d368d-2204-4b08-a242-3dc035c8f58f"
    c.get(f"/start?ref={sender}")
    c.post("/start/new", data=GOOD)
    signups.heard(db, PHONE, f"START ASVA {word()}", None)
    assert db.t["businesses"][-1].get("referred_by") == sender
    c2 = browser(c.app)
    c2.get("/start?ref=not-a-shop-id")                    # anything else is ignored, never stored
    c2.post("/start/new", data=dict(GOOD, business_name="Other"))
    signups.heard(db, "919840022222", f"START ASVA {word()}", None)
    assert not db.t["businesses"][-1].get("referred_by")
