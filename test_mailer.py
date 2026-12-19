"""Email reminders (20 Dec 2026): ASVA's mail domain, the shop's name and Reply-To; nothing breaks before migration 072."""
import asyncio

import pytest

from app.config import settings
from app.services import mailer


@pytest.fixture
def mail_on(monkeypatch):
    monkeypatch.setattr(settings, "mail_from", "reminders@mail.tryasva.com")
    monkeypatch.setattr(settings, "mail_smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "mail_smtp_port", 587)
    monkeypatch.setattr(settings, "mail_smtp_user", "u")
    monkeypatch.setattr(settings, "mail_smtp_pass", "p")
    sent = []

    class SMTP:
        def __init__(self, host, port, timeout):
            sent.append({"host": host, "port": port})

        def starttls(self, context):
            sent[-1]["tls"] = True

        def login(self, u, p):
            sent[-1]["login"] = u

        def send_message(self, msg):
            sent[-1]["msg"] = msg

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    monkeypatch.setattr(mailer.smtplib, "SMTP", SMTP)
    return sent


BILLS = [{"invoice_number": "2627RTC0279", "invoice_date": "2026-11-02", "outstanding": 12000},
         {"invoice_number": "2627RTC0283", "invoice_date": "2026-12-01", "outstanding": 3500}]


def test_the_mail_lists_every_bill_one_total_and_the_pay_button():
    subject, text, html = mailer.build("Rishab Trading", "Mataji Electrical", BILLS, 15500, 48, "https://pay/x")
    assert subject == "Payment reminder from Rishab Trading: Rs 15,500 due"
    assert "2627RTC0279" in text and "Total due: Rs 15,500" in text and "https://pay/x" in text
    assert "oldest 48 days" in text and "Reply to this mail to reach Rishab Trading" in text
    assert "Pay Rs 15,500" in html and "<script" not in mailer.build("<script>", "x", BILLS, 1, 0)[2]


def test_sent_as_the_shop_with_replies_to_the_shop(mail_on):
    assert mailer.send("buyer@example.com", "s", "t", "<p>h</p>", "Rishab Trading", "rishab@gmail.com")
    m = mail_on[0]["msg"]
    assert m["From"] == "Rishab Trading <reminders@mail.tryasva.com>" and m["Reply-To"] == "rishab@gmail.com"
    assert m["To"] == "buyer@example.com" and mail_on[0]["tls"] and mail_on[0]["login"] == "u"


def test_nothing_is_sent_when_off_or_the_address_is_bad(mail_on, monkeypatch):
    assert not mailer.send("not-an-email", "s", "t", "h", "Shop")
    assert not asyncio.run(mailer.send_reminder({"id": "b", "business_name": "S"}, {"email_reminders": False},
                                                {"id": "c", "name": "C"}, "c@example.com", BILLS, 1, 0))
    monkeypatch.setattr(settings, "mail_from", "")
    assert not mailer.configured() and not mailer.send("buyer@example.com", "s", "t", "h", "Shop")
    assert mail_on == []


def test_before_migration_072_the_lookups_find_nothing(mail_on):
    class DB:
        def table(self, name):
            raise RuntimeError('column clients.email does not exist')
    assert mailer.emails_for(DB(), ["b1"]) == {} and mailer.shops(DB(), ["b1"]) == {}


def test_a_reminder_goes_with_the_pay_link_when_the_shop_takes_upi(mail_on, monkeypatch):
    from app.services import upi
    monkeypatch.setattr(upi, "pay_page_url", lambda biz, amt, ref, client_id=None: f"https://pay/{biz}/{amt}/{ref}")
    ok = asyncio.run(mailer.send_reminder({"id": "b1", "business_name": "Rishab", "upi_vpa": "r@upi"},
                                          {"reply_email": "r@gmail.com"}, {"id": "c1", "name": "Mataji"},
                                          "m@example.com", BILLS, 15500, 48))
    assert ok and "https://pay/b1/15500/2 bills" in mail_on[0]["msg"].get_body(("plain",)).get_content()


def test_the_connector_reads_the_ledger_email():
    from tally_agent.tally_xml import parse_masters
    xml = ("<ENVELOPE><LEDGER NAME='Mataji'><PARENT>Sundry Debtors</PARENT><OPENINGBALANCE>-100</OPENINGBALANCE>"
           "<EMAIL>Accounts@Mataji.in; other@x.com</EMAIL></LEDGER>"
           "<LEDGER NAME='Arvind'><PARENT>Sundry Debtors</PARENT><EMAIL>not an email</EMAIL></LEDGER></ENVELOPE>")
    got = {d["name"]: d["email"] for d in parse_masters(xml, {"Sundry Debtors"})}
    assert got == {"Mataji": "accounts@mataji.in", "Arvind": None}


def test_sync_copies_changed_emails_and_survives_a_missing_column():
    from app.routers.tally import TallyDebtor, _sync_emails
    debtors = [TallyDebtor(name="A", opening_balance=0, email="A@x.com"),
               TallyDebtor(name="B", opening_balance=0, email="b@x.com"),
               TallyDebtor(name="C", opening_balance=0)]
    updates = []

    class Q:
        def __init__(self, rows): self.rows = rows
        def select(self, *a): return self
        def eq(self, k, v):
            if k == "id": updates.append((self.patch, v))
            return self
        def range(self, *a): return self
        def update(self, patch): self.patch = patch; return self
        def execute(self): return type("R", (), {"data": self.rows})()

    class DB:
        def __init__(self, rows): self.rows = rows
        def table(self, name):
            if self.rows is None:
                raise RuntimeError("column clients.email does not exist")
            return Q(self.rows)

    errors = []
    _sync_emails(DB([{"id": 1, "email": None}, {"id": 2, "email": "b@x.com"}]), "biz", debtors,
                 {"A": 1, "B": 2, "C": 3}, errors)
    assert updates == [({"email": "a@x.com"}, 1)] and errors == []
    _sync_emails(DB(None), "biz", debtors, {"A": 1}, errors)
    assert errors == []


def test_accounts_save_checks_the_reply_email(monkeypatch):
    import pytest
    from fastapi import HTTPException
    from app.routers import admin
    saved = []

    class DB:
        def table(self, n): return self
        def update(self, u): saved.append(u); return self
        def eq(self, *a): return self
        def execute(self): return None
    monkeypatch.setattr(admin, "_biz_by_token", lambda t: {"id": "b1"})
    monkeypatch.setattr(admin, "require_db", lambda: DB())
    with pytest.raises(HTTPException):
        admin.admin_accounts_save(admin.AccountsPayload(token="t", reply_email="nope"))
    admin.admin_accounts_save(admin.AccountsPayload(token="t", reply_email=" Shop@Gmail.com ", email_reminders=False))
    assert saved == [{"reply_email": "shop@gmail.com", "email_reminders": False}]


def test_a_plan_without_whatsapp_sends_the_same_message_by_mail(mail_on, monkeypatch):
    """Lite on 2026-12b: 0 WhatsApp messages. The bill still reaches a customer with an address, PDF attached."""
    from unittest.mock import MagicMock
    from app.models import Plan
    from app.services import whatsapp
    db = MagicMock()
    db.table().select().eq().limit().execute.return_value.data = [{"business_name": "Rishab Trading"}]
    monkeypatch.setattr(whatsapp, "require_db", lambda: db)
    monkeypatch.setattr(whatsapp, "_quota_row", lambda d, b: {"price_version": "2026-12by", "subscription_status": "active"})
    async def denied(biz, plan, limit):
        assert limit == 0
        return {"allowed": False, "source": "none"}
    monkeypatch.setattr(whatsapp, "_check_usage_and_increment", denied)
    from app.services import subscription
    monkeypatch.setattr(subscription, "free_pilot_active", lambda *a: False)
    monkeypatch.setattr(mailer, "emails_for", lambda d, b: {"c1": "buyer@example.com"})
    monkeypatch.setattr(mailer, "shops", lambda d, b: {})
    def go(cid):
        return asyncio.run(whatsapp.send_message(business_id="b1", to_number="", message_text="*Bill 279* <b>", plan=Plan.starter,
                                                 client_id=cid, pdf_base64="JVBERg==", pdf_filename="279.pdf"))
    r = go("c1")
    assert r["sent"] and r["by"] == "email"
    m = mail_on[0]["msg"]
    assert m["Subject"] == "Bill from Rishab Trading" and [a.get_filename() for a in m.iter_attachments()] == ["279.pdf"]
    assert "Bill 279 <b>" in m.get_body(("plain",)).get_content() and "&lt;b&gt;" in m.get_body(("html",)).get_content()
    assert go("c2") == {"sent": False, "reason": "no_email"} and len(mail_on) == 1


def test_ai_reads_do_not_stop_on_the_email_plan():
    from app.services import ai_budget
    assert ai_budget.monthly_limit({"plan": "starter", "price_version": "2026-12by"}) >= 300
