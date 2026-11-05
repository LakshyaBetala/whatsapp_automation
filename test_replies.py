"""Reply-capture pipeline (capture_reply).

Covers every branch: keyword PAID (+amount), a confident promise (with date),
a confident paid_claim, a clear dispute (paused, owner told), the confidence gate
(unclear / low confidence forward to the owner, no hold), chatter falls
through, Gemini-off degrades to silent, and a
screenshot forwards proof + holds. Everything at the boundary is mocked, so no
network and no DB.
"""
import asyncio
import datetime as dt
import sys
from unittest.mock import MagicMock

sys.modules.setdefault("weasyprint", MagicMock())

from app.services import replies

CLIENT = {"id": "c1", "name": "Ramesh Traders", "business_id": "b1"}
FUTURE = (dt.date.today() + dt.timedelta(days=11)).isoformat()


class Rec:
    def __init__(self):
        self.created = []
        self.owner = []
        self.templates = []
        self.proof = []


def _setup(monkeypatch, verdict=None):
    rec = Rec()
    monkeypatch.setattr(replies, "require_db", lambda: object())

    def fake_create(db, bid, cid, **kw):
        rec.created.append({"business_id": bid, "client_id": cid, **kw})
        return {"id": "p1"}
    monkeypatch.setattr(replies.promises, "create", fake_create)

    async def fake_notify(bid, text, *, template_name=None, client_id=None):
        rec.owner.append(text)
        rec.templates.append(template_name)
    monkeypatch.setattr(replies.whatsapp, "notify_owner", fake_notify)

    async def fake_classify(text):
        return verdict
    monkeypatch.setattr(replies.intent, "classify", fake_classify)

    async def fake_proof(bid, name, mb, mt, caption):
        rec.proof.append((bid, name, caption))
    monkeypatch.setattr(replies, "_forward_proof", fake_proof)

    # Default: OCR reads nothing (tests that need a value override this). Keeps
    # every test off the live Gemini API. The screenshot path calls
    # ocr.extract_payment (amount + payer + ref + confidence).
    import app.services.ocr as _ocr
    async def _fake_pay(b64, mt="image/jpeg"):
        return None
    monkeypatch.setattr(_ocr, "extract_payment", _fake_pay)
    return rec


def _run(text, **kw):
    return asyncio.run(replies.capture_reply(CLIENT, text, **kw))


# ── keyword fast-path ───────────────────────────────────────────────────────
def test_keyword_paid_holds_and_notifies(monkeypatch):
    rec = _setup(monkeypatch)
    out = _run("PAID")
    assert rec.created and rec.created[0]["kind"] == "paid_claim"
    assert rec.created[0]["source"] == "keyword"
    assert rec.owner and "CHASE Ramesh Traders" in rec.owner[0]
    assert "replied to Ramesh Traders" in rec.owner[0]   # confirms we did NOT reply to the customer
    assert out is True                                    # acted -> bot stays silent to the customer


def test_keyword_paid_with_amount(monkeypatch):
    rec = _setup(monkeypatch)
    _run("PAID 20000")
    assert rec.created[0]["amount"] == 20000.0


def test_paid_with_amount_queues_a_receipt_in_payments_tab(monkeypatch):
    # A known customer reporting an amount lands in the owner's Payments tab,
    # party matched by their number, ready to confirm + post to Tally.
    rec = _setup(monkeypatch)
    queued = []
    monkeypatch.setattr(replies.rq, "create_pending",
                        lambda db, bid, **kw: queued.append(kw) or {"id": "r1"})
    client = {"id": "c1", "name": "Ramesh Traders", "business_id": "b1",
              "tally_ledger_name": "RAMESH TRADERS"}
    out = asyncio.run(replies.capture_reply(client, "PAID 5000"))
    assert out is True
    assert queued and queued[0]["amount"] == 5000.0
    assert queued[0]["party_ledger"] == "RAMESH TRADERS"
    assert queued[0]["client_id"] == "c1"
    assert rec.owner and "Payments tab" in rec.owner[0]


def test_keyword_paid_with_k_suffix(monkeypatch):
    rec = _setup(monkeypatch)
    _run("paid 20k")
    assert rec.created[0]["amount"] == 20000.0


