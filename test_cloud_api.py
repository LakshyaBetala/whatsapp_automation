"""WhatsApp Cloud API transport (app/services/cloud_api.py) and its wiring.

What must hold: customer-facing sends from a connected shop go through Meta as
the approved UTILITY template, with single-line fields and never a discount or
closing line (those make it marketing at ~7x the price); nothing changes while
META_SIGNUP_ENABLED is off; replies reach the same silent capture as Baileys,
only for that shop's customers, once each; delivery receipts move forward only.
"""
import asyncio
import hashlib
import hmac
import json
import sys
from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

sys.modules.setdefault("weasyprint", MagicMock())

from fastapi.testclient import TestClient

from app.config import settings
from app.jobs import bill_notice_sweep as sweep
from app.main import app
from app.routers import webhooks
from app.services import batches, cloud_api, whatsapp
from test_bill_notice_sweep import DB as SweepDB, _tables, _wire
from test_cash_reminder import _send as reminder_send

client = TestClient(app)
BIZ = "11111111-2222-3333-4444-555555555555"
PHONE_ID = "106540352242922"
ACCOUNT = {"waba_id": "102290129340398", "phone_number_id": PHONE_ID, "status": "connected"}


@pytest.fixture(autouse=True)
def cloud_on(monkeypatch):
    for k, v in {"meta_signup_enabled": True, "meta_app_secret": "s3cret",
                 "meta_system_user_token": "SYSTEM-TOKEN"}.items():
        monkeypatch.setattr(settings, k, v)


class _Resp:
    def __init__(self, status=200, body=None, content=b""):
        self.status_code, self._body, self.content = status, body or {}, content

    def json(self):
        return self._body


class FakeHTTP:
    def __init__(self, resp=None):
        self.calls, self.resp = [], resp or _Resp(200, {"messages": [{"id": "wamid.ABC"}]})

    async def post(self, url, **kw):
        self.calls.append((url, kw))
        return self.resp


# ── fields ─────────────────────────────────────────────────────────────────
def test_fields_are_single_line_and_never_empty():
    out = cloud_api.clean("Dear\nRamesh\t ji      ok")
    assert "\n" not in out and "\t" not in out and "    " not in out
    assert cloud_api.clean("") == "-" and cloud_api.clean(None) == "-"


def test_reminder_fields():
    today = date(2026, 11, 5)
    one = [{"invoice_number": "4021", "invoice_date": "2026-10-24"}]
    two = one + [{"invoice_number": "3990", "invoice_date": "2026-09-26"}]
    p = cloud_api.reminder_params("Ramesh", "Gupta Electricals", "₹18,400", one, "Pay online: x", today)
    assert p == ["Ramesh", "Gupta Electricals", "₹18,400", "invoice 4021 (12 days overdue)",
                 "Pay online: x"]
    assert cloud_api.reminder_params("R", "G", "₹1", two, "x", today)[3] == \
        "2 invoices, the oldest 40 days overdue"
    not_due = [dict(one[0], due_date="2026-11-20")]
    assert cloud_api.reminder_params("R", "G", "₹1", not_due, "x", today)[3] == "invoice 4021 (due 20 Nov)"


def test_pay_line_follows_the_collection_method():
    bank = {"no": "1234", "ifsc": "HDFC0001", "bank": "HDFC Bank", "name": "Acme"}
    assert "cash" in cloud_api.pay_line({"primary": "cash"}, "https://x").lower()
    assert cloud_api.pay_line({"primary": "bank", "bank": bank}, None) == \
        "Pay by bank transfer: A/c 1234, IFSC HDFC0001, HDFC Bank."
    assert cloud_api.pay_line({"primary": "upi"}, "https://p/1").endswith("https://p/1")
    assert cloud_api.pay_line({"primary": "upi"}, None)


# ── sending ────────────────────────────────────────────────────────────────
def test_template_send_uses_asvas_token_and_the_shops_number():
    http = FakeHTTP()
    wamid, why = asyncio.run(cloud_api.send(ACCOUNT, "+91 98123 45678",
                                            (cloud_api.REMINDER, ["A\nB", "x", "y", "z", "w"]), http=http))
    assert (wamid, why) == ("wamid.ABC", None)
    url, kw = http.calls[0]
    assert url.endswith(f"/{PHONE_ID}/messages")
    assert kw["headers"]["Authorization"] == "Bearer SYSTEM-TOKEN"
    body = kw["json"]
    assert body["to"] == "919812345678" and body["type"] == "template"
    assert body["template"]["name"] == "asva_payment_reminder"
    assert body["template"]["components"][0]["parameters"][0]["text"] == "A B"


