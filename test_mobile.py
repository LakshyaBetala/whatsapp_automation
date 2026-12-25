"""Read-only mobile companion (app/routers/mobile.py).

The whole promise of the phone app is "you cannot change anything from here", so
the first test proves that structurally: every route is GET. The rest check auth,
the who-to-chase logic (excluded out, promised paused), and the party view.
"""
import sys
from unittest.mock import MagicMock

import pytest

sys.modules.setdefault("weasyprint", MagicMock())

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.routers import mobile
from app.services import promises


# ── a tiny fake Supabase ────────────────────────────────────────────────────
class _Q:
    def __init__(self, rows):
        self.rows = rows
        self._filters = []

    def select(self, *a, **k): return self
    def eq(self, f, v): self._filters.append((f, "eq", v)); return self
    def in_(self, f, v): self._filters.append((f, "in", list(v))); return self
    def is_(self, f, v): self._filters.append((f, "is", v)); return self
    def gte(self, f, v): self._filters.append((f, "gte", v)); return self
    def update(self, patch): self._patch = patch; return self
    def order(self, *a, **k): return self
    def limit(self, n): self._n = n; return self

    def _match(self, r):
        for f, op, v in self._filters:
            if op == "eq" and r.get(f) != v:
                return False
            if op == "in" and r.get(f) not in v:
                return False
            # .is_(col, "null") must match a row that simply has no such key,
            # which is how every fixture here stores "not archived".
            if op == "is" and str(v) == "null" and r.get(f) is not None:
                return False
            if op == "gte" and str(r.get(f)) < str(v):
                return False
        return True

    def execute(self):
        out = [dict(r) for r in self.rows if self._match(r)]
        n = getattr(self, "_n", None)
        if n is not None:
            out = out[:n]
        return type("R", (), {"data": out})()


class FakeDB:
    def __init__(self, tables):
        self.tables = tables

    def table(self, name):
        return _Q(self.tables.get(name, []))


BIZ = {"id": "biz1", "business_name": "RISHAB TRADING", "agent_token": "tok-good",
       "last_tally_sync_at": None}


def _db(clients, bills):
    return FakeDB({"businesses": [BIZ], "clients": clients, "bills": bills})


@pytest.fixture(autouse=True)
def _no_holds(monkeypatch):
    # default: nobody is on a promise hold (tests opt in)
    monkeypatch.setattr(promises, "held_now", lambda db, bids: {})
    monkeypatch.setattr(promises, "find_open", lambda db, bid, cid: None)


# ── the read-only guarantee ─────────────────────────────────────────────────
# The phone app is read-only EXCEPT two owner actions the owner explicitly
# triggers that reuse the desktop endpoints, so the phone can never do
# something the Command Center cannot and business_id scoping lives in one
# place. Adding a route here is a deliberate act: anything not listed fails
# the test below, which is the point.
_MOBILE_WRITE_ALLOWED = {
    "/m/api/remind", "/m/api/record-payment", "/m/api/reminders",
    "/m/api/exclude", "/m/api/terms", "/m/api/number", "/m/api/email", "/m/api/release",
    "/m/api/pick", "/m/api/bill", "/m/api/letter", "/m/api/letter/send",
    "/m/api/pending/confirm", "/m/api/pending/cancel", "/m/api/signal/dismiss",
    # The voice agent typed a claimed payment into Tally's own Receipt screen: mark it posted, never post again.
    "/m/api/pending/booked", "/m/api/voice/ai", "/m/api/voice/log", "/m/api/voice/memory",
    "/m/api/voice/part", "/m/api/voice/bill", "/m/api/voice/heard",
    # The voice agent's "bhej do": send a synced Tally bill to its customer now (the owner said yes first).
    "/m/api/bill/send",
    "/m/api/hold", "/m/api/photo-bill", "/m/api/photo-bill/save",
    "/m/api/party",
    # Order Desk: the owner approves or rejects a customer's order, and uploads
    # the item list for shops whose items are not in Tally.
    "/m/api/order/confirm", "/m/api/order/reject", "/m/api/items/upload",
    "/m/api/order/practice", "/m/api/order/done",
    # Order Desk answering customers: the owner's switch, the shop's saved
    # answers, and his reply to a question ASVA could not answer.
    "/m/api/desk/replies", "/m/api/kb/save", "/m/api/question/answer",
    # Billing from the phone: the owner types a counter customer's items (a
    # drafted order, nothing sent), and previews the bill (POST for its body;
    # it saves nothing). The bill itself goes through /m/api/order/confirm.
    "/m/api/quickbill", "/m/api/bill/preview",
    # Linking the shop's WhatsApp from the phone: start its server session, get the link-by-number code.
    "/m/api/wa/start", "/m/api/wa/code",
    # A setup code for the shop's Tally computer (Tally Voice's installer).
    "/m/api/setup-code",
    # Trading the one-time code from the WhatsApp link (or typed) for this phone's session.
    "/m/api/login",
    # Recovery (25 Dec): the owner's switch for fixed answers to payment replies, and alerts on this phone.
    # push/next only reads: the phone's worker sends its own push address and gets the text to show.
    "/m/api/payment-replies", "/m/api/remind-time", "/m/api/called", "/m/api/note", "/m/api/push/on", "/m/api/push/off", "/m/api/push/next",
}


def test_only_allowed_routes_write():
    for route in mobile.router.routes:
        methods = getattr(route, "methods", set()) or set()
        writes = methods & {"POST", "PUT", "PATCH", "DELETE"}
        if writes:
            assert route.path in _MOBILE_WRITE_ALLOWED, \
                f"{route.path} exposes {writes} - not an allowed mobile action"
            assert methods <= {"POST"}, f"{route.path} must be POST-only"


# ── auth ────────────────────────────────────────────────────────────────────
def test_summary_rejects_missing_token(monkeypatch):
    monkeypatch.setattr(mobile, "require_db", lambda: _db([], []))
    with pytest.raises(HTTPException) as e:
        mobile._biz("")
    assert e.value.status_code == 401


