"""Salesmen: the owner's Team page, the salesman's phone link, and plan limits."""
import datetime as dt
import html
import json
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
    def gt(self, k, v): return self._add(lambda r: str(r.get(k)) > v)
    def lt(self, k, v): return self._add(lambda r: str(r.get(k)) < v)
    def order(self, *a, **k): return self
    def limit(self, *a): return self
    def range(self, *a): return self

    def insert(self, row):
        self.op, self.payload = "insert", row
        return self

    def delete(self):
        self.op = "delete"
        return self

    def update(self, patch):
        self.op, self.payload = "update", patch
        return self

    def execute(self):
        rows = self.db.t.setdefault(self.name, [])
        if self.name in self.db.missing:
            raise RuntimeError(f'relation "{self.name}" does not exist')
        if self.op == "insert" and isinstance(self.payload, list):
            rows.extend(dict(x) for x in self.payload)
            return _R(self.payload)
        if self.op == "insert":
            row = {"id": f"{self.name}{len(rows) + 1}",
                   "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                   **({"active": True} if self.name == "salesmen" else {}), **self.payload}
            rows.append(row)
            return _R([row])
        hit = [r for r in rows if all(f(r) for f in self.f)]
        if self.op == "delete":
            rows[:] = [r for r in rows if r not in hit]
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
    assert plans.FEATURES[plans.Plan.growth] == {"salesmen": 1, "visit_location": False}
    assert plans.FEATURES[plans.Plan.pro]["visit_location"]


def test_a_salesman_sees_only_their_parties_and_logs_cash_for_the_owner(db):
    r = team_router.team_add(team_router.AddPayload(token="tok", name="Ravi", phone="98400 11111"))
    sid, link = r["id"], r["link"].rsplit("/", 1)[1]
    team_router.team_assign(team_router.AssignPayload(token="tok", salesman_id=sid, add=["c1"]))
    data = team_router.salesman_data(link)
    assert [p["name"] for p in data["parties"]] == ["Mataji Electrical"]
    assert data["parties"][0]["due"] == 15500 and data["parties"][0]["late_days"] == 40
    assert data["location"] is False

    with pytest.raises(HTTPException) as off:     # off duty: look, not touch
        team_router.salesman_log(link, team_router.LogPayload(client_id="c1", amount=5000))
    assert off.value.status_code == 409 and "pending_receipts" not in db.t
    team_router.salesman_duty(link, team_router.DutyPayload(on=True, lat=13.1, lng=80.2))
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


def test_collect_allows_one_salesman(db):
    team_router.team_add(team_router.AddPayload(token="tok", name="A"))
    with pytest.raises(HTTPException):
        team_router.team_add(team_router.AddPayload(token="tok", name="D"))


def _ravi(db, plan="pro"):
    db.t["businesses"][0]["plan"] = plan
    s = team.add(db, "b1", "Ravi", None)
    team.assign(db, "b1", s["id"], ["c1"])
    return s


def test_the_duty_switch_shares_location_and_keeps_the_last_place(db):
    s, D = _ravi(db), team_router.DutyPayload
    row = db.t["salesmen"][0]
    team_router.salesman_duty(s["token"], D(lat=1, lng=1))                 # a late ping while off changes nothing
    assert "last_lat" not in row
    team_router.salesman_duty(s["token"], D(on=True, lat=13.08, lng=80.27))
    team_router.salesman_duty(s["token"], D(lat=13.09, lng=80.28))
    assert team_router.salesman_data(s["token"])["on"] and row["last_lat"] == 13.09
    team_router.salesman_duty(s["token"], D(on=False, lat=13.10, lng=80.29))
    team_router.salesman_duty(s["token"], D(lat=9, lng=9))
    assert not team_router.salesman_data(s["token"])["on"] and (row["last_lat"], row["last_lng"]) == (13.10, 80.29)
    row.update(on_duty=True, duty_at=(dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1)).isoformat())
    assert not team.on_duty(row)                                           # forgotten overnight: off


def test_collect_never_stores_where_the_salesman_is(db):
    s = _ravi(db, "growth")
    team_router.salesman_duty(s["token"], team_router.DutyPayload(on=True, lat=13.08, lng=80.27))
    assert db.t["salesmen"][0]["on_duty"] and "last_lat" not in db.t["salesmen"][0]


def _bill(s, tasks=None, **kw):
    kw = {"client_id": "c1", "lines": [{"item": "Holder", "qty": 10, "rate": 45}, {"item": "Tape", "qty": 2, "rate": None}], **kw}
    return team_router.salesman_bill(s["token"], team_router.NewBillPayload(**kw), tasks or MagicMock())