# ── Gemini-classified branches ──────────────────────────────────────────────
def test_confident_promise_holds_with_date(monkeypatch):
    rec = _setup(monkeypatch, verdict={"intent": "promise", "amount": None,
                                       "promise_date": FUTURE, "confidence": 0.9})
    out = _run("5 tareek ko de dunga")
    assert rec.created[0]["kind"] == "promise"
    assert rec.created[0]["promise_date"] == FUTURE
    assert FUTURE in rec.owner[0]
    assert out is True


def test_confident_paid_claim(monkeypatch):
    rec = _setup(monkeypatch, verdict={"intent": "paid_claim", "amount": 5000.0,
                                       "promise_date": None, "confidence": 0.85})
    _run("maine aaj subah sab bhej diya")       # not a preset phrase: the model decides
    assert rec.created[0]["kind"] == "paid_claim" and rec.created[0]["amount"] == 5000.0


def test_clear_dispute_pauses_reminders_and_never_replies(monkeypatch):
    """Chasing someone who says the bill is wrong only hardens them: a clear
    dispute holds that customer for dispute_hold_days and tells the owner."""
    rec = _setup(monkeypatch, verdict={"intent": "dispute", "amount": None,
                                       "promise_date": None, "confidence": 0.9})
    monkeypatch.setattr(replies, "_disputed_recently", lambda *a: False)
    out = _run("bill galat hai, maal wapas kiya tha")
    (held,) = rec.created
    assert held["kind"] == "dispute"
    days = (held["hold_until"] - dt.datetime.now(dt.timezone.utc)).days
    assert replies.settings.dispute_hold_days - 1 <= days <= replies.settings.dispute_hold_days
    assert "disputes the bill" in rec.owner[0] and "PAUSED" in rec.owner[0]
    assert out is True                            # owner nudged -> bot silent to customer


def test_unsure_dispute_changes_nothing(monkeypatch):
    rec = _setup(monkeypatch, verdict={"intent": "dispute", "amount": None,
                                       "promise_date": None, "confidence": 0.3})
    assert _run("bill dekh lena") is True
    assert rec.created == [] and "needs your eye" in rec.owner[0]


def test_low_confidence_forwards_no_hold(monkeypatch):
    rec = _setup(monkeypatch, verdict={"intent": "paid_claim", "amount": None,
                                       "promise_date": None, "confidence": 0.3})
    out = _run("hmm maybe paid")
    assert rec.created == [] and out is True
    assert rec.owner and "needs your eye" in rec.owner[0]


def test_chatter_falls_through(monkeypatch):
    rec = _setup(monkeypatch, verdict={"intent": "chatter", "amount": None,
                                       "promise_date": None, "confidence": 0.9})
    assert _run("good morning ji") is False       # falls through, nothing acted on
    assert rec.created == [] and rec.owner == []


def test_ai_down_still_shows_the_owner_the_reply(monkeypatch):
    """AI off, rate-limited (429) or failing: nothing is paused and nothing goes
    to the customer, but the owner sees the customer's exact words, so a
    reply is never silently lost."""
    rec = _setup(monkeypatch, verdict=None)      # classify returns None
    assert _run("aapka hisab galat hai sir 2000 kam hai") is True
    assert rec.created == []
    assert rec.owner and "2000 kam hai" in rec.owner[0]
    assert "could not read" in rec.owner[0]


# ── screenshot ──────────────────────────────────────────────────────────────
def test_image_unreadable_forwards_without_holding(monkeypatch):
    # OCR off / failed (extract_payment returns None): we cannot tell if it is a
    # payment, so reminders are LEFT RUNNING and the owner is shown the photo.
    rec = _setup(monkeypatch)
    out = _run("", media_b64="ZmFrZQ==", media_type="image/jpeg")
    assert out is True
    assert rec.proof and rec.proof[0][0] == "b1" and rec.proof[0][1] == "Ramesh Traders"
    assert rec.created == []                       # no paid_claim, no pause
    assert "unchanged" in rec.proof[0][2].lower()
    assert rec.owner == []


