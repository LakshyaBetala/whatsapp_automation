"""Tally Voice's turns on the phone (app/routers/voice.py): stored per shop, shown as today's card."""
import datetime as _dt
import sys
from unittest.mock import MagicMock

sys.modules.setdefault("weasyprint", MagicMock())

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers import mobile, voice


class _Q:
    def __init__(self, db, name):
        self.db, self.name, self.f = db, name, []

    def select(self, *a, **k): return self
    def eq(self, c, v): self.f.append((c, "eq", v)); return self
    def gte(self, c, v): self.f.append((c, "gte", v)); return self
    def order(self, *a, **k): return self
    def limit(self, n): return self

    def insert(self, rows):
        if self.db.broken:
            raise RuntimeError('relation "voice_events" does not exist')
        self.db.tables.setdefault(self.name, []).extend(rows)
        return self

    def execute(self):
        if self.db.broken and self.name == "voice_events":
            raise RuntimeError('relation "voice_events" does not exist')
        rows = [r for r in self.db.tables.get(self.name, [])
                if all((r.get(c) == v) if op == "eq" else str(r.get(c, "")) >= str(v) for c, op, v in self.f)]
        return type("R", (), {"data": rows})()


class FakeDB:
    def __init__(self, broken=False):
        self.broken = broken
        self.tables = {"businesses": [{"id": "b1", "business_name": "X", "agent_token": "tok"},
                                      {"id": "b2", "business_name": "Y", "agent_token": "other"}]}

    def table(self, name):
        return _Q(self, name)


def _client(monkeypatch, db):
    monkeypatch.setattr(mobile, "require_db", lambda: db)
    monkeypatch.setattr(voice, "require_db", lambda: db)
    app = FastAPI()
    app.include_router(voice.router)
    return TestClient(app)


def _now():
    return _dt.datetime.now(voice.IST).isoformat()


def test_turns_are_stored_for_this_shop_and_counted(monkeypatch):
    db = FakeDB()
    c = _client(monkeypatch, db)
    r = c.post("/m/api/voice/events", json={"token": "tok", "events": [
        {"at": _now(), "heard": "gupta ka bill bana", "say": "Saved in Tally: bill 7 for Gupta, Rs 4,248.", "kind": "done"},
        {"at": _now(), "heard": "gupta ko yaad dilao", "say": "ASVA sent 1 reminder(s) on WhatsApp: Gupta", "kind": "done"},
        {"at": _now(), "heard": "", "say": "", "kind": "info"}]})
    assert r.json() == {"stored": 2}
    assert {e["business_id"] for e in db.tables["voice_events"]} == {"b1"}
    got = c.get("/m/api/voice", params={"token": "tok"}).json()
    assert got["enabled"] and got["counts"] == {"turns": 2, "bills": 1, "reminders": 1, "problems": 0}
    assert c.get("/m/api/voice", params={"token": "other"}).json()["counts"]["turns"] == 0   # never another shop's


def test_bad_token_is_refused(monkeypatch):
    c = _client(monkeypatch, FakeDB())
    assert c.post("/m/api/voice/events", json={"token": "nope", "events": []}).status_code == 401
    assert c.get("/m/api/voice", params={"token": "nope"}).status_code == 401


def test_table_not_applied_hides_the_card(monkeypatch):
    c = _client(monkeypatch, FakeDB(broken=True))
    assert c.get("/m/api/voice", params={"token": "tok"}).json()["enabled"] is False
    r = c.post("/m/api/voice/events", json={"token": "tok", "events": [{"heard": "x", "say": "y"}]})
    assert r.status_code == 503


def test_long_text_is_capped(monkeypatch):
    db = FakeDB()
    c = _client(monkeypatch, db)
    c.post("/m/api/voice/events", json={"token": "tok", "events": [{"heard": "a" * 1000, "say": "b" * 1000}]})
    assert len(db.tables["voice_events"][0]["heard"]) == voice.MAX_TEXT
