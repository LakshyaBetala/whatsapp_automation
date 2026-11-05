"""Customers' voice notes, inside the shop's AI allowance.

What must hold: a voice note is read with ONE AI call (words + verdict), charged
to that shop and customer; only for a customer who still owes; only short ones
and at most 3 per customer a day; the result goes through the same reply
handling as typed text, never to the AI a second time; a spoken "band karo"
opts out; anything not read goes to the owner, reminders unchanged; nothing is
ever sent to the customer.
"""
import asyncio
import json
import sys
from unittest.mock import AsyncMock, MagicMock

import pytest

sys.modules.setdefault("weasyprint", MagicMock())

from app.services import ai_budget, bot, cloud_api, intent, replies

VOICE = "T2dnUw" * 100          # a small stand-in for an Ogg voice note
CLIENT = {"id": "c1", "name": "Ramesh Traders", "business_id": "b1"}
VERDICT = {"intent": "promise", "amount": None, "promise_date": "2026-11-20", "confidence": 0.9}


@pytest.fixture(autouse=True)
def fresh():
    ai_budget._voice.clear()
    ai_budget._per_customer.clear()


def _gemini(obj):
    return {"candidates": [{"content": {"parts": [{"text": json.dumps(obj)}]}}]}


# ── intent.hear: one call, words and verdict ───────────────────────────────
def test_hear_returns_the_words_and_the_verdict_in_one_call(monkeypatch):
    sent = []

    async def gen(payload, **kw):
        sent.append(payload)
        return _gemini({"transcript": "sir 20 tareek ko bhej dunga", "intent": "promise",
                        "promise_date": "2026-11-20", "confidence": 0.9})
    monkeypatch.setattr(intent, "is_configured", lambda: True)
    monkeypatch.setattr(intent.llm, "generate", gen)
    monkeypatch.setattr(intent, "_today_ist", lambda: __import__("datetime").date(2026, 11, 5))
    words, verdict = asyncio.run(intent.hear(VOICE, "audio/ogg; codecs=opus"))
    assert words == "sir 20 tareek ko bhej dunga" and verdict["intent"] == "promise"
    assert len(sent) == 1
    assert sent[0]["contents"][0]["parts"][0]["inline_data"]["mime_type"] == "audio/ogg"


@pytest.mark.parametrize("answer", [None, _gemini({"transcript": "", "intent": "chatter",
                                                    "confidence": 0.9})])
def test_hear_gives_up_on_silence_or_no_answer(monkeypatch, answer):
    monkeypatch.setattr(intent, "is_configured", lambda: True)
    monkeypatch.setattr(intent.llm, "generate", AsyncMock(return_value=answer))
    assert asyncio.run(intent.hear(VOICE, "audio/ogg")) is None


def test_only_short_notes_and_three_a_day():
    assert ai_budget.voice_ok("b1", "c1", "A" * 400_000) is False          # ~300 KB: too long
    assert [ai_budget.voice_ok("b1", "c1", VOICE) for _ in range(4)] == [True, True, True, False]
    assert ai_budget.voice_ok("b1", "c2", VOICE) is True                    # per customer


# ── the shop's inbound flow ────────────────────────────────────────────────
@pytest.fixture
def shop(monkeypatch):
    rec = {"heard": [], "captured": [], "fyi": [], "optout": []}
    monkeypatch.setattr(bot, "require_db", lambda: object())
    monkeypatch.setattr(bot, "_clients_by_number", lambda db, n: [dict(CLIENT)])
    monkeypatch.setattr(bot, "_client_outstanding", lambda db, b, c: rec.get("owes", 18400))
    monkeypatch.setattr(bot.settings, "enable_promise_capture", True)

    async def hear(b64, mt):
        rec["heard"].append(ai_budget.current())
        return rec.get("hear_result", ("sir 20 tareek ko bhej dunga", VERDICT))
    monkeypatch.setattr(intent, "hear", hear)

    async def capture(c, t, **kw):
        rec["captured"].append((t, kw))
        return True
    monkeypatch.setattr(bot.replies, "capture_reply", capture)

    async def fyi(bid, cid, text):
        rec["fyi"].append(text)
    monkeypatch.setattr(bot.replies, "_fyi_owner", fyi)

    async def optout(c, n):
        rec["optout"].append(c["id"])
    monkeypatch.setattr(bot, "_handle_customer_optout", optout)
    return rec


def _voice_in(media=VOICE):
    return asyncio.run(bot.handle("919812345678", "", media_b64=media, media_type="audio/ogg",
                                  channel="shop"))


def test_a_voice_note_is_read_once_and_handled_like_typed_text(shop):
    assert _voice_in() == ""                                      # never a reply to the customer
    assert shop["heard"] == [("b1", "c1")]                        # charged to that customer
    (text, kw), = shop["captured"]
    assert text == "sir 20 tareek ko bhej dunga"
    assert kw["heard_verdict"] == VERDICT and kw["media_b64"] is None


def test_no_ai_for_a_customer_who_owes_nothing(shop):
    shop["owes"] = 0
    _voice_in()
    assert shop["heard"] == [] and shop["captured"] == []


def test_unread_voice_note_goes_to_the_owner(shop):
    shop["hear_result"] = None
    _voice_in()
    assert shop["captured"] == [] and "voice note" in shop["fyi"][0]
    shop["fyi"].clear()
    _voice_in(media="A" * 400_000)                                # too long: no AI at all
    assert len(shop["heard"]) == 1 and shop["fyi"]


def test_a_spoken_band_karo_opts_out(shop):
    shop["hear_result"] = ("bhai reminder band karo", {"intent": "chatter", "confidence": 0.9})
    _voice_in()
    assert shop["optout"] == ["c1"] and shop["captured"] == []


# ── capture_reply does not ask the AI again ────────────────────────────────
def test_capture_reply_uses_the_heard_verdict(monkeypatch):
    monkeypatch.setattr(replies, "require_db", lambda: object())
    monkeypatch.setattr(replies.intent, "classify", AsyncMock(side_effect=AssertionError("2nd AI call")))
    monkeypatch.setattr(replies.promises, "create", lambda *a, **k: {"id": "p1"})
    monkeypatch.setattr(replies.whatsapp, "notify_owner", AsyncMock())
    recorded = []
    monkeypatch.setattr(replies.conversations, "record", lambda db, b, c, body, **k: recorded.append(body))
    assert asyncio.run(replies.capture_reply(CLIENT, "sir 20 tareek ko bhej dunga",
                                             heard_verdict=VERDICT)) is True
    assert recorded == ["[voice note] sir 20 tareek ko bhej dunga"]


def test_official_api_voice_notes_are_picked_up():
    body = {"entry": [{"changes": [{"field": "messages", "value": {
        "metadata": {"phone_number_id": "1"},
        "messages": [{"from": "9198", "id": "w1", "type": "audio",
                      "audio": {"id": "MEDIA9", "mime_type": "audio/ogg; codecs=opus"}}]}}]}]}
    (m,), _ = cloud_api.parse_webhook(body)
    assert m["media_id"] == "MEDIA9" and m["media_type"].startswith("audio/ogg")