def test_non_payment_image_does_not_hold_or_queue(monkeypatch):
    # A product photo / selfie / bill: classified is_payment=False -> never pause,
    # never queue a receipt. Just surface it to the owner.
    import app.services.ocr as ocr
    rec = _setup(monkeypatch)
    async def fake_pay(b64, mt="image/jpeg"):
        return ocr.PaymentExtract(is_payment=False, kind="other", amount=None, confidence=0.0)
    monkeypatch.setattr(ocr, "extract_payment", fake_pay)
    queued = []
    monkeypatch.setattr(replies.rq, "create_pending",
                        lambda db, bid, **kw: queued.append(kw) or {"id": "r1"})
    out = _run("", media_b64="ZmFrZQ==", media_type="image/jpeg")
    assert out is True
    assert queued == []                            # nothing queued
    assert rec.created == []                        # reminders NOT paused
    assert rec.proof and "not a payment" in rec.proof[0][2].lower()


def test_payment_image_no_amount_holds_but_does_not_queue(monkeypatch):
    # A genuine payment proof we cannot read an amount off: pause on grace, forward
    # it, but never queue a guessed amount.
    import app.services.ocr as ocr
    rec = _setup(monkeypatch)
    async def fake_pay(b64, mt="image/jpeg"):
        return ocr.PaymentExtract(is_payment=True, kind="upi", amount=None, confidence=0.3)
    monkeypatch.setattr(ocr, "extract_payment", fake_pay)
    queued = []
    monkeypatch.setattr(replies.rq, "create_pending",
                        lambda db, bid, **kw: queued.append(kw) or {"id": "r1"})
    out = _run("", media_b64="ZmFrZQ==", media_type="image/jpeg")
    assert out is True
    assert queued == []                            # no bogus amount
    assert rec.created and rec.created[0]["source"] == "screenshot"   # paused
    assert "could not read the amount" in rec.proof[0][2].lower()


def test_screenshot_with_readable_amount_queues_a_receipt(monkeypatch):
    # When ASVA can read the amount off a genuine payment screenshot, it goes to
    # the Payments tab.
    import app.services.ocr as ocr
    rec = _setup(monkeypatch)
    async def fake_pay(b64, mt="image/jpeg"):
        return ocr.PaymentExtract(is_payment=True, kind="upi", amount=310.0,
                                  payer="Ramesh", ref="123456789012", confidence=0.95)
    monkeypatch.setattr(ocr, "extract_payment", fake_pay)
    queued = []
    monkeypatch.setattr(replies.rq, "create_pending",
                        lambda db, bid, **kw: queued.append(kw) or {"id": "r1"})
    client = {"id": "c1", "name": "Ramesh Traders", "business_id": "b1",
              "tally_ledger_name": "RAMESH TRADERS"}
    out = asyncio.run(replies.capture_reply(client, "", media_b64="ZmFrZQ==", media_type="image/jpeg"))
    assert out is True
    assert queued and queued[0]["amount"] == 310.0
    # Amount read -> receipt queued, and the single image caption says so.
    assert rec.proof and "Payments tab" in rec.proof[0][2]
    assert rec.owner == []


def test_capture_reply_never_returns_a_customer_message(monkeypatch):
    """The safety property: ASVA never speaks to the customer. Every branch
    returns a bool (act / fall-through), never a string to send back."""
    verdicts = [
        None,
        {"intent": "chatter", "amount": None, "promise_date": None, "confidence": 0.9},
        {"intent": "promise", "amount": None, "promise_date": FUTURE, "confidence": 0.9},
        {"intent": "paid_claim", "amount": None, "promise_date": None, "confidence": 0.9},
        {"intent": "dispute", "amount": None, "promise_date": None, "confidence": 0.9},
        {"intent": "unclear", "amount": None, "promise_date": None, "confidence": 0.2},
    ]
    for v in verdicts:
        _setup(monkeypatch, verdict=v)
        assert isinstance(_run("kuch bhi likha hai"), bool)
    _setup(monkeypatch)
    assert isinstance(_run("PAID 5000"), bool)
    _setup(monkeypatch)
    assert isinstance(_run("", media_b64="ZmFrZQ=="), bool)


def test_hold_is_capped(monkeypatch):
    """A promise far in the future is capped at promise_max_hold_days."""
    far = (dt.date.today() + dt.timedelta(days=365)).isoformat()
    rec = _setup(monkeypatch, verdict={"intent": "promise", "amount": None,
                                       "promise_date": far, "confidence": 0.9})
    _run("will pay next year")
    hold = rec.created[0]["hold_until"]          # a timezone-aware datetime
    cap = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=replies.settings.promise_max_hold_days + 1)
    assert hold < cap                            # never silences longer than the cap


