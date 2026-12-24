"""Tests for the Today home aggregator (app/services/today.py) and the
receivables aging/DSO helper (app/services/aging.py). Pure - a tiny fake db
stub returns canned rows, so no network or Supabase is needed."""
import datetime as dt

from app.services import aging, today as today_svc

TODAY = dt.date(2026, 8, 19)


def test_aging_buckets_and_days_stuck():
    bills = [
        {"outstanding": 100000, "invoice_date": "2026-07-01", "due_date": "2026-07-31"},  # 19d over
        {"outstanding": 50000, "invoice_date": "2026-06-01", "due_date": "2026-07-01"},   # 49d over
        {"outstanding": 20000, "invoice_date": "2026-08-15", "due_date": "2026-09-14"},   # not due
        {"outstanding": 0, "invoice_date": "2026-01-01", "due_date": "2026-02-01"},        # skipped
    ]
    ag = aging.compute(bills, TODAY)
    assert ag["total"] == 170000
    by = {b["key"]: b for b in ag["buckets"]}
    assert by["current"]["amount"] == 20000
    assert by["d1_30"]["amount"] == 100000
    assert by["d31_60"]["amount"] == 50000
    assert ag["days_stuck"] > 0  # outstanding-weighted average age


# ── Minimal Supabase-query stub ───────────────────────────────────────
class _Resp:
    def __init__(self, data):
        self.data = data


class _Query:
    def __init__(self, table, store):
        self.table = table
        self.store = store
        self._range = None
        self._eq = []
        self._in = []

    def select(self, *a, **k):
        return self

    def eq(self, col, val):
        self._eq.append((col, val))
        return self

    def in_(self, col, vals):
        self._in.append((col, set(vals)))
        return self

    def is_(self, col, val):          # .is_("resolved_at", "null")
        self._eq.append((col, None))
        return self

    def gte(self, *a, **k):
        return self

    def lt(self, *a, **k):
        return self

    def order(self, *a, **k):
        return self

    def limit(self, *a, **k):
        return self

    def single(self):
        return self

    def range(self, lo, hi):
        self._range = (lo, hi)
        return self

    def execute(self):
        rows = [r for r in self.store.get(self.table, [])
                if all(r.get(c) == v for c, v in self._eq)
                and all(r.get(c) in s for c, s in self._in)]
        if self._range is not None:
            lo, hi = self._range
            rows = rows[lo:hi + 1]
        return _Resp(rows)


class _DB:
    def __init__(self, store):
        self.store = store

    def table(self, name):
        return _Query(name, self.store)


def _bill(**k):
    k.setdefault("business_id", "b1")
    k.setdefault("status", "overdue")
    return k


def _make_db():
    store = {
        "bills": [
            _bill(outstanding=100000, invoice_date="2026-07-01", due_date="2026-07-31",
                  client_id="c1", clients={"name": "RAJESH TRADERS", "whatsapp_number": "919812345678"}),
            _bill(outstanding=50000, invoice_date="2026-06-01", due_date="2026-07-01",
                  client_id="c2", clients={"name": "M/S KIRAN & CO", "whatsapp_number": None}),
            _bill(outstanding=20000, invoice_date="2026-08-15", due_date="2026-09-14",
                  client_id="c3", status="pending",
                  clients={"name": "NEW SHOP", "whatsapp_number": "919800000000"}),
        ],
        "tally_receipts": [
            {"business_id": "b1", "amount": 30000, "receipt_date": "2026-08-18"},
            {"business_id": "b1", "amount": 12000, "receipt_date": "2026-08-19"},
        ],
        "payment_promises": [],
    }
    return _DB(store)


def test_build_today_snapshot_is_honest():
    db = _make_db()
    biz = {"id": "b1", "business_name": "RISHAB TRADING"}
    snap = today_svc.build_today(db, "b1", biz, today=TODAY)

    assert snap["outstanding"]["total"] == 170000
    assert snap["outstanding"]["party_count"] == 3
    assert snap["money_in"]["yesterday"]["amount"] == 30000
    assert snap["money_in"]["today"]["amount"] == 12000
    # KIRAN owes and has no number -> exactly one unreachable party
    assert snap["no_number"]["count"] == 1
    # Only the two overdue parties are on the chase list; c3 is not yet due.
    assert snap["chase_overdue_count"] == 2
    # Biggest money at stake leads (gentle age boost keeps 100k/19d above 50k/49d).
    assert snap["chase"][0]["client_id"] == "c1"
    assert snap["chase"][0]["has_number"] is True
    assert snap["chase"][1]["client_id"] == "c2"
    assert snap["chase"][1]["has_number"] is False
    assert snap["dso"]["days_stuck"] > 0