def test_plain_text_only_without_a_template_and_errors_are_named():
    http = FakeHTTP()
    asyncio.run(cloud_api.send(ACCOUNT, "919812345678", None, text="Thanks, noted", http=http))
    assert http.calls[0][1]["json"]["type"] == "text"
    assert asyncio.run(cloud_api.send(ACCOUNT, "9198", None, http=http)) == (None, "needs_template")
    assert asyncio.run(cloud_api.send(ACCOUNT, "9198", ("made_up", []), http=http)) == \
        (None, "unknown_template")
    bad = FakeHTTP(_Resp(400, {"error": {"code": 132001, "message": "Template name does not exist"}}))
    assert asyncio.run(cloud_api.send(ACCOUNT, "9198", (cloud_api.NEW_BILL, []), http=bad)) == \
        (None, "template_not_approved")


def test_templates_are_submitted_as_utility():
    http = FakeHTTP(_Resp(200, {"id": "1"}))
    out = asyncio.run(cloud_api.provision_templates(http, "102290129340398", "BUSINESS-TOKEN"))
    assert out == {cloud_api.REMINDER: "submitted", cloud_api.NEW_BILL: "submitted"}
    for url, kw in http.calls:
        assert url.endswith("/102290129340398/message_templates")
        assert kw["json"]["category"] == "UTILITY"
        text = kw["json"]["components"][0]["text"].lower()
        assert "discount" not in text and "offer" not in text


# ── the send path ──────────────────────────────────────────────────────────
class SendDB:
    def __init__(self):
        self.inserts = []

    def rpc(self, *a):
        return MagicMock(execute=lambda: MagicMock(data={"allowed": True, "count": 1, "source": "plan"}))

    def table(self, name):
        db = self

        class Q:
            def select(self, *a, **k): return self
            def eq(self, *a): return self
            def limit(self, *a): return self
            def insert(self, row):
                db.inserts.append((name, row)); return self
            def execute(self):
                return MagicMock(data=[{"id": "m1"}] if name == "messages" else [])
        return Q()


def _send_message(db, **kw):
    with patch.object(whatsapp, "require_db", return_value=db):
        return asyncio.run(whatsapp.send_message(
            business_id=BIZ, to_number="919812345678", message_text="Reminder text",
            channel="shop", **kw))


def test_connected_shop_sends_through_meta_not_the_outbox(monkeypatch):
    monkeypatch.setattr(settings, "send_via_outbox", True)
    db = SendDB()
    send = AsyncMock(return_value=("wamid.ABC", None))
    with patch.object(cloud_api, "account_for", return_value=ACCOUNT), \
         patch.object(cloud_api, "send", send):
        out = _send_message(db, cloud_template=(cloud_api.REMINDER, ["a"] * 5))
    assert out["sent"] and out["message_id"] == "wamid.ABC"
    assert send.await_args.args[2] == (cloud_api.REMINDER, ["a"] * 5)
    assert not any(t == "wa_outbox" for t, _ in db.inserts)
    row = [r for t, r in db.inserts if t == "messages"][0]
    assert row["aisensy_message_id"] == "wamid.ABC" and row["template_name"] == "asva_payment_reminder"


def test_nothing_changes_while_switched_off(monkeypatch):
    monkeypatch.setattr(settings, "meta_signup_enabled", False)
    monkeypatch.setattr(settings, "send_via_outbox", True)
    db = SendDB()
    with patch.object(cloud_api, "account_for", side_effect=AssertionError("must not be asked")):
        out = _send_message(db, cloud_template=(cloud_api.REMINDER, ["a"] * 5))
    assert out["queued"] and any(t == "wa_outbox" for t, _ in db.inserts)


def test_reminder_template_never_carries_the_discount_or_closing_line(monkeypatch):
    monkeypatch.setattr(batches, "resolve_batch", lambda biz, i: {
        "lang": "english", "upi": "", "hour": 11, "disc": 2, "line": "Diwali offer: 5% off!"})
    cap = reminder_send(monkeypatch, "")
    name, fields = cap["cloud_template"]
    assert name == cloud_api.REMINDER and len(fields) == 5
    assert "offer" in cap["message_text"].lower()          # the Baileys text keeps it
    joined = " ".join(fields).lower()
    assert "offer" not in joined and "%" not in joined and "/pay/" in fields[4]
    assert all("\n" not in f for f in fields)


def test_bill_notice_passes_the_bill_template(monkeypatch):
    sent = _wire(monkeypatch, {"queued": True, "db_id": "m9"})
    asyncio.run(sweep._send_group(SweepDB(_tables()), "b1", "c1"))
    name, fields = sent[0]["cloud_template"]
    assert name == cloud_api.NEW_BILL
    assert fields[2] == "bill INV-71 for ₹12,500" and fields[3] == "₹48,250"
    assert fields[4].endswith("https://app.tryasva.com/pay/x")