def test_a_bill_waits_for_the_owner_then_goes_to_tally_once(db):
    s, tasks = _ravi(db), MagicMock()
    with pytest.raises(HTTPException) as e:
        _bill(s)
    assert e.value.status_code == 409                                      # off duty
    team_router.salesman_duty(s["token"], team_router.DutyPayload(on=True))
    for bad in ({"client_id": "c2"}, {"lines": []}, {"lines": [{"item": "X", "qty": -1}]},
                {"lines": [{"item": "X", "qty": float("nan")}]}):
        with pytest.raises(HTTPException):
            _bill(s, **bad)
    bid = _bill(s, tasks, key="k1")["id"]
    assert _bill(s, tasks, key="k1")["id"] == bid and len(db.t["salesman_bills"]) == 1     # a retry is the same bill
    assert tasks.add_task.call_count == 1
    assert team_router.team_approved(token="tok") == {"bills": []}
    with pytest.raises(HTTPException) as e:                                # Tape has no rate
        team_router.team_approve(team_router.ApprovePayload(token="tok", id=bid))
    assert "Tape" in e.value.detail
    team_router.team_approve(team_router.ApprovePayload(token="tok", id=bid, lines=[{"item": "Holder", "qty": 10, "rate": 40}]))
    got = team_router.team_approved(token="tok")["bills"]
    assert [(b["party"], b["total"], b["retry"]) for b in got] == [("Mataji Electrical", 400.0, False)]
    take = team_router.BillPayload(token="tok", id=bid)
    assert team_router.team_claim(take)["ok"] and not team_router.team_claim(take)["ok"]   # one PC only
    assert team_router.team_approved(token="tok") == {"bills": []}
    team_router.team_typed(team_router.TypedPayload(token="tok", id=bid, ok=False, error="Holder is not in Tally"))
    assert team_router.team_approved(token="tok")["bills"][0]["id"] == bid
    team_router.team_claim(take)
    assert team_router.team_typed(team_router.TypedPayload(token="tok", id=bid, ok=True, number="284"))["ok"]
    mine = team_router.salesman_data(s["token"])["bills"][0]
    assert (mine["status"], mine["tally_number"]) == ("done", "284")
    with pytest.raises(HTTPException):
        team_router.team_reject(take)


def test_a_bill_a_pc_never_finished_is_offered_again(db):
    s = _ravi(db)
    team_router.salesman_duty(s["token"], team_router.DutyPayload(on=True))
    bid = _bill(s, lines=[{"item": "Holder", "qty": 1, "rate": 5}])["id"]
    team_router.team_approve(team_router.ApprovePayload(token="tok", id=bid))
    team_router.team_claim(team_router.BillPayload(token="tok", id=bid))
    db.t["salesman_bills"][0]["typing_at"] = "2026-01-01T00:00:00+00:00"
    assert team_router.team_approved(token="tok")["bills"][0]["retry"] is True
    assert team_router.team_claim(team_router.BillPayload(token="tok", id=bid))["ok"]


def test_the_salesman_sees_bills_rates_and_items_of_their_parties_only(db):
    s = _ravi(db)
    db.t["bill_lines"] = [{"business_id": "b1", "client_id": "c1", "item_name": "Holder", "rate": 42, "invoice_date": "2026-12-01"}]
    db.t["stock_items"] = [{"business_id": "b1", "name": "Holder", "unit": "pcs", "rate": 45, "active": True}]
    p = team_router.salesman_party(s["token"], id="c1")
    assert len(p["bills"]) == 1 and p["rates"] == {"Holder": 42.0}
    assert team_router.salesman_items(s["token"])["items"][0]["name"] == "Holder"
    with pytest.raises(HTTPException):
        team_router.salesman_party(s["token"], id="c2")


def test_the_agenda_is_planned_visits_then_promises_then_the_oldest_dues(db):
    s = _ravi(db)
    for i, (due, late) in enumerate([(900, 5), (800, 70)]):
        db.t["clients"].append({"id": f"d{i}", "business_id": "b1", "name": f"D{i}", "salesman_id": s["id"]})
        db.t["bills"].append({"business_id": "b1", "client_id": f"d{i}", "outstanding": due, "status": "overdue",
                              "due_date": (dt.date.today() - dt.timedelta(days=late)).isoformat()})
    day = team._today()
    plan = lambda **k: team_router.team_plan(team_router.PlanPayload(token="tok", salesman_id=s["id"], **k))  # noqa: E731
    plan(day=day.isoformat(), client_ids=["d0", "c2"], note="Old bill")                                      # c2 is not Ravi's
    team.promises.create(db, "b1", "c1", kind="promise", hold_until=dt.datetime.now(dt.timezone.utc), promise_date=day)
    got = lambda: [(a["client_id"], a["why"]) for a in team_router.salesman_data(s["token"])["agenda"]]       # noqa: E731
    assert got() == [("d0", "plan"), ("c1", "promise"), ("d1", "late")]
    team.log_visit(db, {"id": s["id"], "business_id": "b1", "name": "Ravi"}, "d0")                            # visited: off the list
    assert got() == [("c1", "promise"), ("d1", "late")]
    plan(day=day.isoformat(), client_ids=[])
    assert db.t["salesman_plans"] == []
    with pytest.raises(HTTPException):
        plan(day="2020-01-01", client_ids=["d0"])