def test_summary_rejects_wrong_token(monkeypatch):
    monkeypatch.setattr(mobile, "require_db", lambda: _db([], []))
    with pytest.raises(HTTPException) as e:
        mobile._biz("tok-wrong")
    assert e.value.status_code == 401


def test_good_token_resolves_business(monkeypatch):
    monkeypatch.setattr(mobile, "require_db", lambda: _db([], []))
    assert mobile._biz("tok-good")["id"] == "biz1"


def test_action_endpoints_reject_bad_token(monkeypatch):
    import asyncio
    monkeypatch.setattr(mobile, "require_db", lambda: _db([], []))
    with pytest.raises(HTTPException) as e:
        asyncio.run(mobile.api_remind(mobile._MRemind(token="nope", party="X")))
    assert e.value.status_code == 401
    with pytest.raises(HTTPException) as e:
        asyncio.run(mobile.api_record_payment(
            mobile._MPay(token="nope", client_id="c1", amount=100)))
    assert e.value.status_code == 401


# ── who to chase ────────────────────────────────────────────────────────────
def _clients():
    return [
        {"id": "c1", "business_id": "biz1", "name": "Ramesh", "excluded": False},
        {"id": "c2", "business_id": "biz1", "name": "Suresh", "excluded": False},
        {"id": "c3", "business_id": "biz1", "name": "Excluded Co", "excluded": True},
        {"id": "c4", "business_id": "biz1", "name": "No dues", "excluded": False},
    ]


def _bills():
    return [
        {"client_id": "c1", "business_id": "biz1", "outstanding": 5000, "due_date": "2000-01-01", "status": "overdue"},
        {"client_id": "c2", "business_id": "biz1", "outstanding": 3000, "due_date": "2000-01-01", "status": "pending"},
        {"client_id": "c3", "business_id": "biz1", "outstanding": 9000, "due_date": "2000-01-01", "status": "overdue"},
        {"client_id": "c4", "business_id": "biz1", "outstanding": 0, "due_date": "2000-01-01", "status": "pending"},
    ]


def test_summary_totals_and_excludes_the_excluded_party():
    d = mobile._build_summary(_db(_clients(), _bills()), BIZ)
    assert d["parties_owing"] == 2                    # c1 + c2 (c3 excluded, c4 zero)
    assert d["total_outstanding"] == "8,000"         # 5000 + 3000, not c3's 9000
    names = [p["name"] for p in d["chase"]]
    assert "Excluded Co" not in names and "No dues" not in names
    assert names == ["Ramesh", "Suresh"]             # most overdue/biggest first


def test_a_promised_party_is_counted_and_flagged_paused_but_sorted_last(monkeypatch):
    # The list now carries EVERY owing party (so the phone can search/open any of
    # them), but a paused/on-promise party is flagged and sorted after the active
    # ones - the default "who to chase" view hides paused parties client-side.
    monkeypatch.setattr(promises, "held_now", lambda db, bids: {"biz1": {"c1"}})
    d = mobile._build_summary(_db(_clients(), _bills()), BIZ)
    assert d["on_promise"] == 1
    by_name = {p["name"]: p for p in d["chase"]}
    assert by_name["Ramesh"]["paused"] is True and by_name["Suresh"]["paused"] is False
    # active party first, paused party last
    assert [p["name"] for p in d["chase"]] == ["Suresh", "Ramesh"]


# ── party detail ────────────────────────────────────────────────────────────
def test_party_detail_shows_open_bills_and_outstanding():
    db = FakeDB({"businesses": [BIZ],
                 "clients": [{"id": "c1", "business_id": "biz1", "name": "Ramesh", "excluded": False,
                              "reminders_enabled": True, "whatsapp_number": "919812345678"}],
                 "bills": [{"client_id": "c1", "business_id": "biz1", "invoice_number": "INV1", "outstanding": 5000,
                            "amount": 5000, "due_date": "2000-01-01", "invoice_date": "1999-12-01",
                            "status": "overdue"}]})
    d = mobile._build_party(db, BIZ, "c1")
    assert d["name"] == "Ramesh"
    assert d["outstanding"] == "5,000"
    assert len(d["open_bills"]) == 1 and d["open_bills"][0]["invoice"] == "INV1"
    assert d["promise"] is None


def test_party_detail_surfaces_the_promise(monkeypatch):
    monkeypatch.setattr(promises, "find_open", lambda db, bid, cid: {
        "kind": "promise", "promise_date": "2030-08-10", "hold_until": "2030-08-10T00:00:00Z",
        "raw_text": "10 tareek ko de dunga", "created_at": "2030-08-01T00:00:00Z"})
    db = FakeDB({"businesses": [BIZ],
                 "clients": [{"id": "c1", "business_id": "biz1", "name": "Ramesh", "reminders_enabled": True}],
                 "bills": []})
    d = mobile._build_party(db, BIZ, "c1")
    assert d["promise"]["said"] == "10 tareek ko de dunga"
    assert d["promise"]["promise_date"] == "2030-08-10"


def test_party_not_found_is_404():
    db = FakeDB({"businesses": [BIZ], "clients": [], "bills": []})
    with pytest.raises(HTTPException) as e:
        mobile._build_party(db, BIZ, "nope")
    assert e.value.status_code == 404


# ── end-to-end via a real HTTP client (the PWA shell + API served for real) ──
def _client(monkeypatch, db):
    monkeypatch.setattr(mobile, "require_db", lambda: db)
    app = FastAPI()
    app.include_router(mobile.router)
    return TestClient(app)


