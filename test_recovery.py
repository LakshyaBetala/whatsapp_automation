"""Recovery, 25 Dec 2026: the follow-up line, who to call, fixed answers to replies, phone alerts, money after a reminder."""
import asyncio
import datetime as dt
from decimal import Decimal
from types import SimpleNamespace as NS

import pytest

from app.jobs import phone_alerts
from app.services import desk, followup, intent, pay_answers, proof, push, replies

T = dt.date(2026, 12, 25)
NOW = dt.datetime.now(dt.timezone.utc)


class Q:
    def __init__(self, db, name):
        self.db, self.name, self.f, self.do, self.span = db, name, [], None, None
    def select(self, *a, **k): return self
    def order(self, k, desc=False): self.f.append(("order", k, desc)); return self
    def limit(self, n): self.span = (0, n - 1); return self
    def range(self, a, b): self.span = (a, b); return self
    def eq(self, k, v): self.f.append(("eq", k, v)); return self
    def neq(self, k, v): self.f.append(("neq", k, v)); return self
    def in_(self, k, v): self.f.append(("in", k, v)); return self
    def gte(self, k, v): self.f.append(("gte", k, v)); return self
    def lt(self, k, v): self.f.append(("lt", k, v)); return self
    def update(self, row): self.do = ("update", row); return self
    def delete(self): self.do = ("delete", None); return self
    def upsert(self, row, **k): self.do = ("upsert", row); return self
    def execute(self):
        t = self.db.t.setdefault(self.name, [])
        ok = lambda r: all({"eq": lambda: r.get(k) == v, "neq": lambda: r.get(k) != v, "in": lambda: r.get(k) in v,
                            "gte": lambda: str(r.get(k) or "") >= v, "lt": lambda: str(r.get(k) or "") < v}[op]() for op, k, v in self.f if op != "order")
        if self.do and self.do[0] == "upsert":
            t[:] = [r for r in t if r["endpoint"] != self.do[1]["endpoint"]] + [dict(self.do[1])]
            return NS(data=[self.do[1]])
        rows = [r for r in t if ok(r)]
        if self.do and self.do[0] == "delete":
            t[:] = [r for r in t if not ok(r)]
        elif self.do:
            for r in rows:
                r.update(self.do[1])
        for op, k, d in [x for x in self.f if x[0] == "order"][:1]:
            rows = sorted(rows, key=lambda r: str(r.get(k) or ""), reverse=d)
        return NS(data=[dict(r) for r in (rows[self.span[0]:self.span[1] + 1] if self.span else rows)])


class DB:
    def __init__(self, **t): self.t = t
    def table(self, name): return Q(self, name)


def msg(status="read", days=1, **k):
    return {"id": "m", "business_id": "b", "client_id": "c", "type": "reminder", "template_name": "r", "delivery_status": status,
            "created_at": (NOW - dt.timedelta(days=days)).isoformat(), **k}


# ── the extra line in a reminder ───────────────────────────────────────────
def test_the_line_answers_the_customers_last_move():
    paid = {"amount": 5000, "receipt_date": "2026-12-20"}
    missed = {"kind": "promise", "promise_date": "2026-12-22", "created_at": "2026-12-16T05:00:00"}
    assert "₹5,000" in followup.line("2026-12-15", ["read"], paid, None, True)
    assert followup.line("2026-12-21", ["sent"], paid, None, True) == ""            # already thanked last time
    assert "22 Dec" in followup.line("2026-12-15", ["read"], None, missed, True)
    assert followup.line("2026-12-15", ["read"], paid, missed, True).startswith("Thank you")      # money beats a missed date
    assert "just reply here" in followup.line("2026-12-15", ["read", "read"], None, None, True)
    assert followup.line("2026-12-15", ["read", "sent"], None, None, True) == ""
    assert followup.line("", [], None, None, True) == ""


def test_a_first_reminder_and_a_broken_database_both_give_the_plain_reminder():
    assert followup.opening(DB(), "b", "c", T, True) == ""
    assert followup.opening(None, "b", "c", T, True) == ""


