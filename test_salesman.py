"""Salesmen on the phone (17 Dec 2026): his own link, orders only, the owner confirms."""
import sys
from unittest.mock import MagicMock

sys.modules.setdefault("weasyprint", MagicMock())

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers import mobile, salesman
from app.services import orders

BIZ = {"id": "biz1", "business_name": "Shanti Electricals", "agent_token": "tok-good"}
KEY = "k" * 24


class _Q:
    def __init__(self, db, name):
        self.db, self.name, self.f, self.patch = db, name, [], None

    def select(self, *a, **k): return self
    def order(self, *a, **k): return self
    def limit(self, *a): return self
    def eq(self, c, v): self.f.append(lambda r: r.get(c) == v); return self
    def is_(self, c, v): self.f.append(lambda r: r.get(c) is None); return self
    def in_(self, c, v): self.f.append(lambda r: r.get(c) in list(v)); return self
    def gte(self, c, v): self.f.append(lambda r: str(r.get(c) or "") >= str(v)); return self
    def range(self, *a): return self
    def ilike(self, c, v): self.f.append(lambda r: v.strip("%").lower() in str(r.get(c) or "").lower()); return self
    def insert(self, row): self.db.rows(self.name).append(dict(row, id=f"{self.name}{len(self.db.rows(self.name))}")); return self
    def update(self, patch): self.patch = patch; return self

    def execute(self):
        hit = [r for r in self.db.rows(self.name) if all(f(r) for f in self.f)]
        if self.patch is not None:
            for r in hit:
                r.update(self.patch)
        return type("R", (), {"data": [dict(r) for r in hit]})()


class DB:
    def __init__(self, **t): self.t = t
    def rows(self, n): return self.t.setdefault(n, [])
    def table(self, n): return _Q(self, n)


@pytest.fixture
def shop(monkeypatch):
    db = DB(businesses=[dict(BIZ)], salesmen=[{"id": "s1", "business_id": "biz1", "name": "Ravi", "key": KEY,
                                              "revoked_at": None}],
            clients=[{"id": "c1", "name": "Sharma Electricals", "business_id": "biz1"},
                     {"id": "c9", "name": "Sharma Other Shop", "business_id": "biz2"}],
            bills=[{"client_id": "c1", "business_id": "biz1", "outstanding": 6400, "due_date": "2026-10-01",
                    "status": "overdue"}])
    for m in (mobile, salesman):
        monkeypatch.setattr(m, "require_db", lambda: db)
    monkeypatch.setattr(orders, "enabled", lambda db_, bid: True)
    app = FastAPI(); app.include_router(mobile.router); app.include_router(salesman.router)
    return TestClient(app), db


def test_salesman_finds_his_shops_party_with_what_they_owe(shop):
    c, _ = shop
    r = c.get("/m/api/s/parties", params={"k": KEY, "q": "sharma"}).json()["parties"]
    assert [p["name"] for p in r] == ["Sharma Electricals"]          # never another shop's party
    assert r[0]["owes"] == "6,400" and r[0]["days_late"] > 0


def test_his_order_is_a_draft_marked_with_his_name(shop, monkeypatch):
    c, db = shop
    def capture(db_, bid, client, text):
        row = {"id": "o1", "business_id": bid, "client_id": client["id"], "raw_text": text, "status": "drafted",
               "lines": [{"item_name": "Havells fan", "qty": 10}], "total": 18400}
        db_.rows("orders").append(row)
        return dict(row)
    monkeypatch.setattr(orders, "capture", capture)
    r = c.post("/m/api/s/order", json={"k": KEY, "party": "c1", "text": "10 havells fan"})
    assert r.status_code == 200 and r.json()["matched"] == 1
    assert db.rows("orders")[0]["taken_by"] == "Ravi" and db.rows("orders")[0]["status"] == "drafted"
    assert c.post("/m/api/s/order", json={"k": KEY, "party": "c9", "text": "1 fan"}).status_code == 404


def test_his_key_never_opens_the_owners_app(shop):
    c, _ = shop
    assert c.get("/m/api/today", params={"token": KEY}).status_code == 401
    assert c.get("/m/api/salesmen", params={"token": KEY}).status_code == 401


def test_removed_salesman_link_stops_at_once(shop):
    c, db = shop
    assert c.get("/m/api/s/me", params={"k": KEY}).status_code == 200
    assert c.post("/m/api/salesmen/remove", json={"token": "tok-good", "id": "s1"}).json()["ok"]
    assert c.get("/m/api/s/me", params={"k": KEY}).status_code == 401
    assert c.get("/m/api/s/me", params={"k": "short"}).status_code == 401


def test_owner_adds_one_and_gets_his_link(shop):
    c, db = shop
    r = c.post("/m/api/salesmen", json={"token": "tok-good", "name": "  Mohan   Lal "})
    assert r.status_code == 200 and r.json()["name"] == "Mohan Lal" and "/m/s?k=" in r.json()["link"]
    assert c.post("/m/api/salesmen", json={"token": "tok-good", "name": "ravi"}).status_code == 409
    names = [m["name"] for m in c.get("/m/api/salesmen", params={"token": "tok-good"}).json()["salesmen"]]
    assert names == ["Ravi", "Mohan Lal"]


def test_salesman_page_serves(shop):
    c, _ = shop
    r = c.get("/m/s")
    assert r.status_code == 200 and "Send to the shop" in r.text and "no-store" in r.headers["cache-control"]