def test_collected_money_waits_for_the_owner_on_the_team_page(db):
    s = _ravi(db)
    team.log_visit(db, {"id": s["id"], "business_id": "b1", "name": "Ravi"}, "c1", amount=700)
    assert team_router.team_waiting(token="tok") == {"allowed": 10, "team": 1, "waiting": 1}
    assert "Received</button>" in team_router._cash_html(team_router._cash_waiting(db, "b1"))


def test_before_migration_073_nothing_breaks(db):
    db.missing = {"salesmen", "salesman_visits"}
    assert team.salesmen(db, "b1") == [] and team.day(db, "b1") == [] and team.by_token(db, "x" * 20) is None
    assert team.summary(db, "b1") == []
    db.missing = {"salesman_bills", "salesman_plans"}
    assert team_router.team_approved(token="tok") == {"bills": []}


_NODE = shutil.which("node")


def _scripts(text):
    return [html.unescape(m) for m in re.findall(r"<script[^>]*>(.*?)</script>", text, re.S) if m.strip()]


def _parses(js):
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "p.js"
        f.write_text(js, encoding="utf-8")
        r = subprocess.run([_NODE, "--check", str(f)], capture_output=True, text=True)
        return r.returncode == 0, r.stderr[:400]


@pytest.mark.parametrize("plan", ["starter", "growth", "pro"])
@pytest.mark.parametrize("lang", ["english", "hinglish", "hindi"])
def test_team_page_renders(db, monkeypatch, plan, lang):
    monkeypatch.setattr(admin, "_all_parties", lambda d, b: [c for c in d.t["clients"] if c["business_id"] == b])
    db.t["businesses"][0]["plan"] = plan
    if plan != "starter":
        sid = team.add(db, "b1", 'Ravi "R" <b>', "9840011111")["id"]
        team.assign(db, "b1", sid, ["c1"])
        ravi = {"id": sid, "business_id": "b1", "name": "Ravi"}
        team.log_visit(db, ravi, "c1", amount=100, note="<x>")
        for status in ("waiting", "approved"):
            team_router.team_bills.create(db, ravi, db.t["clients"][0], [{"item": '1" <pipe>', "qty": 2, "rate": 9.5}], "<note>")
            db.t["salesman_bills"][-1]["status"] = status
        team.set_duty(db, ravi, True, 13.1, 80.2, keep_location=True)
    r = team_router.team_page(token="tok", lang=lang)
    text = r.body.decode()
    assert r.status_code == 200
    if plan != "starter":
        html_part = re.sub(r"<script.*?</script>", "", text, flags=re.S)
        assert "R\" <b>" not in html_part and "R&quot; &lt;b&gt;" in html_part and "&lt;x&gt;" in html_part and "₹100" in html_part
        assert "&lt;pipe&gt;" in html_part and "<pipe>" not in html_part and "Bills to approve" in html_part
        assert ("Where now" in html_part) == (plan == "pro")
    else:
        assert "ASVA app add-on" in text and "/team/api/add" in text  # script is shared; the add form is not shown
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


def test_the_owner_switches_what_a_salesman_may_do_and_the_server_holds_to_it(db):
    s = _ravi(db)
    db.t["bill_lines"] = [{"business_id": "b1", "client_id": "c1", "item_name": "Holder", "rate": 42, "invoice_date": "2026-12-01"}]
    db.t["stock_items"] = [{"business_id": "b1", "name": "Holder", "unit": "pcs", "rate": 45, "active": True}]
    assert team_router.salesman_data(s["token"])["can"] == team.PERMS          # older salesmen: everything on
    P = team_router.PermsPayload
    got = team_router.team_perms(P(token="tok", salesman_id=s["id"], perms={"dues": False, "rates": False, "nope": True}))
    assert got["perms"] == {"dues": False, "collect": True, "bills": True, "rates": False}
    with pytest.raises(HTTPException):                                          # not this shop's salesman
        team_router.team_perms(P(token="tok", salesman_id="someone", perms={"dues": True}))

    data = team_router.salesman_data(s["token"])
    assert data["parties"][0]["due"] == 0 and data["parties"][0]["late_days"] == 0
    assert all(a.get("why") != "late" for a in data["agenda"])
    p = team_router.salesman_party(s["token"], id="c1")
    assert p["bills"] == [] and p["pay_link"] is None and p["rates"] == {}
    assert team_router.salesman_items(s["token"])["items"][0]["rate"] is None
    team_router.salesman_duty(s["token"], team_router.DutyPayload(on=True))
    _bill(s)                                                                    # rates dropped: the owner fills them
    assert all(ln["rate"] is None for ln in db.t["salesman_bills"][0]["lines"])

    team_router.team_perms(P(token="tok", salesman_id=s["id"], perms={"collect": False, "bills": False}))
    for call in (lambda: team_router.salesman_log(s["token"], team_router.LogPayload(client_id="c1", amount=100)),
                 lambda: _bill(s, key="k2")):
        with pytest.raises(HTTPException) as e:
            call()
        assert e.value.status_code == 403
    assert team_router.salesman_log(s["token"], team_router.LogPayload(client_id="c1", note="met"))["ok"]   # a visit still works


