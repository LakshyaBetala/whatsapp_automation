"""Reminders that do not arrive: rest the number, tell the owner, and never miss rows past the first 1,000."""
from datetime import date

import httpx

from app.db import ROW_CAP, _ResilientTransport
from app.services import outbox, reach

T = date(2026, 12, 23)


def _r(phone, day, status="failed", err="bad-request"):
    return {"business_id": "b1", "phone": phone, "status": status, "last_error": err,
            "created_at": f"2026-12-{day:02d}T06:00:00+00:00"}


def test_one_bad_day_rests_the_number_till_tomorrow_and_does_not_bother_the_owner():
    v = reach.judge([_r("919811111111", 23)], T)["9811111111"]
    assert v == {"bad": False, "rest": True}
    assert reach.judge([_r("919811111111", 22)], T)["9811111111"]["rest"] is False


def test_two_bad_days_or_no_whatsapp_is_for_the_owner():
    assert reach.judge([_r("9811111111", 21), _r("9811111111", 22)], T)["9811111111"] == {"bad": True, "rest": True}
    assert reach.judge([_r("9811111111", 19), _r("9811111111", 20)], T)["9811111111"] == {"bad": True, "rest": False}
    none = reach.judge([_r("9811111111", 17, err="not_on_whatsapp")], T)["9811111111"]
    assert none == {"bad": True, "rest": True}


def test_a_delivery_since_clears_it_and_the_shop_being_offline_is_nobodys_number():
    assert reach.judge([_r("9811111111", 20), _r("9811111111", 21), _r("9811111111", 22, "sent", None)], T) == {}
    assert reach.judge([_r("9811111111", 18, err="expired (stale > 72h)"), _r("9811111111", 22, err="expired")], T) == {}


def test_a_corrected_number_is_free_at_once():
    judged = reach.judge([_r("919811111111", 23, err="not_on_whatsapp")], T)
    assert reach.key("+91 98222 22222") not in judged


# ── the 1,000-row cap ──
def _server(total, id_column=True):
    """A stand-in for Supabase: never more than ROW_CAP rows in one answer."""
    calls = []

    def fetch(self, request):
        q = request.url.params
        calls.append(dict(q))
        if "id.asc" in q.get("order", "") and not id_column:
            return httpx.Response(400, json={"message": "column id does not exist"})
        start, want = int(q.get("offset", 0)), int(q.get("limit", 10 ** 9))
        return httpx.Response(200, json=[{"id": i} for i in range(start, min(total, start + min(want, ROW_CAP)))])
    return fetch, calls


def _get(monkeypatch, total, query="", **k):
    fetch, calls = _server(total, **k)
    monkeypatch.setattr(_ResilientTransport, "_fetch", fetch)
    t = _ResilientTransport()
    with httpx.Client(transport=t, base_url="https://x.test/rest/v1") as c:
        return [r["id"] for r in c.get("/messages" + query).json()], calls


def test_every_row_comes_back_however_many(monkeypatch):
    for n in (0, 999, 1000, 1001, 2000, 4142):
        assert _get(monkeypatch, n)[0] == list(range(n)), n
    assert len(_get(monkeypatch, 999)[1]) == 1                         # small reads cost nothing extra
    assert len(_get(monkeypatch, 1500, id_column=False)[0]) == 1500


def test_a_limit_the_caller_asked_for_is_kept(monkeypatch):
    assert len(_get(monkeypatch, 5000, "?limit=2000")[0]) == 2000
    assert len(_get(monkeypatch, 5000, "?limit=2500")[0]) == 2500
    assert len(_get(monkeypatch, 5000, "?limit=50")[1]) == 1
    assert len(_get(monkeypatch, 5000, "?offset=0&limit=1000")[1]) == 1    # the caller pages for itself
    got, calls = _get(monkeypatch, 1500, "?order=created_at.desc&a=gte.1&a=lt.9")
    assert len(got) == 1500 and calls[-1]["order"] == "created_at.desc,id.asc"


# ── paid while the reminder waited in the queue ──
class _Q:
    def __init__(self, rows, log): self.rows, self.log = rows, log
    def __getattr__(self, name): return lambda *a, **k: self
    def update(self, patch): self.log.append(patch); return self
    def execute(self): return type("R", (), {"data": self.rows})()


def test_a_reminder_queued_before_the_payment_is_stopped(monkeypatch):
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc)
    ago = lambda h: (now - timedelta(hours=h)).isoformat()
    tables = {
        "wa_outbox": [{"id": "o1", "payload": {}, "attempts": 0, "created_at": ago(20), "message_db_id": "m1"},
                      {"id": "o2", "payload": {}, "attempts": 0, "created_at": ago(20), "message_db_id": "m2"},
                      {"id": "o3", "payload": {}, "attempts": 0, "created_at": ago(20), "message_db_id": "m3"}],
        "messages": [{"id": "m1", "client_id": "paid", "type": "reminder"},
                     {"id": "m2", "client_id": "paid", "type": "invoice"},
                     {"id": "m3", "client_id": "owes", "type": "reminder"}],
        "tally_receipts": [{"client_id": "paid", "created_at": ago(3)}, {"client_id": "owes", "created_at": ago(40)}]}
    log = []
    db = type("DB", (), {"table": lambda self, n: _Q(tables.get(n, []), log)})()
    monkeypatch.setattr(outbox, "within_send_window", lambda: True)
    monkeypatch.setattr(outbox.promises, "held_now", lambda *a: {})
    monkeypatch.setattr(outbox.markers, "settle", lambda *a, **k: None)
    assert [r["id"] for r in outbox.pull(db, "b1", caller="server")] == ["o2", "o3"]
    assert log[0]["status"] == "held" and "paid" in log[0]["last_error"]