def test_pwa_shell_serves_installable_html(monkeypatch):
    c = _client(monkeypatch, _db([], []))
    r = c.get("/m")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    assert "ASVA" in r.text
    assert "/m/manifest.webmanifest" in r.text          # installable
    assert "serviceWorker" in r.text                    # registers the SW
    # Four destinations in a bottom bar, not a chat thread full of verbs.
    for tab in ("Today", "Recovery", "Bills", "Salesmen"):
        assert "'" + tab + "'" in r.text, tab + " tab missing from the bottom bar"
    # The screen that decides whether a shop keeps ASVA.
    assert "Who should ASVA chase?" in r.text
    assert "shop computer" in r.text                    # desktop still owns setup
    # A token arrives in the query string once and must not linger anywhere.
    assert "history.replaceState" in r.text
    assert r.headers.get("cache-control") == "no-store"
    assert r.headers.get("referrer-policy") == "no-referrer"
    assert r.headers.get("x-frame-options") == "DENY"


def test_pwa_manifest_is_valid(monkeypatch):
    c = _client(monkeypatch, _db([], []))
    r = c.get("/m/manifest.webmanifest")
    assert r.status_code == 200
    j = r.json()
    assert j["name"] == "ASVA" and j["display"] == "standalone" and j["start_url"] == "/m"


def test_pwa_service_worker_and_icon(monkeypatch):
    c = _client(monkeypatch, _db([], []))
    sw = c.get("/m/sw.js")
    assert sw.status_code == 200 and "caches" in sw.text
    ic = c.get("/m/icon.svg")
    assert ic.status_code == 200 and "svg" in ic.text.lower()


def test_api_end_to_end_auth_and_data(monkeypatch):
    monkeypatch.setattr(promises, "held_now", lambda db, bids: {})
    c = _client(monkeypatch, _db(_clients(), _bills()))
    assert c.get("/m/api/summary?token=nope").status_code == 401
    assert c.get("/m/api/summary").status_code == 401          # missing token
    r = c.get("/m/api/summary?token=tok-good")
    assert r.status_code == 200
    d = r.json()
    assert d["business_name"] == "RISHAB TRADING"
    assert d["parties_owing"] == 2 and d["total_outstanding"] == "8,000"
    assert [p["name"] for p in d["chase"]] == ["Ramesh", "Suresh"]


def test_qr_requires_valid_token(monkeypatch):
    c = _client(monkeypatch, _db([], []))
    assert c.get("/m/qr?token=nope").status_code == 401
    assert c.get("/m/qr").status_code == 401


def test_qr_returns_png_for_valid_token(monkeypatch):
    c = _client(monkeypatch, _db([], []))
    r = c.get("/m/qr?token=tok-good")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("image/png")
    assert r.content[:8] == b"\x89PNG\r\n\x1a\n"      # real PNG bytes


# ── the shell must actually run ─────────────────────────────────────────────
# The phone app is one inline <script>. A stray quote there is a white screen
# for every owner, and no Python test would notice, so the emitted JS is parsed
# by node the same way the desktop pages already are.
import re
import shutil
import subprocess
import tempfile

_NODE = shutil.which("node")


@pytest.mark.skipif(_NODE is None, reason="needs node to parse the emitted JS")
def test_phone_app_javascript_parses():
    from app.routers.mobile_ui import APP_HTML
    scripts = re.findall(r"<script>(.*?)</script>", APP_HTML, re.S)
    assert scripts, "the shell has no inline script"
    for i, js in enumerate(scripts):
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False,
                                         encoding="utf-8") as fh:
            fh.write(js)
            path = fh.name
        p = subprocess.run([_NODE, "--check", path], capture_output=True, text=True)
        assert p.returncode == 0, "script #%d does not parse:\n%s" % (i, p.stderr)


# Routes whose caller is the Tally Voice agent on the shop PC (voicedesk/asva.py), not a phone screen.
_CALLED_BY_VOICE_AGENT = {"/m/api/pending/booked", "/m/api/bill/send", "/m/api/voice/ai", "/m/api/voice/log",
                          "/m/api/voice/memory", "/m/api/voice/part", "/m/api/voice/bill", "/m/api/voice/heard",
                          "/m/api/login"}   # login: called with fetch() before there is a token, not post()


def test_every_write_action_has_a_screen_that_calls_it():
    """A POST route nobody can reach from the UI is dead weight, and a button
    that calls a route that does not exist is a dead button. Keep them paired."""
    from app.routers.mobile_ui import APP_HTML
    for path in _MOBILE_WRITE_ALLOWED - _CALLED_BY_VOICE_AGENT - {"/m/api/push/next"}:      # that one is the service worker's
        # the full path after the prefix: "letter" and "letter/send" are two
        # different screens and the last segment alone would conflate them
        name = path.split("/m/api/", 1)[1]
        assert "post('" + name + "'" in APP_HTML, \
            "no screen calls " + path


def test_the_shell_never_hardcodes_a_token():
    """The page is identical for every shop; the token only ever arrives from
    localStorage or the query string the page immediately scrubs."""
    from app.routers.mobile_ui import APP_HTML
    assert "asva_m_token" in APP_HTML
    assert "history.replaceState" in APP_HTML


def test_the_bot_link_signs_in_once_and_never_carries_the_token(monkeypatch):
    """A bare /m link lands the owner on a sign-in asking for a code he has
    never seen, so the link must sign him in; but a chat is forwarded and backed
    up, so it carries a one-time login code, never the shop's token."""
    from app.services import bot, pairing
    monkeypatch.setattr(bot, "require_db", lambda: FakeDB({"businesses": [BIZ]}))
    monkeypatch.setattr(pairing, "mint", lambda db, bid, **k: {"code": "K7QM3XPA"})
    for s in (bot._app_link("tok-good"), bot._app_moved_reply("english", "tok-good"),
              bot._with_app_link("open {app} now", "tok-good")):
        assert "?login=K7QM3XPA" in s and "tok-good" not in s
    # no token known, or an unknown one: still a usable link, just not a one-tap one
    assert bot._app_link("").endswith("/m") and bot._app_link("nope").endswith("/m")