def test_the_sales_app_opens_on_the_salesmans_own_link_and_android_trusts_the_apps():
    from app.routers import downloads
    page = team_router.salesman_launch().body.decode()
    assert "localStorage.getItem('asva_sales')" in page and "/download/" not in page
    links = json.loads(downloads.assetlinks().body)
    assert {x["target"]["package_name"] for x in links} == {"com.tryasva.owner", "com.tryasva.sales"}
    assert all(len(x["target"]["sha256_cert_fingerprints"][0].split(":")) == 32 for x in links)
    assert {"ASVA.apk", "ASVA-Sales.apk"} <= downloads.PUBLIC <= set(downloads.ALLOWED)


def test_rates_switched_off_hide_the_rates_the_owner_typed_on_approval(db):
    """22 Dec: an approved bill came back to the salesman with the owner's rates and its total."""
    s = _ravi(db)
    db.t["salesman_bills"] = [{"id": "sb1", "business_id": "b1", "salesman_id": s["id"], "party": "Gupta",
                               "lines": [{"item": "Holder", "qty": 2, "rate": 42}], "total": 84.0, "status": "approved",
                               "created_at": dt.datetime.now(dt.timezone.utc).isoformat()}]
    assert team_router.salesman_data(s["token"])["bills"][0]["total"] == 84.0
    team.set_perms(db, "b1", db.t["salesmen"][0], {"rates": False})
    b = team_router.salesman_data(s["token"])["bills"][0]
    assert b["total"] is None and b["lines"][0]["rate"] is None and b["lines"][0]["qty"] == 2


def test_a_salesman_can_only_set_a_missing_or_failing_number(db, monkeypatch):
    from fastapi import BackgroundTasks
    from app.services import reach
    monkeypatch.setattr(reach, "bad_phones", lambda d, b, t: set())
    s = _ravi(db)
    team_router.salesman_duty(s["token"], team_router.DutyPayload(on=True))
    tasks = BackgroundTasks()
    put = lambda cid, n: team_router.salesman_number(s["token"], tasks, {"client_id": cid, "number": n})  # noqa: E731
    phone = lambda: next(c for c in db.t["clients"] if c["id"] == "c1")["whatsapp_number"]                # noqa: E731
    with pytest.raises(HTTPException) as e:                       # it works: only the shop may change it
        put("c1", "9812345678")
    assert e.value.status_code == 403 and phone() == "919840000000"
    monkeypatch.setattr(reach, "bad_phones", lambda d, b, t: {"9840000000"})
    for cid, n, code in (("c2", "9812345678", 403), ("x1", "9812345678", 403), ("c1", "12345", 400)):
        with pytest.raises(HTTPException) as e:
            put(cid, n)
        assert e.value.status_code == code
    assert team_router.salesman_party(s["token"], id="c1")["number_wanted"] is True and not tasks.tasks
    assert put("c1", "98123 45678")["number"] == "919812345678" == phone()
    assert len(tasks.tasks) == 1                                  # the owner is told


def test_customers_who_ignore_reminders_are_on_the_salesmans_route_until_visited(db, monkeypatch):
    s = _ravi(db)
    monkeypatch.setattr(team.followup, "silent", lambda d, b, t: [{"client_id": c, "sent": 4, "opened": 2} for c in ("c1", "c2")])
    got = lambda: [(a["client_id"], a["why"]) for a in team_router.salesman_data(s["token"])["agenda"]]   # noqa: E731
    assert got() == [("c1", "silent")]                            # c2 is not Ravi's
    db.t["salesmen"][0]["perms"] = {"dues": False}
    assert got() == []                                            # he may not know who owes
    db.t["salesmen"][0]["perms"] = {}
    team.log_visit(db, {"id": s["id"], "business_id": "b1", "name": "Ravi"}, "c1")
    assert got() == []
