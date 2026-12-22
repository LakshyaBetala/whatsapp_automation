"""Reminders from the shop's own e-mail (23 Dec 2026, migration 078): checked, kept locked, used only for its mail."""
import smtplib

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.routers import admin, mailbox
from app.services import mailer

client = TestClient(app)


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setattr(settings, "mailbox_key", Fernet.generate_key().decode())
    monkeypatch.setattr(settings, "mail_from", "")                     # ASVA's relay is off: only the shop's box
    mailbox._tries.clear()


@pytest.fixture
def smtp(monkeypatch):
    seen = {"logins": [], "sent": [], "refuse": False}

    class SMTP:
        def __init__(self, host, port, timeout):
            seen["host"] = host

        def starttls(self, context):
            pass

        def login(self, u, p):
            if seen["refuse"]:
                raise smtplib.SMTPAuthenticationError(535, b"no")
            seen["logins"].append((u, p))

        def send_message(self, msg):
            seen["sent"].append(msg)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    monkeypatch.setattr(mailer.smtplib, "SMTP", SMTP)
    return seen


class DB:
    def __init__(self):
        self.row, self.updates = {"business_name": "Rishab Trading", "mailbox_user": None}, []

    def table(self, name):
        return self

    def select(self, *a):
        return self

    def update(self, row):
        self.updates.append(row)
        self.row.update(row)
        return self

    def eq(self, *a):
        return self

    def limit(self, n):
        return self

    def execute(self):
        return type("R", (), {"data": [dict(self.row)]})()


@pytest.fixture
def shop(monkeypatch, key):
    db = DB()
    monkeypatch.setattr(mailbox, "require_db", lambda: db)
    monkeypatch.setattr(admin, "_biz_by_token", lambda t: {"id": "b1", "business_name": "Rishab Trading"})
    return db


def test_a_locked_password_opens_only_with_the_key(key, monkeypatch):
    cfg = {"mailbox_user": "rishab@gmail.com", "mailbox_pass": mailer.seal("abcd efgh")}
    assert "abcd" not in cfg["mailbox_pass"]
    assert mailer.box_of(cfg) == {"user": "rishab@gmail.com", "password": "abcd efgh", "host": "smtp.gmail.com", "port": 587}
    assert mailer.can_send(cfg) and not mailer.can_send({})
    monkeypatch.setattr(settings, "mailbox_key", Fernet.generate_key().decode())   # key changed: connect again
    assert mailer.box_of(cfg) is None


def test_a_reminder_goes_from_the_shops_own_address(key, smtp):
    box = {"user": "rishab@gmail.com", "password": "pw", "host": "smtp.gmail.com", "port": 587}
    assert mailer.send("buyer@example.com", "s", "t", "<p>h</p>", "Rishab Trading", "other@x.com", None, box)
    m = smtp["sent"][0]
    assert m["From"] == "Rishab Trading <rishab@gmail.com>" and m["Reply-To"] is None
    assert smtp["logins"] == [("rishab@gmail.com", "pw")] and smtp["host"] == "smtp.gmail.com"
    assert not mailer.send("buyer@example.com", "s", "t", "h", "Shop")              # no box, no relay: nothing


def test_connect_checks_locks_and_sends_a_test_mail(shop, smtp):
    page = client.post("/admin/mailbox", data={"token": "t", "user": "Rishab@Gmail.com", "password": "abcd efgh ijkl mnop"}).text
    assert "Reminders go from rishab@gmail.com" in page and "test mail" in page
    saved = shop.updates[-1]
    assert saved["mailbox_host"] == "smtp.gmail.com" and "abcd" not in saved["mailbox_pass"]
    assert mailer.box_of(saved)["password"] == "abcdefghijklmnop"                       # Google's spaces dropped
    assert smtp["sent"][-1]["To"] == "rishab@gmail.com"
    page = client.post("/admin/mailbox/remove", data={"token": "t"}).text
    assert shop.updates[-1]["mailbox_pass"] is None and "Send reminders from your own e-mail" in page


def test_a_wrong_password_saves_nothing_and_tries_are_limited(shop, smtp):
    smtp["refuse"] = True
    form = {"token": "t", "user": "rishab@gmail.com", "password": "wrong"}
    assert "not right" in client.post("/admin/mailbox", data=form).text and not shop.updates
    for _ in range(mailbox.TRIES_AN_HOUR - 1):
        client.post("/admin/mailbox", data=form)
    assert "Too many tries" in client.post("/admin/mailbox", data=form).text
    assert len(smtp["logins"]) == 0


def test_an_unknown_provider_needs_its_server(shop, smtp):
    page = client.post("/admin/mailbox", data={"token": "t", "user": "a@myshop.in", "password": "x"}).text
    assert "mail server" in page and not shop.updates
    page = client.post("/admin/mailbox", data={"token": "t", "user": "a@myshop.in", "password": "x",
                                               "host": "smtp.myshop.in"}).text
    assert "Reminders go from a@myshop.in" in page and smtp["host"] == "smtp.myshop.in"
    bad = client.post("/admin/mailbox", data={"token": "t", "user": "a@b.in", "password": "x", "host": "<script>"}).text
    assert "Write your mail server" in bad and "&lt;script" not in bad


def test_the_mail_server_box_shows_only_for_an_unknown_provider(shop):
    page = client.get("/admin/mailbox?token=t").text
    assert '<div id="hostrow" hidden>' in page and 'name="host"' in page   # still posted when shown
    assert '"gmail.com"' in page and '"rediffmail.com"' in page             # the list the page checks against