def test_login_code_is_spent_once(monkeypatch):
    from app.services import pairing
    c = _client(monkeypatch, FakeDB({"businesses": [BIZ]}))
    used = []

    def redeem(db, code):
        if used:
            raise pairing.PairingError("This code was already used. Ask for a fresh one.")
        used.append(code)
        return {"agent_token": "tok-good", "business_name": "RISHAB TRADING"}
    monkeypatch.setattr(pairing, "redeem", redeem)
    assert c.post("/m/api/login", json={"code": "K7QM-3XPA"}).json()["token"] == "tok-good"
    r = c.post("/m/api/login", json={"code": "K7QM-3XPA"})
    assert r.status_code == 400 and "already used" in r.json()["detail"]


def test_the_home_screen_icon_is_the_real_mark():
    """It was a hand-drawn green chevron, which is what every owner who
    installed ASVA would have had sitting on their home screen."""
    from app.routers.mobile_ui import APP_HTML
    assert "/logo.png" in APP_HTML
    assert "M50 24 L72 74" not in APP_HTML        # the old drawn path is gone


def test_the_phone_says_when_whatsapp_is_down():
    """A shop can show a crore outstanding and a tidy chase list while nothing
    has left the building for a week."""
    from app.routers.mobile_ui import APP_HTML
    assert "Your WhatsApp is not connected" in APP_HTML
    assert "waPill" in APP_HTML and "waWord" in APP_HTML


# ── chat/phone parity ───────────────────────────────────────────────────────
# The rule the product now follows: the phone can do everything the chat could,
# the chat keeps alerts and the morning/evening messages, and settings stay on
# the desktop exe. Each row below is a thing the owner used to type at the bot.
CHAT_CAPABILITIES = {
    "LIST":       "/m/api/summary",          # who owes you
    "CHECK":      "/m/api/party",            # one party
    "REMIND":     "/m/api/remind",
    "STOP":       "/m/api/reminders",
    "START":      "/m/api/reminders",
    "TERMS":      "/m/api/terms",
    "EXCLUDE":    "/m/api/exclude",
    "INCLUDE":    "/m/api/exclude",
    "CHASE":      "/m/api/release",
    "PROMISES":   "/m/api/money",
    "RECOVERED":  "/m/api/money",
    "CASH":       "/m/api/money",
    "DIGEST":     "/m/api/today",
    "SENT":       "/m/api/today",
    "HOLD":       "/m/api/hold",
    "PAID":       "/m/api/record-payment",
    "BILL":       "/m/api/bill",
    "PHOTO BILL": "/m/api/photo-bill",
    "LETTER":     "/m/api/letter",
    "SCORE":      "/m/api/party",
}


def test_every_chat_capability_exists_on_the_phone():
    paths = {getattr(r, "path", "") for r in mobile.router.routes}
    for verb, path in sorted(CHAT_CAPABILITIES.items()):
        assert path in paths, verb + " has no phone equivalent (" + path + ")"


def test_settings_stay_on_the_desktop():
    """UPI, language, tone, send hours and the WhatsApp connection are the
    desktop exe's job. The phone may SHOW health, never change these."""
    paths = {getattr(r, "path", "") for r in mobile.router.routes}
    for forbidden in ("/m/api/settings", "/m/api/accounts", "/m/api/batches",
                      "/m/api/upi", "/m/api/language", "/m/api/whatsapp"):
        assert forbidden not in paths, forbidden + " must live on the desktop"


def test_a_confirmed_payment_is_queued_not_claimed_as_posted():
    """The agent writes receipts into Tally when the shop PC is on. The phone
    must not tell the owner it is already in Tally, or he goes looking for a
    voucher that is not there yet."""
    from app.routers.mobile_ui import APP_HTML
    assert "posts when the shop computer is on" in APP_HTML
    assert "It will post into Tally" not in APP_HTML


def test_the_bill_photo_can_come_from_the_gallery():
    """Bill photos arrive on WhatsApp, which saves them to the gallery.
    capture="environment" would force the camera and hide exactly that."""
    from app.routers.mobile_ui import APP_HTML
    assert 'id="pbfile" accept="image/*"' in APP_HTML
    assert "capture=" not in APP_HTML


# ── a route existing is not the chat's answer being there ───────────────────
# The bot now answers SCORE and SENT with "that is in the app". These check the
# app actually carries what the chat used to send, not just that a route exists.
def test_a_held_party_says_why_it_is_held(monkeypatch):
    monkeypatch.setattr(promises, "held_now", lambda db, bids: {"biz1": {"c1"}})
    monkeypatch.setattr(promises, "open_for_business",
                        lambda db, bid: [{"client_id": "c1", "kind": "dispute"}])
    rows = {p["name"]: p for p in mobile._build_summary(_db(_clients(), _bills()), BIZ)["chase"]}
    assert rows["Ramesh"]["hold"] == "dispute"          # "bill galat hai" is not a promise
    assert rows["Suresh"]["hold"] == ""


def test_the_party_page_carries_the_score_and_the_pay_day():
    import datetime as dt
    first_week = [dt.date(2026, mo, d) for mo in (5, 6, 7, 8, 9, 10) for d in (2, 5)]
    db = FakeDB({"businesses": [BIZ],
                 "clients": [{"id": "c1", "business_id": "biz1", "name": "Ramesh", "reminders_enabled": True}],
                 "bills": [],
                 "tally_receipts": [{"business_id": "biz1", "client_id": "c1", "amount": 1000,
                                     "receipt_date": d.isoformat()} for d in first_week]})
    rec = mobile._record(db, BIZ["id"], {"id": "c1", "name": "Ramesh"}, dt.date(2026, 11, 6))
    assert rec["label"] == "Reliable payer" and any("payment" in r for r in rec["reasons"])
    assert rec["pays"] == "1st to 7th of the month"
    assert rec["pays_basis"] == "12 of their last 12 payment days"
    # and the page itself carries it
    assert "record" in mobile._build_party(db, BIZ, "c1")