# ── who to call ────────────────────────────────────────────────────────────
def test_calls_lists_silent_customers_who_still_owe_biggest_first(monkeypatch):
    monkeypatch.setattr(followup.promises, "at_risk", lambda db, b, t: [
        {"client_id": "p", "promise_date": NOW.date().isoformat(), "kept": 0, "total": 3}])
    ms = [msg(client_id=c, days=d) for c in ("small", "big", "moved", "gone") for d in (2, 6, 10)]
    ms += [msg("failed", client_id="never", days=d) for d in (2, 6, 10)]
    ms += [msg(client_id="wrote", days=d) for d in (2, 6, 10)]
    due = (NOW.date() - dt.timedelta(days=30)).isoformat()
    db = DB(messages=ms, tally_receipts=[{"business_id": "b", "client_id": "moved", "receipt_date": NOW.date().isoformat()}],
            inbound_messages=[{"business_id": "b", "client_id": "wrote", "created_at": NOW.isoformat()}],
            bills=[{"business_id": "b", "client_id": c, "due_date": due, "status": "overdue"} for c in ("small", "big", "moved", "never", "wrote")])
    got = followup.calls(db, "b", NOW.date(), {"small": 10, "big": 900, "moved": 5, "never": 5, "wrote": 5, "p": 50})
    assert [(r["client_id"], r["why"]) for r in got] == [("big", "silent"), ("p", "promise"), ("small", "silent")]


def test_paged_reads_past_a_thousand_rows():
    db = DB(messages=[msg() for _ in range(2300)])
    assert len(followup.paged(lambda: db.table("messages").select("id"))) == 2300


# ── fixed answers ──────────────────────────────────────────────────────────
@pytest.fixture
def shop(monkeypatch):
    sent = []
    async def say(db, bid, cid, text, template, **k):
        sent.append(text)
        db.t["messages"].append(msg("sent", 0, type="bot_reply", template_name=template))
        return {"sent": True}
    monkeypatch.setattr(desk, "say", say)
    monkeypatch.setattr(pay_answers.upi, "pay_page_url", lambda *a, **k: "https://pay/x")
    from app.services import batches
    monkeypatch.setattr(batches, "resolve_batch", lambda b, i: {"lang": "english"})
    monkeypatch.setattr(batches, "batch_payment", lambda b, x: {"primary": "upi", "vpa": "shop@upi"})
    db = DB(businesses=[{"id": "b", "business_name": "Demo Shop", "payment_replies": True, "last_seen": NOW.isoformat(),
                         "plan_expires_on": (NOW.date() + dt.timedelta(days=90)).isoformat()}],
            clients=[{"id": "c", "business_id": "b", "excluded": False}], messages=[msg()],
            bills=[{"business_id": "b", "client_id": "c", "outstanding": o, "status": "overdue"} for o in (1000, 250)])
    return NS(db=db, sent=sent, ask=lambda kind, **k: asyncio.run(
        pay_answers.answer(db, {"id": "c", "business_id": "b"}, kind, **k)))


def test_every_kind_of_reply_has_one_fixed_answer(shop):
    en = lambda k, **f: pay_answers.words(k, True, **f)
    assert en("promise", day="2027-01-05") == "Thank you. We have noted your payment for 5 Jan."
    assert "which date" in en("promise_nodate")
    assert "₹1,250" in en("balance_query", total=Decimal(1250), pay="https://pay/x") and "https://pay/x" in en("balance_query", total=Decimal(1250), pay="https://pay/x")
    assert en("payment_info") == "" == en("other") == en("unclear") == en("balance_query")
    for k in ("promise_nodate", "paid_claim", "dispute"):
        for lang in (True, False):
            said = pay_answers.words(k, lang).lower()
            assert said and not any(w in said for w in ("discount", "extra time", "wrong", "sorry", "galat", "maaf"))


def test_it_answers_with_the_exact_balance_from_tally(shop):
    assert "₹1,250" in shop.ask("balance_query") and shop.sent[0].endswith("Demo Shop")


