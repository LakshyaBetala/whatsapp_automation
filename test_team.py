"""Salesmen: the owner's Team page, the salesman's phone link, and plan limits."""
import datetime as dt
import html
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

sys.modules.setdefault("weasyprint", MagicMock())

from app.routers import admin, team as team_router  # noqa: E402
from app.services import plans, team  # noqa: E402


class _R:
    def __init__(self, data):
        self.data = data


class _Q:
    """A tiny in-memory PostgREST: filters really filter, updates really update."""
    def __init__(self, db, name):
        self.db, self.name, self.f, self.op, self.payload, self.neg = db, name, [], "select", None, False

    @property
    def not_(self):
        self.neg = True
        return self

    def _add(self, fn):
        neg, self.neg = self.neg, False
        self.f.append((lambda r: not fn(r)) if neg else fn)
        return self

    def select(self, *a): return self
    def eq(self, k, v): return self._add(lambda r: r.get(k) == v)
    def in_(self, k, vs): return self._add(lambda r: r.get(k) in vs)
    def is_(self, k, v): return self._add(lambda r: r.get(k) is None)
    def gte(self, k, v): return self._add(lambda r: str(r.get(k)) >= v)
    def lt(self, k, v): return self._add(lambda r: str(r.get(k)) < v)
    def order(self, *a, **k): return self
    def limit(self, *a): return self
    def range(self, *a): return self

    def insert(self, row):
        self.op, self.payload = "insert", row
        return self

    def update(self, patch):
        self.op, self.payload = "update", patch
        return self

    def execute(self):
        rows = self.db.t.setdefault(self.name, [])
        if self.name in self.db.missing:
            raise RuntimeError(f'relation "{self.name}" does not exist')
        if self.op == "insert":
            row = {"id": f"{self.name}{len(rows) + 1}",
                   "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                   **({"active": True} if self.name == "salesmen" else {}), **self.payload}
            rows.append(row)
            return _R([row])
        hit = [r for r in rows if all(f(r) for f in self.f)]
        if self.op == "update":
            for r in hit:
                r.update(self.payload)
        return _R([dict(r) for r in hit])


class DB:
    def __init__(self):
        self.missing = set()
        self.t = {
            "businesses": [{"id": "b1", "business_name": "Rishab", "plan": "growth", "agent_token": "tok"}],
            "clients": [{"id": "c1", "business_id": "b1", "name": "Mataji Electrical", "tally_ledger_name": "Mataji Electrical",
                         "whatsapp_number": "919840000000", "salesman_id": None},
                        {"id": "c2", "business_id": "b1", "name": "Arvind", "tally_ledger_name": "Arvind", "salesman_id": None},
                        {"id": "x1", "business_id": "b2", "name": "Other shop's party", "salesman_id": None}],
            "bills": [{"business_id": "b1", "client_id": "c1", "outstanding": 15500, "status": "overdue",
                       "due_date": (dt.date.today() - dt.timedelta(days=40)).isoformat()},
                      {"business_id": "b1", "client_id": "c1", "outstanding": 500, "status": "paid", "due_date": None}],
        }

    def table(self, name):
        return _Q(self, name)


@pytest.fixture
def db(monkeypatch):
    d = DB()
    monkeypatch.setattr(team_router, "require_db", lambda: d)
    monkeypatch.setattr(admin, "require_db", lambda: d)
    monkeypatch.setattr(admin, "_biz_by_token", lambda t: dict(d.t["businesses"][0]))
    monkeypatch.setattr(plans.subs, "free_pilot_active", lambda today=None: False)
    return d


def test_plans_add_salesmen_on_collect_and_location_on_recover():
    assert plans.FEATURES[plans.Plan.starter]["salesmen"] == 0
    assert plans.FEATURES[plans.Plan.growth] == {"salesmen": 3, "visit_location": False}
    assert plans.FEATURES[plans.Plan.pro]["visit_location"]


def test_a_salesman_sees_only_their_parties_and_logs_cash_for_the_owner(db):
    r = team_router.team_add(team_router.AddPayload(token="tok", name="Ravi", phone="98400 11111"))
    sid, link = r["id"], r["link"].rsplit("/", 1)[1]
    team_router.team_assign(team_router.AssignPayload(token="tok", salesman_id=sid, add=["c1"]))
    data = team_router.salesman_data(link)
    assert [p["name"] for p in data["parties"]] == ["Mataji Electrical"]
    assert data["parties"][0]["due"] == 15500 and data["parties"][0]["late_days"] == 40
    assert data["location"] is False

    with pytest.raises(HTTPException):     # Arvind is not Ravi's party
        team_router.salesman_log(link, team_router.LogPayload(client_id="c2", amount=100))
    team_router.salesman_log(link, team_router.LogPayload(client_id="c1", amount=5000, mode="cash", lat=13.1, lng=80.2))
    rec = db.t["pending_receipts"][0]
    assert rec["amount"] == 5000 and rec["status"] == "pending" and rec["deposit_ledger"] == "CASH"
    assert rec["salesman_id"] == sid and "Ravi" in rec["party_display"]
    visit = db.t["salesman_visits"][0]
    assert visit["kind"] == "collect" and "lat" not in visit   # Collect plan keeps no location
    s = team.summary(db, "b1")[0]
    assert (s["parties"], s["visits"], s["collected"]) == (1, 1, 5000.0)


def test_a_promised_date_pauses_reminders_and_bad_input_is_refused(db):
    sid = team_router.team_add(team_router.AddPayload(token="tok", name="Ravi"))["id"]
    s = {"id": sid, "business_id": "b1", "name": "Ravi"}
    team.assign(db, "b1", sid, ["c1"])
    when = (dt.date.today() + dt.timedelta(days=5)).isoformat()
    assert team.log_visit(db, s, "c1", promised_on=when, note="Monday")["ok"]
    p = db.t["payment_promises"][0]
    assert p["kind"] == "promise" and p["promise_date"] == when and p["source"] == "salesman"
    assert not team.log_visit(db, s, "c1", promised_on="2020-01-01")["ok"]
    assert not team.log_visit(db, s, "c1", amount=-5)["ok"]
    assert "pending_receipts" not in db.t or not db.t["pending_receipts"]


def test_recover_keeps_where_the_visit_was_logged(db):
    db.t["businesses"][0]["plan"] = "pro"
    sid = team.add(db, "b1", "Ravi", None)["id"]
    team.assign(db, "b1", sid, ["c1"])
    team.log_visit(db, {"id": sid, "business_id": "b1", "name": "Ravi"}, "c1", lat=13.08271, lng=80.27071,
                   keep_location=True)
    assert db.t["salesman_visits"][0]["lat"] == 13.08271


def test_lite_cannot_add_and_a_removed_link_stops_working(db):
    db.t["businesses"][0]["plan"] = "starter"
    with pytest.raises(HTTPException) as e:
        team_router.team_add(team_router.AddPayload(token="tok", name="Ravi"))
    assert e.value.status_code == 402
    db.t["businesses"][0]["plan"] = "growth"
    r = team_router.team_add(team_router.AddPayload(token="tok", name="Ravi"))
    team.assign(db, "b1", r["id"], ["c1"])
    team_router.team_remove(team_router.RemovePayload(token="tok", salesman_id=r["id"]))
    assert db.t["clients"][0]["salesman_id"] is None
    assert team_router.salesman_page(r["link"].rsplit("/", 1)[1]).status_code == 404
    with pytest.raises(HTTPException):     # another shop's salesman id
        team_router.team_assign(team_router.AssignPayload(token="tok", salesman_id="nope", add=["c1"]))


def test_collect_allows_three_salesmen(db):
    for n in "ABC":
        team_router.team_add(team_router.AddPayload(token="tok", name=n))
    with pytest.raises(HTTPException):
        team_router.team_add(team_router.AddPayload(token="tok", name="D"))


def test_before_migration_073_nothing_breaks(db):
    db.missing = {"salesmen", "salesman_visits"}
    assert team.salesmen(db, "b1") == [] and team.day(db, "b1") == [] and team.by_token(db, "x" * 20) is None
    assert team.summary(db, "b1") == []


_NODE = shutil.which("node")


def _scripts(text):
    return [html.unescape(m) for m in re.findall(r"<script[^>]*>(.*?)</script>", text, re.S) if m.strip()]


def _parses(js):
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "p.js"
        f.write_text(js, encoding="utf-8")
        r = subprocess.run([_NODE, "--check", str(f)], capture_output=True, text=True)
        return r.returncode == 0, r.stderr[:400]


@pytest.mark.parametrize("plan", ["starter", "growth"])
@pytest.mark.parametrize("lang", ["english", "hinglish", "hindi"])
def test_team_page_renders(db, monkeypatch, plan, lang):
    monkeypatch.setattr(admin, "_all_parties", lambda d, b: [c for c in d.t["clients"] if c["business_id"] == b])
    db.t["businesses"][0]["plan"] = plan
    if plan == "growth":
        sid = team.add(db, "b1", 'Ravi "R" <b>', "9840011111")["id"]
        team.assign(db, "b1", sid, ["c1"])
        team.log_visit(db, {"id": sid, "business_id": "b1", "name": "Ravi"}, "c1", amount=100, note="<x>")
    r = team_router.team_page(token="tok", lang=lang)
    text = r.body.decode()
    assert r.status_code == 200
    if plan == "growth":
        html_part = re.sub(r"<script.*?</script>", "", text, flags=re.S)
        assert "R\" <b>" not in html_part and "R&quot; &lt;b&gt;" in html_part and "&lt;x&gt;" in html_part and "₹100" in html_part
    else:
        assert "Collect" in text and "/team/api/add" in text  # script is shared; the add form is not shown
    if _NODE:
        for js in _scripts(text):
            ok, err = _parses(js)
            assert ok, err


def test_salesman_page_renders_and_its_script_parses(db):
    sid = team.add(db, "b1", "Ravi", None)
    page = team_router.salesman_page(sid["token"])
    assert page.status_code == 200 and f'"/s/{sid["token"]}/api"' in page.body.decode()
    if _NODE:
        for js in _scripts(page.body.decode()):
            ok, err = _parses(js)
            assert ok, err