def test_today_names_who_was_reminded(monkeypatch):
    from app.services import bot
    monkeypatch.setattr(bot, "sent_today",
                        lambda db, bid: ({"RAMESH TRADERS": 2, "Gupta Kirana": 1}, 4, 0))
    n, who = mobile._sent_today(None, "biz1")
    assert n == 3 and len(who) == 2 and "Gupta Kirana" in who


def test_a_photo_bill_number_is_checked_and_a_failed_save_says_so(monkeypatch):
    from app.services import bot
    seen = {}

    async def confirm(biz, **kw):
        seen["fix"] = kw.get("fix_name")
        return seen.get("reply", "Bill created.\n\nRamesh: Rs 500 (77)")

    monkeypatch.setattr(bot, "_confirm_photo_bill", confirm)
    c = _client(monkeypatch, _db([], []))
    body = {"token": "tok-good", "party_name": "Ramesh", "amount": 500}
    assert c.post("/m/api/photo-bill/save", json={**body, "phone": "12345"}).status_code == 400
    assert c.post("/m/api/photo-bill/save", json={**body, "phone": "98123 45678"}).json()["ok"]
    assert "full name" in seen["fix"]                   # app wording, not "send NAAM"
    seen["reply"] = 'More than one party matches "Ram": Ram Stores, Ramesh.\nType the full name.'
    r = c.post("/m/api/photo-bill/save", json=body)
    assert r.status_code == 400 and "More than one party" in r.json()["detail"]


def test_a_photo_bill_never_guesses_between_two_parties(monkeypatch):
    """"Ram" matched Ramesh Traders first and the bill went to Ramesh."""
    import asyncio
    from app.services import bot

    async def pending(bid):
        return {"id": "pb1", "party_name": "Ram", "amount": 500, "phone": None}

    clients = [{"id": "a", "business_id": "biz1", "name": "Ramesh Traders"},
               {"id": "b", "business_id": "biz1", "name": "Ram Stores"}]

    class Q(_Q):
        def ilike(self, f, v): return self

    class DB(FakeDB):
        def table(self, name):
            if name != "clients":
                raise AssertionError("nothing may be written: " + name)
            return Q(clients)

    monkeypatch.setattr(bot, "_latest_pending_photo_bill", pending)
    monkeypatch.setattr(bot, "require_db", lambda: DB({}))
    msg = asyncio.run(bot._confirm_photo_bill({"id": "biz1", "plan": "starter"}))
    assert msg.startswith('More than one party matches "Ram"') and "NAAM" in msg


# ── a claimed payment the voice agent booked in Tally's own screen ──────────
def test_pending_booked_marks_posted_and_never_queues_a_post(monkeypatch):
    from app.services import receipts_queue as rq
    rows = [{"id": "r1", "business_id": "biz1", "status": "pending", "amount": 5000},
            {"id": "r2", "business_id": "biz1", "status": "confirmed", "amount": 900},
            {"id": "r3", "business_id": "other", "status": "pending", "amount": 1}]
    db = FakeDB({"businesses": [BIZ], "pending_receipts": rows})
    marked, confirmed = [], []
    monkeypatch.setattr(rq, "mark", lambda db, pid, st, **k: marked.append((pid, st, k.get("voucher_id"))) or True)
    monkeypatch.setattr(rq, "confirm", lambda *a, **k: confirmed.append(a))
    c = _client(monkeypatch, db)
    r = c.post("/m/api/pending/booked", json={"token": "tok-good", "id": "r1", "voucher_number": "7"})
    assert r.status_code == 200 and r.json()["ok"] and marked == [("r1", "posted", "7")]
    r = c.post("/m/api/pending/booked", json={"token": "tok-good", "id": "r2"})
    assert r.status_code == 200 and not r.json()["ok"] and len(marked) == 1      # already on its way: untouched
    assert c.post("/m/api/pending/booked", json={"token": "tok-good", "id": "r3"}).status_code == 404  # another shop
    assert c.post("/m/api/pending/booked", json={"token": "bad", "id": "r1"}).status_code == 401
    assert confirmed == []


# ── "bhej do" from the voice agent: queue the bill's notice for now ─────────
class _RecDB(FakeDB):
    """FakeDB that records inserts and updates (the plain one only reads)."""
    def __init__(self, tables):
        super().__init__(tables)
        self.inserts, self.updates = [], []

    def table(self, name):
        q = _Q(self.tables.get(name, []))
        rec = self
        q.insert = lambda row: (rec.inserts.append((name, row)), q)[1]
        upd = q.update
        q.update = lambda patch: (rec.updates.append((name, patch)), upd(patch))[1]
        return q


def test_bill_send_queues_now_and_never_sends_itself(monkeypatch):
    db = _RecDB({"businesses": [BIZ],
                 "bills": [{"id": "b5", "business_id": "biz1", "client_id": "c1", "tally_voucher_number": "5",
                            "invoice_number": "5", "amount": 1064},
                           {"id": "x9", "business_id": "other", "client_id": "c9", "tally_voucher_number": "9"}],
                 "clients": [{"id": "c1", "business_id": "biz1", "name": "Gupta Stores", "whatsapp_number": "+919"},
                             {"id": "c2", "business_id": "biz1", "name": "No Phone"}],
                 "bill_notices": []})
    c = _client(monkeypatch, db)
    r = c.post("/m/api/bill/send", json={"token": "tok-good", "invoice_number": "5"}).json()
    assert r == {"ok": True, "queued": True, "customer": "Gupta Stores"}
    assert [n for n, _ in db.inserts] == ["bill_notices"] and db.inserts[0][1]["bill_id"] == "b5"
    assert c.post("/m/api/bill/send", json={"token": "tok-good", "invoice_number": "9"}).json() == \
        {"ok": False, "reason": "not_synced"}                      # another shop's bill is never found
    assert c.post("/m/api/bill/send", json={"token": "bad", "invoice_number": "5"}).status_code == 401


