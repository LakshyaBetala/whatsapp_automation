"""Read ticks (22 Dec 2026): a reminder that reached the phone but was never opened gets ONE more nudge.

The shop's WhatsApp (wa_service) reports ticks to /webhooks/wa-status; the send paths keep WhatsApp's message id
so the ticks find their row; reminder_sweep.unread_nudge_due decides. Many people switch blue ticks off, so a party
is nudged only if it has opened one of ours before.
"""
from datetime import date

from fastapi.testclient import TestClient

from app.jobs.reminder_sweep import unread_nudge_due

D = date(2026, 12, 22)


def d(n):
    return date.fromordinal(D.toordinal() - n)


def test_unopened_reminder_gets_one_nudge():
    assert unread_nudge_due([(d(20), "read"), (d(3), "delivered")], D)


def test_no_nudge_for_people_who_never_show_blue_ticks():
    assert not unread_nudge_due([(d(20), "delivered"), (d(3), "delivered")], D)


def test_one_tick_means_the_phone_was_off_no_nudge():
    assert not unread_nudge_due([(d(20), "read"), (d(3), "sent")], D)


def test_opened_or_too_fresh_or_too_old_no_nudge():
    assert not unread_nudge_due([(d(20), "read"), (d(3), "read")], D)
    assert not unread_nudge_due([(d(20), "read"), (d(1), "delivered")], D)
    assert not unread_nudge_due([(d(20), "read"), (d(6), "delivered")], D)


def test_never_a_nudge_on_a_nudge():
    # the 3-day-old send came 2 days after the one before it: it IS the nudge
    assert not unread_nudge_due([(d(30), "read"), (d(5), "delivered"), (d(3), "delivered")], D)


class _Q:
    def __init__(self, log, rows=None):
        self.log, self.rows, self.f = log, rows or [], {}

    def select(self, *a, **k): return self
    def limit(self, *a): return self
    def eq(self, k, v): self.f[k] = v; return self
    def in_(self, k, v): self.f[k] = tuple(v); return self
    def update(self, patch): self.patch = patch; return self

    def execute(self):
        class R: pass
        r = R()
        if hasattr(self, "patch"):
            self.log.append((self.patch, dict(self.f)))
            r.data = [{"id": "w1", "message_db_id": "m1"}]
        else:
            r.data = [x for x in self.rows if all(x.get(k) == v for k, v in self.f.items())]
        return r


class _DB:
    def __init__(self, rows=None):
        self.log, self.rows = [], rows or {}

    def table(self, name):
        return _Q(self.log, self.rows.get(name))


def test_ticks_move_only_the_shops_own_messages(monkeypatch):
    from app.main import app
    from app.routers import webhooks
    db = _DB({"businesses": [{"id": "biz-A", "agent_token": "tokA"}]})
    monkeypatch.setattr(webhooks, "get_client", lambda: db)
    c = TestClient(app)
    r = c.post("/webhooks/wa-status", json={"statuses": [{"id": "WA1", "status": "read"}, {"id": "X", "status": "bogus"}]},
               headers={"x-agent-token": "tokA"})
    assert r.json() == {"ok": True, "n": 1}
    assert db.log == [({"delivery_status": "read"}, {"aisensy_message_id": "WA1", "business_id": "biz-A"})]
    assert c.post("/webhooks/wa-status", json={"statuses": [{"id": "WA1", "status": "read"}]},
                  headers={"x-agent-token": "nope"}).json() == {"ok": False}


def test_a_confirmed_send_keeps_whatsapps_id(monkeypatch):
    from app.services import markers, outbox
    monkeypatch.setattr(markers, "settle", lambda *a, **k: None)
    monkeypatch.setattr(outbox, "_cleanup_pdf", lambda *a, **k: None)
    db = _DB()
    assert outbox.ack(db, "biz-A", "w1", "sent", message_id="3EB0ABC")
    assert ({"delivery_status": "sent", "aisensy_message_id": "3EB0ABC"}, {"id": "m1"}) in db.log


def test_a_customer_who_ignores_every_reminder_is_a_call_for_the_owner():
    from app.services.followup import is_silent
    assert is_silent(["read", "delivered", "read"], paid=False, promised=False)
    assert not is_silent(["read", "delivered"], paid=False, promised=False)              # too few yet
    assert not is_silent(["sent", "sent", "delivered"], paid=False, promised=False)      # phone off: not ignoring
    assert not is_silent(["read", "read", "read"], paid=True, promised=False)            # paid something
    assert not is_silent(["read", "read", "read"], paid=False, promised=True)            # gave a date


def test_only_money_within_a_week_of_a_reminder_is_called_asvas():
    from datetime import date as D
    from decimal import Decimal
    from app.services.proof import attribute
    sends = [("a", D(2026, 12, 1)), ("b", D(2026, 11, 1))]
    rec = [("a", D(2026, 12, 6), 1000), ("a", D(2026, 12, 20), 500),      # 5 days after: counted; 19 days: not
           ("b", D(2026, 12, 3), 700), ("c", D(2026, 12, 3), 900),        # a month after; never reminded
           ("a", D(2026, 11, 30), 50)]                                    # paid BEFORE the reminder: not ours
    got = attribute(rec, sends)
    assert got == {"amount": Decimal(1000), "customers": 1, "payments": 1, "followup": Decimal(0), "days": 5}
    twice = attribute([("a", D(2026, 12, 12), 400)], sends + [("a", D(2026, 12, 10)), ("a", D(2026, 12, 10))])
    assert twice["followup"] == 400 and twice["days"] == 2                 # the second reminder brought it; same-day sends are one


def test_report_card_claims_only_attributed_money(monkeypatch):
    from decimal import Decimal
    from app.services import proof, report_card
    base = {"month": "December", "recovered_this_month": Decimal(5000), "recovered_last_month": Decimal(0),
            "outstanding": Decimal(9000)}
    monkeypatch.setattr(report_card, "_payments_count", lambda *a, **k: 3)
    monkeypatch.setattr(proof, "build_proof", lambda *a, **k: dict(base, after_reminder={"amount": Decimal(1200), "customers": 2}))
    card = report_card.build_card(None, "b", "Shop")
    assert "within a week of an ASVA reminder" in card and "1,200" in card and "helped" not in card
    monkeypatch.setattr(proof, "build_proof", lambda *a, **k: dict(base, after_reminder={"amount": Decimal(0)}))
    assert "helped" not in report_card.build_card(None, "b", "Shop")