def test_never_more_than_two_a_day(shop):
    assert shop.ask("dispute") and shop.ask("promise", day="2027-01-05")
    assert shop.ask("balance_query") == "" and len(shop.sent) == 2


@pytest.mark.parametrize("change", ["off", "unsure", "excluded", "not reminded", "failed reminder", "expired", "asleep", "db down"])
def test_silence_whenever_a_rule_says_so(shop, change):
    t, sure = shop.db.t, 1.0
    if change == "off": t["businesses"][0]["payment_replies"] = False
    if change == "unsure": sure = 0.79
    if change == "excluded": t["clients"][0]["excluded"] = True
    if change == "not reminded": t["messages"][:] = [msg(days=40)]
    if change == "failed reminder": t["messages"][:] = [msg("failed")]
    if change == "expired": t["businesses"][0]["plan_expires_on"] = "2026-01-01"
    if change == "asleep": t["businesses"][0]["last_seen"] = "2026-01-01T00:00:00Z"
    if change == "db down": t["businesses"] = None
    assert shop.ask("balance_query", sure=sure) == "" and shop.sent == []


def _reply(monkeypatch, verdict, answered="ok"):
    seen, owner = [], []
    async def answer(db, client, kind, **k): seen.append((kind, k)); return answered
    async def notify(bid, text, **k): owner.append(text)
    async def classify(text): return verdict
    monkeypatch.setattr(replies, "require_db", lambda: DB())
    monkeypatch.setattr(replies.pay_answers, "answer", answer)
    monkeypatch.setattr(replies.whatsapp, "notify_owner", notify)
    monkeypatch.setattr(replies.intent, "classify", classify)
    monkeypatch.setattr(replies.promises, "create", lambda *a, **k: {"id": "p"})
    out = asyncio.run(replies.capture_reply({"id": "c", "name": "Ramesh", "business_id": "b"}, "kuch bhi likha hai yahan"))
    return seen, owner, out


def test_a_promise_without_a_date_is_asked_for_the_date(monkeypatch):
    import json
    v = intent._parse({"candidates": [{"content": {"parts": [{"text": json.dumps({"intent": "promise", "confidence": 0.9})}]}}]})
    seen, owner, out = _reply(monkeypatch, v)
    assert seen == [("promise_nodate", {"sure": 0.9})] and "Reminders are unchanged" in owner[0] and out is True


def test_the_owner_is_told_exactly_what_was_said_or_that_nothing_was(monkeypatch):
    v = {"intent": "promise", "amount": None, "promise_date": (NOW.date() + dt.timedelta(days=4)).isoformat(), "confidence": 0.95}
    assert 'ASVA answered: "ok"' in _reply(monkeypatch, v)[1][0]
    assert "nothing was replied to Ramesh" in _reply(monkeypatch, v, answered="")[1][0]


# ── phone alerts ───────────────────────────────────────────────────────────
def test_alert_words():
    m = phone_alerts.morning([{"amount": 1000}, {"amount": 500}], 1, 11)
    assert m[0] == "Remind 2 parties for ₹1,500" and "11 am" in m[1] and "1 customer needs a call" in m[1]
    assert phone_alerts.morning([], 0, 11) is None and phone_alerts.evening(0, 0, 0) is None
    assert phone_alerts.morning([], 2, 11)[0] == "2 customers need a call from you"
    assert phone_alerts.evening(1000, 1, 2) == ("₹1,000 received today", "1 reminder sent, 2 promises to pay.")


def test_only_real_push_services_are_rung():
    assert push.ok_endpoint("https://fcm.googleapis.com/fcm/send/abc") and push.ok_endpoint("https://web.push.apple.com/x")
    for bad in ("http://fcm.googleapis.com/x", "https://localhost/x", "https://fcm.googleapis.com.evil.com/x",
                "https://u:p@fcm.googleapis.com/x", "https://fcm.googleapis.com:8080/x", "https://169.254.169.254/x", "", None):
        assert not push.ok_endpoint(bad)