def test_excluded_party_is_off_the_chase_list_and_nudge():
    store = {
        "bills": [
            _bill(outstanding=90000, invoice_date="2026-06-01", due_date="2026-07-01",
                  client_id="c1", clients={"name": "REGULAR", "whatsapp_number": None, "excluded": False}),
            # Do-not-chase party who owes a lot and has no number: must be hidden.
            _bill(outstanding=500000, invoice_date="2026-01-01", due_date="2026-02-01",
                  client_id="cx", clients={"name": "DO NOT CHASE", "whatsapp_number": None, "excluded": True}),
        ],
        "tally_receipts": [], "payment_promises": [],
    }
    snap = today_svc.build_today(_DB(store), "b1", {"id": "b1", "business_name": "X"}, today=TODAY)
    chase_ids = [c["client_id"] for c in snap["chase"]]
    assert "cx" not in chase_ids                 # excluded never on the chase list
    assert "c1" in chase_ids
    assert snap["no_number"]["count"] == 1        # only the non-excluded ower counts
    assert snap["chase"][0]["phone"] == ""        # no number -> empty dial string
    # The figure is what there is to collect, the same as the Parties page shows.
    assert snap["outstanding"] == {"total": 90000, "party_count": 1}


def test_build_today_tolerates_empty_shop():
    db = _DB({"bills": [], "tally_receipts": [], "payment_promises": []})
    snap = today_svc.build_today(db, "b1", {"id": "b1", "business_name": "X"}, today=TODAY)
    assert snap["outstanding"]["total"] == 0
    assert snap["chase"] == []
    assert snap["no_number"]["count"] == 0
    assert snap["dso"]["days_stuck"] == 0


def test_expected_and_decisions_are_small_and_honest():
    """Today shows taps SMALL: open ones only, one per customer, five max, and
    "opened but did not tap" as a single count. Decisions list only what the
    owner alone can settle."""
    db = _make_db()
    db.store["pay_link_events"] = [
        {"business_id": "b1", "client_id": "c1", "kind": "tapped", "amount": 5000,
         "note": "INV 71 part", "created_at": "2099-01-01T10:00:00+00:00", "resolved_at": None, "id": "t1"},
        {"business_id": "b1", "client_id": "c1", "kind": "tapped", "amount": 100,
         "note": "", "created_at": "2099-01-01T09:00:00+00:00", "resolved_at": "x", "id": "t0"},
        {"business_id": "b1", "client_id": "c3", "kind": "opened", "amount": 20000,
         "created_at": "2099-01-01T11:00:00+00:00", "resolved_at": None, "id": "o1"},
        {"business_id": "b1", "client_id": "c1", "kind": "opened", "amount": 5000,
         "created_at": "2099-01-01T09:50:00+00:00", "resolved_at": None, "id": "o2"},
    ]
    db.store["payment_promises"] = [
        {"business_id": "b1", "client_id": "c2", "status": "open", "promise_date": "2026-08-01",
         "raw_text": "will pay by 1st"},
    ]
    db.store["pending_receipts"] = [
        {"business_id": "b1", "status": "failed", "party_display": "RAJESH TRADERS", "amount": 999},
    ]
    biz = {"id": "b1", "business_name": "RISHAB TRADING", "setup_problem": None}
    snap = today_svc.build_today(db, "b1", biz, today=TODAY)
    x = snap["expected"]
    assert [i["display"] for i in x["items"]] == ["Rajesh Traders"] or [i["client_id"] for i in x["items"]] == ["c1"]
    assert x["items"][0]["amount"] == 5000 and x["items"][0]["note"] == "INV 71 part"
    assert x["more"] == 0
    assert x["opened_only"] == 1            # c3 opened, c1 opened AND tapped -> not counted
    kinds = [d["kind"] for d in snap["decisions"]]
    assert kinds == ["promise_broken", "post_failed", "no_number"]
    assert "Promised by 01 Aug" in snap["decisions"][0]["text"]
    # never the word "paid" for a tap
    assert "paid" not in str(x).lower()
