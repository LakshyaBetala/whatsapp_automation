"""Start free: a shop signs itself up and gets a code, safely; and what a lapsed shop keeps."""
import datetime as dt
import sys
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.modules.setdefault("weasyprint", MagicMock())

from app.routers import signup  # noqa: E402
from app.services import plans, wa_server  # noqa: E402
from test_team import DB  # noqa: E402

GOOD = {"business_name": "Gupta <Traders>", "owner_name": "Ramesh", "whatsapp_number": "98400 11111"}


@pytest.fixture
def web(monkeypatch):
    db = DB()
    monkeypatch.setattr(signup, "require_db", lambda: db)
    monkeypatch.setattr(wa_server, "request_server", lambda *a: pytest.fail("a sign-up must not start a WhatsApp process"))
    app = FastAPI()
    app.include_router(signup.router)
    return db, TestClient(app, base_url="https://app.test")


def test_a_shop_starts_itself_and_gets_its_code(web):
    db, c = web
    page = c.post("/start/new", data=GOOD)
    biz, code = db.t["businesses"][-1], db.t["pairing_codes"][0]
    assert page.url.path == "/start/ready" and not page.url.query
    assert f"{code['code'][:4]}-{code['code'][4:]}" in page.text and f"TV_CODE=&#x27;{code['code']}" in page.text
    assert biz["whatsapp_number"] == "919840011111" and biz["subscription_status"] == "trial" and biz["plan"] == "pro"
    assert biz["agent_token"] not in page.text and code["business_id"] == biz["id"]


def test_an_existing_shops_number_never_gets_a_code(web):
    db, c = web
    c.post("/start/new", data=GOOD)
    n, other = len(db.t["pairing_codes"]), TestClient(c.app, base_url="https://app.test")
    page = other.post("/start/new", data={**GOOD, "whatsapp_number": "+91 9840011111"})
    assert page.status_code == 409 and "already has ASVA" in page.text and "Gupta &lt;Traders&gt;" in page.text
    assert len(db.t["pairing_codes"]) == n and db.t["pairing_codes"][0]["code"][:4] not in page.text


@pytest.mark.parametrize("bad", [{"whatsapp_number": "12345"}, {"business_name": " "}, {"owner_name": ""}, {"website": "x"}])
def test_bad_forms_and_robots_make_nothing(web, bad):
    db, c = web
    c.post("/start/new", data={**GOOD, **bad})
    assert len(db.t["businesses"]) == 1 and not db.t.get("pairing_codes")


def test_a_flood_stops_at_the_daily_limit(web, monkeypatch):
    db, c = web
    monkeypatch.setattr(signup, "SIGNUPS_PER_DAY", 2)       # the fixture's own shop counts as one
    c.post("/start/new", data=GOOD)
    assert TestClient(c.app, base_url="https://app.test").post("/start/new", data={**GOOD, "whatsapp_number": "9840022222"}).status_code == 503
    assert len(db.t["businesses"]) == 2


def test_ready_without_a_code_goes_back_to_the_form(web):
    assert web[1].get("/start/ready").url.path == "/start"


def test_salesmen_stop_when_the_trial_is_over(monkeypatch):
    monkeypatch.setattr(plans.subs, "free_pilot_active", lambda today=None: False)
    day = lambda n: (dt.date.today() + dt.timedelta(days=n)).isoformat()
    assert plans.feature({"plan": "pro", "plan_expires_on": day(1)}, "salesmen") == 10
    over = {"plan": "pro", "plan_expires_on": day(-30)}
    assert plans.feature(over, "salesmen") == 0 and plans.feature(over, "visit_location") is False