# ── October 2026: rules first, new routing, intent stored ─────────────────
def test_rule_settles_without_calling_the_model(monkeypatch):
    rec = _setup(monkeypatch)
    calls = []
    async def spy(text):
        calls.append(text)
        return None
    monkeypatch.setattr(replies.intent, "classify", spy)
    assert _run("kitna baki hai bhai") is True
    assert calls == []                       # the rule answered, no AI call
    assert rec.owner and "their balance" in rec.owner[0]
    assert rec.created == []                 # nothing paused


def test_nill_balance_pauses_once_then_the_owner_decides(monkeypatch):
    """A preset rule reads "Nill balance" as a dispute with no AI call. The
    first one pauses; a repeat within DISPUTE_REPAUSE_DAYS does not, so a
    debtor cannot stall forever by typing "no dues" every week."""
    rec = _setup(monkeypatch)
    monkeypatch.setattr(replies, "_disputed_recently", lambda *a: False)
    _run("Nill balance")
    assert rec.created[0]["kind"] == "dispute" and "PAUSED" in rec.owner[0]
    rec = _setup(monkeypatch)
    monkeypatch.setattr(replies, "_disputed_recently", lambda *a: True)
    _run("Nill balance")
    assert rec.created == [] and "did NOT act" in rec.owner[0]


def test_dispute_check_failing_means_no_pause(monkeypatch):
    rec = _setup(monkeypatch)                     # require_db() -> object(): the check errors
    _run("Nill balance")
    assert rec.created == [] and "did NOT act" in rec.owner[0]


def test_auto_greeting_and_order_are_silent(monkeypatch):
    rec = _setup(monkeypatch, verdict={"intent": "order", "confidence": 0.95,
                                       "amount": None, "promise_date": None})
    assert _run("Welcome to *Shanti Group* How can we help?") is False
    assert _run("10 box wire bhejo kal aur rate batao") is False
    assert rec.owner == [] and rec.created == []


def test_final_intent_is_stored(monkeypatch):
    _setup(monkeypatch)
    stored = []
    monkeypatch.setattr(replies.conversations, "record", lambda *a, **k: "row1")
    monkeypatch.setattr(replies.conversations, "set_intent",
                        lambda db, rid, it: stored.append((rid, it)))
    _run("statement bhejo")
    assert stored == [("row1", "statement_request")]


# ── the quiet window on notices that ask nothing of the owner ──────────────
def _told_before(monkeypatch, already: bool):
    """Pretend ASVA already sent (or did not send) an FYI about this party."""
    monkeypatch.setattr(replies, "_told_about_recently",
                        lambda bid, cid: already)


def test_vague_reply_does_not_ring_the_owner_twice(monkeypatch):
    # First vague message: the owner hears about it, tagged as an FYI so the
    # next one can be recognised as a repeat.
    rec = _setup(monkeypatch, verdict={"intent": "unclear", "confidence": 0.9})
    _told_before(monkeypatch, False)
    assert _run("bhai dekho") is True
    assert len(rec.owner) == 1 and rec.templates == [replies.FYI]

    # Second one within the window: ASVA still acts the same, says nothing.
    rec = _setup(monkeypatch, verdict={"intent": "unclear", "confidence": 0.9})
    _told_before(monkeypatch, True)
    assert _run("bhai dekho") is True
    assert rec.owner == []


def test_a_dispute_always_reaches_the_owner(monkeypatch):
    rec = _setup(monkeypatch, verdict={"intent": "dispute", "confidence": 0.95})
    _told_before(monkeypatch, True)       # even right after an FYI about them
    assert _run("maal kharab tha, paisa nahi dunga") is True
    assert len(rec.owner) == 1 and rec.templates == [None]   # a plain owner alert


def test_a_confident_promise_is_never_held_back(monkeypatch):
    rec = _setup(monkeypatch, verdict={"intent": "promise", "confidence": 0.95,
                                       "promise_date": FUTURE, "amount": None})
    _told_before(monkeypatch, True)
    assert _run("agle hafte de dunga") is True
    assert rec.created and len(rec.owner) == 1