def test_bill_send_moves_a_waiting_notice_forward_and_needs_a_number(monkeypatch):
    db = _RecDB({"businesses": [BIZ],
                 "bills": [{"id": "b5", "business_id": "biz1", "client_id": "c1", "tally_voucher_number": "5"},
                           {"id": "b6", "business_id": "biz1", "client_id": "c2", "tally_voucher_number": "6"}],
                 "clients": [{"id": "c1", "business_id": "biz1", "name": "Gupta", "whatsapp_number": "+919"},
                             {"id": "c2", "business_id": "biz1", "name": "No Phone"}],
                 "bill_notices": [{"id": "n1", "business_id": "biz1", "bill_id": "b5", "status": "pending"}]})
    c = _client(monkeypatch, db)
    assert c.post("/m/api/bill/send", json={"token": "tok-good", "invoice_number": "5"}).json()["ok"]
    assert db.inserts == [] and db.updates and "send_after" in db.updates[-1][1]
    r = c.post("/m/api/bill/send", json={"token": "tok-good", "invoice_number": "6"}).json()
    assert r == {"ok": False, "reason": "no_number", "customer": "No Phone"}


# ── Tally Voice: its AI and its logs come through ASVA ──────────────────────
def test_voice_ai_passes_through_with_its_own_cap_and_never_the_shop_allowance(monkeypatch):
    from app.routers import mobile
    from app.services import ai_budget, llm
    seen = []

    async def fake_generate(payload, **kw):
        seen.append((payload, kw, ai_budget.current()))
        return {"candidates": [{"content": {"parts": [{"text": '{"text": "ok"}'}]}}]}
    monkeypatch.setattr(llm, "generate", fake_generate)
    monkeypatch.setattr(mobile, "_voice_ai_used", {})
    c = _client(monkeypatch, FakeDB({"businesses": [BIZ]}))
    body = {"contents": [{"role": "user", "parts": [{"text": "hi"}]}]}
    r = c.post("/m/api/voice/ai", json={"token": "tok-good", "model": "gemini-2.5-flash", "body": body})
    assert r.status_code == 200 and r.json()["candidates"]
    assert sorted(kw["vertex_model"] for _, kw, _ in seen) == ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite"]   # both at once
    assert all(b == body and kw["timeout"] == 20 and budget is None for b, kw, budget in seen)
    seen.clear()
    assert c.post("/m/api/voice/ai", json={"token": "tok-good", "model": "gpt-9", "body": body}).status_code == 400
    assert c.post("/m/api/voice/ai", json={"token": "bad", "body": body}).status_code == 401
    monkeypatch.setattr(mobile, "VOICE_AI_PER_DAY", 1)
    assert c.post("/m/api/voice/ai", json={"token": "tok-good", "body": body}).status_code == 429
    assert not seen

    async def down(payload, **kw):
        return None
    monkeypatch.setattr(llm, "generate", down)
    monkeypatch.setattr(mobile, "_voice_ai_used", {})
    assert c.post("/m/api/voice/ai", json={"token": "tok-good", "body": body}).status_code == 503


def test_voice_streamed_parts_become_the_audio_for_every_model(monkeypatch):
    import base64
    import struct
    from app.routers import mobile
    from app.services import llm
    seen = []

    async def fake_generate(payload, **kw):
        seen.append((kw["vertex_model"], payload["contents"][0]["parts"][0]["inline_data"]["data"]))
        return {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}
    monkeypatch.setattr(llm, "generate", fake_generate)
    monkeypatch.setattr(mobile, "_voice_ai_used", {})
    monkeypatch.setattr(mobile, "_voice_clips", {})
    c = _client(monkeypatch, FakeDB({"businesses": [BIZ]}))
    pcm = struct.pack("<4h", 1, 2, 3, 4)
    part = lambda seq, b: c.post("/m/api/voice/part", json={"token": "tok-good", "clip": "k1", "seq": seq,
                                                              "pcm_b64": base64.b64encode(b).decode()})
    assert part(1, pcm[4:]).json() == {"bytes": 4} and part(0, pcm[:4]).json() == {"bytes": 8}   # out of order is fine
    body = {"contents": [{"role": "user", "parts": [{"inline_data": {"mime_type": "audio/wav", "data": "__CLIP__"}}]}]}
    ask = lambda n: c.post("/m/api/voice/ai", json={"token": "tok-good", "body": body, "clip": "k1", "clip_bytes": n,
                                                    "models": ["gemini-2.5-flash", "gemini-2.5-flash-lite"]})
    assert ask(8).status_code == 200
    model, wav = seen[0]
    assert {m for m, _ in seen} == {"gemini-3.1-flash-lite", "gemini-3.5-flash-lite"} and len({w for _, w in seen}) == 1
    assert base64.b64decode(wav)[:4] == b"RIFF" and base64.b64decode(wav).endswith(pcm)
    assert ask(8).status_code == 409                                # a clip is taken once
    part(0, pcm[:4])
    assert ask(8).status_code == 409                                # half a clip: the agent sends the whole audio
    assert part(0, b"x").status_code == 200 and c.post("/m/api/voice/part", json={
        "token": "bad", "clip": "k1", "seq": 0, "pcm_b64": ""}).status_code == 401


def test_voice_hedge_asks_the_second_model_when_the_first_is_slow_or_down(monkeypatch):
    import asyncio
    from app.routers import mobile
    from app.services import llm
    monkeypatch.setattr(mobile, "VOICE_HEDGE_S", 0.05)

    async def gen(payload, vertex_model, **kw):
        if vertex_model == "slow":
            await asyncio.sleep(1)
            return {"m": "slow"}
        return None if vertex_model == "down" else {"m": vertex_model}
    monkeypatch.setattr(llm, "generate", gen)
    assert asyncio.run(mobile._voice_hedged({}, ["slow", "lite"])) == {"m": "lite"}
    assert asyncio.run(mobile._voice_hedged({}, ["down", "lite"])) == {"m": "lite"}
    assert asyncio.run(mobile._voice_hedged({}, ["down", "down"])) is None