def test_the_signature_is_one_a_push_service_accepts():
    import base64, json
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
    d = lambda s: base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
    jwt, k = push._auth("https://fcm.googleapis.com/fcm/send/abc")[len("vapid t="):].split(", k=")
    h, b, s = jwt.split(".")
    pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), d(k))
    pub.verify(encode_dss_signature(int.from_bytes(d(s)[:32], "big"), int.from_bytes(d(s)[32:], "big")), f"{h}.{b}".encode(), ec.ECDSA(hashes.SHA256()))
    assert json.loads(d(b))["aud"] == "https://fcm.googleapis.com"


@pytest.mark.parametrize("code,kept,again", [(201, True, False), (410, False, False), (503, True, True)])
def test_a_ring_happens_once_a_day_and_dead_phones_are_forgotten(monkeypatch, code, kept, again):
    rung = []
    class C:
        def __init__(self, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass
        async def post(self, url, headers): rung.append(headers); return NS(status_code=code)
    monkeypatch.setattr(push.httpx, "AsyncClient", C)
    e = "https://fcm.googleapis.com/fcm/send/abc"
    db = DB()
    push.add(db, "b", e)
    go = lambda: asyncio.run(push.ring(db, db.t["push_subs"][0], "morning", T, "Title", "Body", "/m"))
    go()
    assert bool(db.t["push_subs"]) is kept
    if kept:
        assert push.next_note(db, e)["title"] == "Title"
        go()
        assert len(rung) == (2 if again else 1)
    assert push.next_note(db, "https://unknown")["body"] == "Open ASVA to see today."
    assert "Title" not in str(rung)                                       # nothing about the shop leaves the server


# ── money after a reminder ─────────────────────────────────────────────────
def test_failed_reminders_earn_nothing():
    today = dt.date.today()
    rec = [{"business_id": "b", "client_id": "c", "amount": 700, "receipt_date": today.isoformat()}]
    assert proof.after_reminder(DB(messages=[msg("failed")], tally_receipts=rec), "b", today.replace(day=1), today + dt.timedelta(days=1))["amount"] == 0
    assert proof.after_reminder(DB(messages=[msg("read")], tally_receipts=rec), "b", today.replace(day=1), today + dt.timedelta(days=1))["amount"] == 700


# ── one customer's story, and the owner's untick ───────────────────────────
def test_the_story_counts_only_what_happened():
    d = lambda n: (T - dt.timedelta(days=n)).isoformat()                                   # noqa: E731
    sends = [{"day": d(n), "status": s} for n, s in ((2, "read"), (8, "read"), (14, "delivered"), (60, "read"), (70, "failed"))]
    s = followup.tell(sends, [], [], T, True, 30, 40)
    assert s["alert"].startswith("40 days late. 3 follow-ups, no reply") and s["facts"] == [
        "4 follow-ups sent, 3 opened. Last on 23 Dec.", "No payment yet after a follow-up."]
    assert s["events"][-1] == {"day": d(70), "what": "Follow-up", "note": "Did not go", "tone": "bad"}
    assert followup.tell(sends, [], [], T, False, 30, 40)["alert"] == "" == followup.tell(sends, [], [], T, True, 30, 40, d(1))["alert"]                           # owes nothing: no alarm
    said = [{"day": d(20), "kind": "promise", "by": d(10), "status": "broken"}, {"day": d(65), "kind": "promise", "by": d(59), "status": "kept"},
            {"day": d(5), "kind": "dispute", "by": None, "status": "broken"}]
    s = followup.tell(sends, [{"day": d(58), "amount": 5000}], said, T, True, 30, 40)
    assert s["alert"] == "" and "Kept 1 of 2 promises to pay." in s["facts"]
    assert "Paid 1 time after a follow-up, usually 2 days later." in s["facts"]
    assert [e["note"] for e in s["events"] if e["what"] == "Questioned the bill"] == [""]
    assert followup.tell([], [], [], T, True) == {"alert": "", "facts": [], "events": []}
    assert followup.story(None, "b", "c", T, True)["events"] == []


def test_two_quick_unticks_both_count_and_a_failed_read_never_means_nobody():
    import threading
    import time
    from app.services import checkpoint
    class Slow(DB):
        def table(self, n): time.sleep(0.02); return super().table(n)
    db = Slow(businesses=[{"id": "b", "checkpoint_date": checkpoint._today(), "checkpoint_items": [], "checkpoint_held": []}])
    ts = [threading.Thread(target=checkpoint.hold, args=(db, "b", c)) for c in "xyz"]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert checkpoint.held_sets(db, ["b"]) == {"b": {"x", "y", "z"}}
    with pytest.raises(Exception):
        checkpoint.held_sets(None, ["b"])


def test_the_list_is_out_before_the_earliest_group_and_the_time_can_be_changed(monkeypatch):
    from app.jobs.reminder_sweep import _biz_hour
    from app.routers import mobile
    b = {"id": "b", "reminder_hour": 11, "reminder_batches": [{"name": "A", "hour": 9}, {"name": "Late", "hour": 17}]}
    assert _biz_hour(b) == 9 and _biz_hour({"reminder_hour": 10}) == 10 and _biz_hour({}) == 11
    db = DB(businesses=[b])
    monkeypatch.setattr(mobile, "_biz", lambda t: {"id": "b"})
    monkeypatch.setattr(mobile, "require_db", lambda: db)
    assert mobile.api_remind_time(mobile._MHour(token="t", hour=12))["hour"] == 12
    assert [x["hour"] for x in db.t["businesses"][0]["reminder_batches"]] == [12, 17] and b["reminder_hour"] == 12
    for h in (8, 20):
        with pytest.raises(Exception):
            mobile.api_remind_time(mobile._MHour(token="t", hour=h))


def test_a_bill_shows_its_items_charges_and_what_is_paid(monkeypatch):
    import json
    from app.routers import mobile
    db = DB(bills=[{"id": "1", "business_id": "b", "amount": 1180, "outstanding": 180, "status": "partial", "charges": {"CGST": 90, "SGST": 90, "Round": 0.2}}],
            bill_lines=[{"bill_id": "1", "business_id": "b", "item_name": "Fan", "qty": 12, "billed_qty": 10, "unit": "Nos", "rate": 125, "discount_pct": 20, "amount": 1000}])
    monkeypatch.setattr(mobile, "_biz", lambda t: {"id": t})
    monkeypatch.setattr(mobile, "require_db", lambda: db)
    got = json.loads(mobile.api_bill_items("b", "1").body)
    assert got["items"] == [{"item": "Fan", "how": "10 Nos x 125, 20% off, 2 free", "amount": "1,000"}]
    assert [c["name"] for c in got["charges"]] == ["CGST", "SGST"] and (got["total"], got["paid"]) == ("1,180", "1,000")
    with pytest.raises(Exception):
        mobile.api_bill_items("other shop", "1")


def test_a_date_given_on_a_call_holds_reminders(monkeypatch):
    from app.routers import mobile
    got = []
    monkeypatch.setattr(mobile, "_biz", lambda t: {"id": "b"})
    monkeypatch.setattr(mobile, "require_db", lambda: DB(clients=[{"id": "c", "business_id": "b"}]))
    monkeypatch.setattr(mobile.promises, "create", lambda db, b, c, **k: got.append((c, k)) or {"id": 1})
    today = dt.datetime.now(mobile.IST).date()
    call = lambda c, by: mobile.api_called(mobile._MCalled(token="t", client_id=c, by=by))          # noqa: E731
    assert call("c", (today + dt.timedelta(days=3)).isoformat())["ok"]
    assert got[0][1]["source"] == "call" and got[0][1]["hold_until"].date() >= today + dt.timedelta(days=3)
    for c, by in (("c", "2020-01-01"), ("c", "soon"), ("other", today.isoformat())):
        with pytest.raises(Exception):
            call(c, by)
    assert len(got) == 1


@pytest.mark.parametrize("verdict,kind", [
    ({"intent": "promise", "promise_date": (NOW.date() + dt.timedelta(days=5)).isoformat(), "confidence": 0.9}, "promise"),
    ({"intent": "promise", "promise_date": (NOW.date() + dt.timedelta(days=5)).isoformat(), "confidence": 0.5}, "note"),
    ({"intent": "paid_claim", "amount": 500, "confidence": 0.9}, "paid"), ({"intent": "chatter", "confidence": 1}, "note"), (None, "note")])
def test_a_note_in_any_words_becomes_a_promise_only_when_it_has_a_day(monkeypatch, verdict, kind):
    from app.routers import mobile
    saved, told = [], []
    db = DB(clients=[{"id": "c", "business_id": "b"}])
    monkeypatch.setattr(Q, "insert", lambda s, row: saved.append(row) or s, raising=False)
    monkeypatch.setattr(mobile, "_biz", lambda t: {"id": "b"})
    monkeypatch.setattr(mobile, "require_db", lambda: db)
    monkeypatch.setattr(mobile.promises, "told", lambda *a: told.append(a) or {"id": 1})
    async def classify(t): return verdict
    monkeypatch.setattr(intent, "classify", classify)
    got = asyncio.run(mobile.api_note(mobile._MNote(token="t", client_id="c", text="ghar me shaadi hai isliye baad me dega", why="skip")))
    assert got["kind"] == kind and len(told) == (kind == "promise") and saved[0]["why"] == "skip"


def test_a_payment_for_a_tally_customer_is_really_sent_to_tally(monkeypatch):
    """It used to say Saved and keep nothing."""
    from app.routers import admin, mobile
    monkeypatch.setattr(mobile, "_biz", lambda t: {"id": "b"})
    async def none(p): return {"applied": 0}
    monkeypatch.setattr(admin, "admin_record_payment", none)
    got = []
    monkeypatch.setattr(admin, "admin_promise_action", lambda p: got.append(p) or {"ok": True, "confirmed": True})
    r = asyncio.run(mobile.api_record_payment(mobile._MPay(token="t", client_id="c", amount=500, payment_date="2026-12-25", account="HDFC")))
    assert r["confirmed"] and (got[0].action, got[0].amount, got[0].deposit_ledger, got[0].receipt_date) == ("enqueue", 500, "HDFC", "2026-12-25")


def test_someone_whose_payment_is_on_its_way_to_tally_is_not_reminded():
    from app.services import receipts_queue
    row = lambda c, s, d=0: {"business_id": "b", "client_id": c, "status": s, "created_at": (NOW - dt.timedelta(days=d)).isoformat()}    # noqa: E731
    db = DB(pending_receipts=[row("paid", "confirmed"), row("typing", "posting"), row("asked", "pending"), row("old", "confirmed", 9)])
    assert receipts_queue.on_the_way(db, ["b"]) == {"b": {"paid", "typing"}}


def test_the_story_says_which_follow_up_the_money_came_after():
    s = followup.tell([{"day": "2026-12-10", "status": "read"}], [{"day": "2026-12-13", "amount": 100}, {"day": "2026-12-01", "amount": 5}], [], T, True,
                      notes=[{"day": "2026-12-12", "why": "call", "body": "busy"}], visits=[{"day": "2026-12-11", "note": "shop shut"}])
    assert [(e["what"], e["note"]) for e in s["events"]] == [("Paid ₹100", "3 days after a follow-up"), ("On a call: busy", ""),
        ("Salesman visited: shop shut", ""), ("Follow-up", "Opened"), ("Paid ₹5", "")]


def test_hourly_jobs_run_on_the_indian_hour(monkeypatch):
    """The server's clock is UTC: without a time zone of its own each job ran at half past in India."""
    from app import scheduler
    monkeypatch.setattr(scheduler, "_scheduler", None)
    monkeypatch.setattr(scheduler.AsyncIOScheduler, "start", lambda self: None)       # look at the plan, run nothing
    got = {j.id: str(j.trigger.timezone) for j in scheduler.start().get_jobs() if hasattr(j.trigger, "fields")}
    monkeypatch.setattr(scheduler, "_scheduler", None)
    assert "phone_alerts" in got and set(got.values()) == {scheduler.settings.timezone}