# ── incoming ───────────────────────────────────────────────────────────────
def test_parse_webhook():
    body = {"entry": [{"changes": [
        {"field": "messages", "value": {"metadata": {"phone_number_id": PHONE_ID},
         "messages": [
             {"from": "919812345678", "id": "w1", "type": "text", "text": {"body": "PAID"}},
             {"from": "919812345678", "id": "w2", "type": "image",
              "image": {"id": "MEDIA1", "mime_type": "image/jpeg", "caption": "done"}},
             {"from": "919812345678", "id": "w3", "type": "reaction", "reaction": {}}],
         "statuses": [{"id": "wamid.ABC", "status": "read"}]}},
        {"field": "smb_message_echoes", "value": {"messages": [{"id": "own", "type": "text"}]}}]}]}
    inbound, statuses = cloud_api.parse_webhook(body)
    assert [m["id"] for m in inbound] == ["w1", "w2"]
    assert inbound[0]["text"] == "PAID" and inbound[1]["media_id"] == "MEDIA1"
    assert statuses == [{"id": "wamid.ABC", "status": "read"}]


class HookDB:
    """wa_cloud_accounts + messages, recording inserts and updates."""

    def __init__(self, seen=()):
        self.seen, self.inserts, self.updates = set(seen), [], []

    def table(self, name):
        db = self

        class Q:
            def __init__(self): self.f, self.patch, self.row = {}, None, None
            def select(self, *a, **k): return self
            def limit(self, *a): return self
            def eq(self, col, val): self.f[col] = val; return self
            def in_(self, col, vals): self.f[col] = tuple(vals); return self
            def insert(self, row): self.row = row; return self
            def update(self, patch): self.patch = patch; return self

            def execute(self):
                if self.row is not None:
                    db.inserts.append((name, self.row))
                    return MagicMock(data=[{"id": "r1"}])
                if self.patch is not None:
                    db.updates.append((name, self.patch, dict(self.f)))
                    return MagicMock(data=[])
                if name == "wa_cloud_accounts":
                    ok = self.f.get("phone_number_id") == PHONE_ID
                    return MagicMock(data=[{"business_id": BIZ}] if ok else [])
                if name == "messages":
                    hit = self.f.get("aisensy_message_id") in db.seen
                    return MagicMock(data=[{"id": "x"}] if hit else [])
                return MagicMock(data=[])
        return Q()


def _post(body: dict):
    raw = json.dumps(body).encode()
    sig = "sha256=" + hmac.new(b"s3cret", raw, hashlib.sha256).hexdigest()
    return client.post("/webhooks/meta", content=raw, headers={"x-hub-signature-256": sig})


def _msg(mid="w1", pnid=PHONE_ID, text="PAID"):
    return {"entry": [{"changes": [{"field": "messages", "value": {
        "metadata": {"phone_number_id": pnid},
        "messages": [{"from": "919812345678", "id": mid, "type": "text", "text": {"body": text}}]}}]}]}


def test_reply_reaches_silent_capture_for_that_shop_once():
    db, handle = HookDB(), AsyncMock(return_value="")
    with patch.object(webhooks, "require_db", return_value=db), patch.object(webhooks.bot, "handle", handle):
        assert _post(_msg()).status_code == 200
        db.seen.add("w1")
        _post(_msg())                                              # Meta redelivers
        _post(_msg(mid="w9", pnid="999999999"))                    # a number we don't serve
    assert handle.await_count == 1
    assert handle.await_args.kwargs == {"media_b64": None, "media_type": "image/jpeg",
                                        "channel": "shop", "business_id": BIZ}
    (table, row), = db.inserts
    assert row["aisensy_message_id"] == "w1" and row["business_id"] == BIZ


def test_switched_off_webhook_only_logs():
    with patch.object(settings, "meta_signup_enabled", False), \
         patch.object(webhooks, "require_db", side_effect=AssertionError("no db")), \
         patch.object(webhooks.bot, "handle", AsyncMock()) as handle:
        assert _post(_msg()).status_code == 200
    handle.assert_not_awaited()


def test_delivery_receipts_only_move_forward():
    db = HookDB()
    for s in ("sent", "delivered", "read", "failed"):
        cloud_api.apply_status(db, {"id": "wamid.ABC", "status": s})
    assert [u[1]["delivery_status"] for u in db.updates] == ["delivered", "read", "failed"]
    assert db.updates[0][2]["delivery_status"] == ("queued", "sent")      # never over 'read'
    assert "delivery_status" not in db.updates[1][2]