def test_voice_plan_paid_then_one_trial_then_free(monkeypatch, tmp_path):
    import datetime as dt
    from app.routers import mobile
    monkeypatch.setenv("ASVA_VOICE_LOGS", str(tmp_path))
    today = dt.date(2026, 12, 20)
    ahead, behind = "2027-01-31", "2026-11-01"
    plan = lambda row, day=today: (monkeypatch.setattr(mobile, "require_db", lambda: FakeDB(
        {"businesses": [dict(BIZ, **row)]})), mobile._voice_plan("biz1", day))[1]
    assert plan({"plan_expires_on": ahead, "subscription_status": "active"})["plan"] == "paid"
    t = plan({"plan_expires_on": "2026-12-27", "subscription_status": "trial"})     # ASVA's own trial: its days
    talk = t.pop("talk")
    assert talk["limit"] == 100 and talk["per"] == "day"
    assert t == {"plan": "trial", "days_left": 7, "bills_cap": 20, "bills_left": 20}
    lapsed = {"plan_expires_on": behind, "subscription_status": "suspended"}        # over: no second trial for voice
    assert {k: v for k, v in plan(lapsed).items() if k != "talk"} == {"plan": "free", "days_left": 0, "bills_cap": 2,
                                                           "bills_left": 2}
    monkeypatch.setattr(mobile, "require_db", lambda: None)                         # the database is down
    assert mobile._voice_plan("biz1", today)["plan"] == "paid"
    (tmp_path / "biz1").mkdir()
    (tmp_path / "biz1" / "plan.json").write_text('{"override": "paid"}')
    assert plan(lapsed)["plan"] == "paid"                                           # set by hand


def test_voice_bills_are_counted_per_day_and_the_free_plan_hears_less(monkeypatch, tmp_path):
    import datetime as dt
    from app.routers import mobile
    from app.services import llm
    monkeypatch.setenv("ASVA_VOICE_LOGS", str(tmp_path))
    old = (dt.date.today() - dt.timedelta(days=30)).isoformat()
    (tmp_path / "biz1").mkdir()
    (tmp_path / "biz1" / "plan.json").write_text('{"started": "%s"}' % old)        # trial long over: free
    c = _client(monkeypatch, FakeDB({"businesses": [dict(BIZ, plan_expires_on="2026-01-01",
                                                         subscription_status="active")]}))
    monkeypatch.setitem(mobile.VOICE_BILLS_A_DAY, "free", 3)                       # any cap counts down the same way
    assert c.get("/m/api/voice/plan", params={"token": "tok-good"}).json()["bills_left"] == 3
    assert c.post("/m/api/voice/bill", json={"token": "tok-good"}).json()["bills_left"] == 2
    c.post("/m/api/voice/bill", json={"token": "tok-good"})
    c.post("/m/api/voice/bill", json={"token": "tok-good"})
    assert c.post("/m/api/voice/bill", json={"token": "tok-good"}).json()["bills_left"] == 0   # never below 0
    assert c.get("/m/api/voice/plan", params={"token": "bad"}).status_code == 401

    async def fake_generate(payload, **kw):
        return {"candidates": []}
    monkeypatch.setattr(llm, "generate", fake_generate)
    monkeypatch.setattr(mobile, "_voice_ai_used", {})
    monkeypatch.setattr(mobile, "VOICE_AI_PER_DAY", 1)
    body = {"contents": []}
    assert c.post("/m/api/voice/ai", json={"token": "tok-good", "body": body}).status_code == 200
    assert c.post("/m/api/voice/ai", json={"token": "tok-good", "body": body}).status_code == 429


def test_voice_log_appends_per_shop_and_keeps_the_screenshot(monkeypatch, tmp_path):
    import base64
    import os
    monkeypatch.setenv("ASVA_VOICE_LOGS", str(tmp_path))
    c = _client(monkeypatch, FakeDB({"businesses": [BIZ]}))
    png = base64.b64encode(b"\x89PNG\r\n\x1a\nxx").decode()
    r = c.post("/m/api/voice/log", json={"token": "tok-good", "lines": ['{"a": 1}', "two\nlines"], "shot_png_b64": png})
    assert r.status_code == 200 and r.json()["stored"] == 2
    d = tmp_path / BIZ["id"]
    assert (d / "log.jsonl").read_text(encoding="utf-8") == '{"a": 1}\ntwo lines\n'
    assert len(os.listdir(d / "shots")) == 1
    bad = base64.b64encode(b"GIF89a").decode()
    assert c.post("/m/api/voice/log", json={"token": "tok-good", "shot_png_b64": bad}).status_code == 400
    assert c.post("/m/api/voice/log", json={"token": "tok-good", "lines": ["x"] * 501}).status_code == 413
    assert c.post("/m/api/voice/log", json={"token": "bad", "lines": ["x"]}).status_code == 401


def test_voice_ai_looks_the_token_up_once_per_5_minutes(monkeypatch):
    from app.routers import mobile
    from app.services import llm
    looked = []
    real = mobile._biz
    monkeypatch.setattr(mobile, "_biz", lambda t: looked.append(t) or real(t))
    monkeypatch.setattr(mobile, "_voice_shops", {})
    monkeypatch.setattr(mobile, "_voice_ai_used", {})

    async def fake_generate(payload, **kw):
        return {"ok": 1}
    monkeypatch.setattr(llm, "generate", fake_generate)
    c = _client(monkeypatch, FakeDB({"businesses": [BIZ]}))
    for _ in range(3):
        assert c.post("/m/api/voice/ai", json={"token": "tok-good", "body": {}}).status_code == 200
    assert looked == ["tok-good"]
    assert c.post("/m/api/voice/ai", json={"token": "bad", "body": {}}).status_code == 401   # a bad one is never kept
    assert "bad" not in mobile._voice_shops


