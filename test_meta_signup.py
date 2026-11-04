"""Meta Embedded Signup v4 (app/services/meta_signup.py, app/routers/wa_connect.py).

What must hold: the owner's link is signed and expires; the shop's business token
is never stored; a WhatsApp Business app number (coexistence) is not re-registered;
bad input from the browser never reaches Meta; Meta webhooks need a valid
signature; and the whole flow stays off until the Cloud API transport exists.
"""
import asyncio
import hashlib
import hmac
import json
import sys
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

sys.modules.setdefault("weasyprint", MagicMock())

from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.services import meta_signup

client = TestClient(app)
BIZ = "11111111-2222-3333-4444-555555555555"
WABA, PHONE = "102290129340398", "106540352242922"


@pytest.fixture(autouse=True)
def meta_settings(monkeypatch):
    for k, v in {"meta_app_id": "123", "meta_app_secret": "s3cret", "meta_config_id": "987",
                 "meta_system_user_id": "555", "supabase_service_key": "k",
                 "meta_signup_enabled": True}.items():
        monkeypatch.setattr(settings, k, v)


class _Resp:
    def __init__(self, status=200, body=None):
        self.status_code, self._body = status, body or {}

    def json(self):
        return self._body


class FakeHTTP:
    def __init__(self, token_status=200):
        self.calls, self.token_status = [], token_status

    async def get(self, url, params=None, **kw):
        self.calls.append(("GET", url, params, kw))
        if self.token_status != 200:
            return _Resp(400, {"error": {"message": "This authorization code has expired."}})
        return _Resp(200, {"access_token": "BUSINESS-TOKEN"})

    async def post(self, url, **kw):
        self.calls.append(("POST", url, kw.get("params"), kw))
        return _Resp(200, {"success": True})


class FakeDB:
    def __init__(self):
        self.rows = []

    def table(self, name):
        db = self

        class _T:
            def upsert(self, row, on_conflict=None):
                db.rows.append((name, row, on_conflict))
                return self

            def execute(self):
                return MagicMock(data=[])
        return _T()


def run(coro):
    return asyncio.run(coro)


# ── the signed link ───────────────────────────────────────────────────────
def test_link_round_trips_and_rejects_tampering_and_expiry():
    tok = meta_signup.connect_token(BIZ)
    assert meta_signup.parse_connect_token(tok) == BIZ
    # flip a real byte (the last base64 char only carries padding bits)
    raw = bytearray(meta_signup.base64.urlsafe_b64decode(tok + "=" * (-len(tok) % 4)))
    for i in (0, 17, 25):
        forged = bytearray(raw)
        forged[i] ^= 0x01
        assert meta_signup.parse_connect_token(meta_signup._b64u(bytes(forged))) is None
    old = meta_signup.connect_token(BIZ, hours=1, now=1_000_000)
    assert meta_signup.parse_connect_token(old, now=1_000_000 + 2 * 3600) is None
    assert meta_signup.parse_connect_token("garbage") is None


# ── the server half ──────────────────────────────────────────────────────
def test_coexistence_signup_skips_register_and_never_stores_the_token():
    http, db = FakeHTTP(), FakeDB()
    out = run(meta_signup.complete_signup(db, BIZ, code="CODE", waba_id=WABA, phone_number_id=PHONE,
                                          event=meta_signup.COEXISTENCE, http=http))
    assert out["ok"] and out["coexistence"] is True and out["registered"] is False
    assert set(out["templates"].values()) == {"submitted"}       # both sent for review
    urls = [c[1] for c in http.calls]
    assert urls[0].endswith("/oauth/access_token")
    assert any(u.endswith(f"/{WABA}/subscribed_apps") for u in urls)
    assert any(u.endswith(f"/{WABA}/assigned_users") for u in urls)
    assert not any(u.endswith("/register") for u in urls)
    (_, row, conflict), = db.rows
    assert conflict == "business_id" and row["coexistence"] is True and row["two_step_pin"] is None
    assert "BUSINESS-TOKEN" not in json.dumps(row)


def test_new_number_is_registered_with_a_six_digit_pin():
    http, db = FakeHTTP(), FakeDB()
    run(meta_signup.complete_signup(db, BIZ, code="CODE", waba_id=WABA, phone_number_id=PHONE,
                                    event=meta_signup.NEW_NUMBER, http=http))
    reg = [c for c in http.calls if c[1].endswith(f"/{PHONE}/register")]
    assert len(reg) == 1
    pin = reg[0][3]["json"]["pin"]
    assert len(pin) == 6 and pin.isdigit() and db.rows[0][1]["two_step_pin"] == pin


