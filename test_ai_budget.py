"""Each shop's AI allowance (app/services/ai_budget.py, migration 067).

What must hold: the allowance is the plan's message allowance; over it, or over
PER_CUSTOMER_DAY for one customer, llm.generate makes no call and returns None
(callers then hand the message to the owner, never guess); the owner hears once
at 80% and once at 100%; nothing breaks before the migration runs; calls with no
shop attached are not metered; and every place that reads for a shop charges
the right shop and customer.
"""
import asyncio
import sys
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

sys.modules.setdefault("weasyprint", MagicMock())

from app.models import PRICE_YEARLY
from app.services import ai_budget, llm

BIZ, CUST = "b1", "c1"


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    ai_budget._per_customer.clear()
    monkeypatch.setattr("app.services.subscription.free_pilot_active", lambda *a, **k: False)


class DB:
    def __init__(self, answer=None, fails=False, plan="growth", version=PRICE_YEARLY):
        self.answer, self.fails, self.rpcs = answer, fails, []
        self.biz = {"plan": plan, "price_version": version}

    def table(self, name):
        biz = self.biz

        class Q:
            def select(self, *a): return self
            def eq(self, *a): return self
            def limit(self, *a): return self
            def execute(self): return MagicMock(data=[biz])
        return Q()

    def rpc(self, name, args):
        self.rpcs.append((name, args))
        if self.fails:
            raise RuntimeError("function consume_ai_call does not exist")
        return MagicMock(execute=lambda: MagicMock(data=self.answer))


def allow(db, client=CUST):
    with patch.object(ai_budget, "get_client", return_value=db), \
         patch.object(ai_budget, "_tell_owner", AsyncMock()) as told:
        return asyncio.run(ai_budget.allow(BIZ, client)), told


def test_allowance_is_the_plans_message_allowance():
    db = DB({"allowed": True, "count": 3})
    ok, _ = allow(db)
    assert ok and db.rpcs == [("consume_ai_call", {"p_business_id": BIZ, "p_limit": 1500})]
    db = DB({"allowed": True, "count": 3}, plan="pro", version=None)       # old monthly list
    allow(db)
    assert db.rpcs[0][1]["p_limit"] == 4000


def test_over_the_allowance_says_no():
    assert allow(DB({"allowed": False, "count": 1500}))[0] is False


def test_one_customer_cannot_burn_the_month():
    db = DB({"allowed": True, "count": 5})
    results = [allow(db)[0] for _ in range(ai_budget.PER_CUSTOMER_DAY + 1)]
    assert results[:-1] == [True] * ai_budget.PER_CUSTOMER_DAY and results[-1] is False
    assert allow(db, client="someone-else")[0] is True          # other customers unaffected


def test_before_migration_067_nothing_breaks():
    assert allow(DB(fails=True))[0] is True


@pytest.mark.parametrize("count,told", [(1200, True), (1500, True), (1201, False), (10, False)])
def test_owner_told_at_80_and_100_percent(count, told):
    _, note = allow(DB({"allowed": True, "count": count}))
    assert note.await_count == (1 if told else 0)


# ── the gate in llm.generate ───────────────────────────────────────────────
def test_generate_makes_no_call_over_the_allowance(monkeypatch):
    monkeypatch.setattr(llm.settings, "gemini_api_key", "k")
    post = AsyncMock(side_effect=AssertionError("must not call the AI"))
    monkeypatch.setattr(llm, "_post", post)
    monkeypatch.setattr(ai_budget, "allow", AsyncMock(return_value=False))
    with ai_budget.scope(BIZ, CUST):
        assert asyncio.run(llm.generate({"contents": []})) is None
    post.assert_not_awaited()


def test_calls_without_a_shop_are_not_metered(monkeypatch):
    monkeypatch.setattr(llm.settings, "gemini_api_key", "k")
    monkeypatch.setattr(llm.settings, "vertex_project", "")
    monkeypatch.setattr(llm, "_post", AsyncMock(return_value=MagicMock(status_code=200, json=lambda: {"ok": 1})))
    monkeypatch.setattr(ai_budget, "allow", AsyncMock(side_effect=AssertionError("not metered")))
    assert asyncio.run(llm.generate({"contents": []})) == {"ok": 1}
    assert ai_budget.current() is None                          # the scope never leaks


# ── every read is charged to the right shop ────────────────────────────────
def test_customer_replies_and_screenshots_are_charged_to_that_customer(monkeypatch):
    from app.services import ocr, replies
    seen = []

    async def classify(text):
        seen.append(("reply", ai_budget.current()))
        return None

    async def read_screenshot(b64, mt="image/jpeg"):
        seen.append(("screenshot", ai_budget.current()))
        return None
    monkeypatch.setattr(replies, "require_db", lambda: object())
    monkeypatch.setattr(replies.intent, "classify", classify)
    monkeypatch.setattr(ocr, "extract_payment", read_screenshot)
    monkeypatch.setattr(replies.whatsapp, "notify_owner", AsyncMock())
    monkeypatch.setattr(replies, "_forward_proof", AsyncMock())
    client = {"id": CUST, "name": "Ramesh", "business_id": BIZ}
    asyncio.run(replies.capture_reply(client, "kuch alag sa likha hai bhai"))
    asyncio.run(replies.capture_reply(client, "", media_b64="ZmFrZQ=="))
    assert seen == [("reply", (BIZ, CUST)), ("screenshot", (BIZ, CUST))]


def test_owner_bill_photos_are_charged_to_the_shop(monkeypatch):
    from app.services import bot, ocr
    seen = []

    async def read_bill(b64, mt):
        seen.append(ai_budget.current())
        return None
    monkeypatch.setattr(ocr, "is_configured", lambda: True)
    monkeypatch.setattr(ocr, "extract_bill", read_bill)
    asyncio.run(bot._handle_photo_bill({"id": BIZ}, "ZmFrZQ==", "image/jpeg"))
    assert seen == [(BIZ, None)]