# ── Linking WhatsApp and the Tally computer from the phone (17 Dec 2026) ──
def test_link_by_number_code_comes_from_the_shops_own_server_session(monkeypatch):
    import httpx
    shop = dict(BIZ, whatsapp_number="9876543210", wa_port=3105)
    c = _client(monkeypatch, FakeDB({"businesses": [shop]}))
    seen = {}

    def fake_post(url, json=None, **k):
        seen.update(url=url, phone=json["phone"])
        return type("R", (), {"status_code": 200, "json": lambda self: {"ok": True, "code": "ABCD1234"}})()
    monkeypatch.setattr(httpx, "post", fake_post)
    r = c.post("/m/api/wa/code", json={"token": "tok-good"})
    assert r.status_code == 200 and r.json() == {"code": "ABCD-1234", "number": "919876543210"}
    assert seen == {"url": "http://127.0.0.1:3105/api/wa/pair-code", "phone": "919876543210"}


def test_link_code_says_plainly_when_it_cannot(monkeypatch):
    import httpx
    c = _client(monkeypatch, FakeDB({"businesses": [dict(BIZ, whatsapp_number="9876543210")]}))
    assert c.post("/m/api/wa/code", json={"token": "tok-good"}).status_code == 409        # no session yet
    c = _client(monkeypatch, FakeDB({"businesses": [dict(BIZ, whatsapp_number="9876543210", wa_port=3105)]}))
    monkeypatch.setattr(httpx, "post", lambda *a, **k: type("R", (), {
        "status_code": 200, "json": lambda self: {"ok": False, "error": "connected"}})())
    r = c.post("/m/api/wa/code", json={"token": "tok-good"})
    assert r.status_code == 409 and r.json()["detail"] == "Your WhatsApp is already linked."
    assert c.post("/m/api/wa/code", json={"token": "bad"}).status_code == 401


def test_setup_code_reuses_the_live_one(monkeypatch):
    from app.services import pairing
    c = _client(monkeypatch, FakeDB({"businesses": [BIZ]}))
    minted = []
    monkeypatch.setattr(pairing, "active_code", lambda db, bid: {"code_display": "LIVE-CODE"} if minted else None)
    monkeypatch.setattr(pairing, "mint", lambda db, bid, **k: minted.append(bid) or {"code_display": "NEWC-ODE1"})
    assert c.post("/m/api/setup-code", json={"token": "tok-good"}).json()["code"] == "NEWC-ODE1"
    assert c.post("/m/api/setup-code", json={"token": "tok-good"}).json()["code"] == "LIVE-CODE"
    assert minted == ["biz1"]


def test_a_tally_voice_only_shop_sees_the_add_on_not_the_app(monkeypatch):
    from app.services import subscription
    monkeypatch.setattr(promises, "held_now", lambda db, bids: {})
    monkeypatch.setattr(subscription, "free_pilot_active", lambda *a: False)
    db = _db(_clients(), _bills())
    db.tables["businesses"] = [dict(BIZ, plan="starter", price_version="2026-12v", plan_expires_on="2099-01-01",
                                    subscription_status="active")]
    c = _client(monkeypatch, db)
    assert c.get("/m/api/summary?token=tok-good").status_code == 402
    assert c.get("/m/api/today?token=tok-good").status_code == 200           # Tally Voice's morning card still reads
    db.tables["businesses"][0]["plan"] = "growth"
    assert c.get("/m/api/summary?token=tok-good").status_code == 200
    assert "lockedView" in c.get("/m").text


@pytest.mark.skipif(_NODE is None, reason="needs node to run the phone's own code")
def test_the_phone_voice_button_opens_the_right_thing():
    """The spoken words choose a screen, a party or a bill to fill in. Nothing here can send or save."""
    import json
    from app.routers.mobile_ui import APP_HTML
    js = APP_HTML[APP_HTML.index("var NOTNAME"):APP_HTML.index("function voiceOpen()")]
    shop = [{"id": str(i), "name": n} for i, n in enumerate(
        ["Gupta Stores", "Sharma Electricals", "Sharma Hardware", "Krishna Traders", "Balaji Traders", "Shree Lakshmi Agencies"])]
    cases = {
        "Gupta ka bill banao 2 ceiling fan 1800": ("bill", ["Gupta Stores"], "2 ceiling fan 1800"),
        "make a bill for Balaji": ("bill", ["Balaji Traders"], ""),
        "Sharma ka balance batao": ("party", ["Sharma Electricals", "Sharma Hardware"], None),
        "Sharma Hardware kitna baki hai": ("party", ["Sharma Hardware"], None),
        "krisna": ("party", ["Krishna Traders"], None),
        "laxmi ka khata": ("party", ["Shree Lakshmi Agencies"], None),
        "Verma ka khata": ("none", None, None),
        "kitna udhaar hai": ("parties", None, None),
        "lakshmi ka khata": ("party", ["Shree Lakshmi Agencies"], None),
        "aaj ki list dikhao": ("today", None, None),
        "salesman kholo": ("team", None, None),
        "recovery dikhao": ("parties", None, None),
        "new bill": ("bills", None, None),
        "Mehta ka bill 2 fan": ("none", None, None),
        "traders": ("none", None, None),
    }
    out = subprocess.run([_NODE, "-e", js + "\nconsole.log(JSON.stringify(" + json.dumps(list(cases)) + ".map(t => voicePlan(t, "
                          + json.dumps(shop) + "))))"], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    for (said, (screen, who, items)), got in zip(cases.items(), json.loads(out.stdout)):
        assert (got["open"], [h["name"] for h in got["hits"]] if who else None, got.get("items")) == (screen, who, items), (said, got)