@pytest.mark.parametrize("kw", [
    dict(event="FINISH_ONLY_WABA"),                         # no phone number
    dict(waba_id="not-an-id"),                              # junk from the browser
    dict(phone_number_id="12; DROP TABLE"),
    dict(code=""),
])
def test_bad_input_never_reaches_meta(kw):
    http, db = FakeHTTP(), FakeDB()
    args = dict(code="CODE", waba_id=WABA, phone_number_id=PHONE, event=meta_signup.COEXISTENCE) | kw
    with pytest.raises(meta_signup.SignupError):
        run(meta_signup.complete_signup(db, BIZ, http=http, **args))
    assert http.calls == [] and db.rows == []


def test_expired_code_fails_cleanly_and_stores_nothing():
    http, db = FakeHTTP(token_status=400), FakeDB()
    with pytest.raises(meta_signup.SignupError, match="30 seconds"):
        run(meta_signup.complete_signup(db, BIZ, code="OLD", waba_id=WABA, phone_number_id=PHONE,
                                        event=meta_signup.COEXISTENCE, http=http))
    assert db.rows == []


# ── the page and endpoints ───────────────────────────────────────────────
def test_page_stays_off_until_enabled(monkeypatch):
    monkeypatch.setattr(settings, "meta_signup_enabled", False)
    r = client.get(f"/connect/whatsapp/{meta_signup.connect_token(BIZ)}")
    assert r.status_code == 200 and "not switched on yet" in r.text and "sdk.js" not in r.text
    r = client.post(f"/connect/whatsapp/{meta_signup.connect_token(BIZ)}/complete", json={})
    assert r.status_code == 403


def test_page_launches_embedded_signup_with_coexistence():
    with patch("app.routers.wa_connect.get_client", return_value=None):
        r = client.get(f"/connect/whatsapp/{meta_signup.connect_token(BIZ)}")
    assert r.status_code == 200
    assert "whatsapp_business_app_onboarding" in r.text and '"configId": "987"' in r.text
    assert "connect.facebook.net" in r.text and "WA_EMBEDDED_SIGNUP" in r.text


def test_expired_link_page():
    r = client.get("/connect/whatsapp/garbage")
    assert "expired" in r.text


def test_complete_endpoint_passes_ids_through():
    done = AsyncMock(return_value={"ok": True, "coexistence": True, "registered": False})
    with patch("app.routers.wa_connect.get_client", return_value=FakeDB()), \
         patch.object(meta_signup, "complete_signup", done):
        r = client.post(f"/connect/whatsapp/{meta_signup.connect_token(BIZ)}/complete",
                        json={"code": "C", "waba_id": WABA, "phone_number_id": PHONE,
                              "event": meta_signup.COEXISTENCE})
    assert r.json()["ok"] is True
    kw = done.await_args.kwargs
    assert done.await_args.args[1] == BIZ and kw["waba_id"] == WABA and kw["code"] == "C"


def test_link_endpoint_is_operator_only(monkeypatch):
    monkeypatch.setattr(settings, "admin_api_key", "opskey")
    assert client.get(f"/connect/whatsapp-link?business_id={BIZ}").status_code == 403
    r = client.get(f"/connect/whatsapp-link?business_id={BIZ}&key=opskey")
    assert r.json()["ok"] and "/connect/whatsapp/" in r.json()["url"]


# ── Meta webhooks ────────────────────────────────────────────────────────
def test_meta_webhook_requires_a_valid_signature():
    body = json.dumps({"entry": [{"id": WABA, "changes": [
        {"field": "account_update", "value": {"event": "PARTNER_ADDED"}}]}]}).encode()
    sig = "sha256=" + hmac.new(b"s3cret", body, hashlib.sha256).hexdigest()
    assert client.post("/webhooks/meta", content=body,
                       headers={"x-hub-signature-256": "sha256=bad"}).status_code == 403
    assert client.post("/webhooks/meta", content=body).status_code == 403
    assert client.post("/webhooks/meta", content=body,
                       headers={"x-hub-signature-256": sig}).status_code == 200


def test_meta_webhook_handshake(monkeypatch):
    monkeypatch.setattr(settings, "webhook_verify_token", "vt")
    ok = client.get("/webhooks/meta", params={"hub.mode": "subscribe", "hub.verify_token": "vt",
                                             "hub.challenge": "42"})
    assert ok.status_code == 200 and ok.text == "42"
    bad = client.get("/webhooks/meta", params={"hub.mode": "subscribe", "hub.verify_token": "no",
                                              "hub.challenge": "42"})
    assert bad.status_code == 403
