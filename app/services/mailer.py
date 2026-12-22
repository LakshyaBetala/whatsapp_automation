"""Email reminders (20 Dec 2026): the same consolidated reminder as WhatsApp, to a customer's email from Tally.

Sent from the SHOP's own mailbox when the owner connected it (23 Dec 2026, migration 078, routers/mailbox.py:
an app password, kept encrypted), so customers see the shop's address and reply to it. Otherwise from ASVA's
relay (settings.mail_from, e.g. reminders@mail.tryasva.com) with the shop's name and its email as Reply-To.
Plain SMTP, so any provider works: MAIL_SMTP_HOST / _PORT / _USER / _PASS and MAIL_FROM. A shop with neither sends
no mail. Needs migration 072 (clients.email, businesses.reply_email / email_reminders): before it, the lookups below
find nothing and nothing is emailed - the sweep never breaks for a missing column.

shortcut: an app password, not Google sign-in (gmail.send needs Google's app review); upgrade once there are
enough shops to justify the review.
"""
from __future__ import annotations

import asyncio
import base64
import logging
import re
import smtplib
import ssl
from decimal import Decimal
from email.message import EmailMessage
from email.utils import formataddr
from html import escape

from app.config import settings
from app.services import names

log = logging.getLogger(__name__)
_EMAIL = re.compile(r"^[A-Za-z0-9._%+'-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def configured() -> bool:
    """ASVA's own relay is set up."""
    return bool((settings.mail_from or "").strip() and (settings.mail_smtp_host or "").strip())


# The common Indian providers; any other is typed by the owner (routers/mailbox.py).
HOSTS = {"gmail.com": "smtp.gmail.com", "googlemail.com": "smtp.gmail.com", "yahoo.com": "smtp.mail.yahoo.com",
         "yahoo.in": "smtp.mail.yahoo.com", "yahoo.co.in": "smtp.mail.yahoo.com", "zoho.com": "smtp.zoho.com",
         "zohomail.in": "smtp.zoho.in", "rediffmail.com": "smtp.rediffmail.com"}


def host_for(email: str) -> str:
    return HOSTS.get((email or "").rsplit("@", 1)[-1].strip().lower(), "")


def _lock():
    key = (settings.mailbox_key or "").strip()
    if not key:
        return None
    try:
        from cryptography.fernet import Fernet
        return Fernet(key.encode())
    except Exception as e:                               # library missing or a bad key: own mailboxes off, never a crash
        log.warning("mailbox lock unavailable (%s)", type(e).__name__)
        return None


def seal(password: str) -> str:
    return _lock().encrypt(password.encode()).decode()


def box_of(cfg: dict) -> dict | None:
    """The shop's own mailbox {"user", "password", "host", "port"}, or None (not connected, or not unlockable)."""
    user, sealed, lock = (cfg or {}).get("mailbox_user"), (cfg or {}).get("mailbox_pass"), _lock()
    if not (user and sealed and lock):
        return None
    try:
        password = lock.decrypt(sealed.encode()).decode()
    except Exception:                                    # the key changed: the owner connects again
        return None
    return {"user": user, "password": password, "host": cfg.get("mailbox_host") or host_for(user),
            "port": int(cfg.get("mailbox_port") or 587)}


def can_send(cfg: dict) -> bool:
    """This shop's reminders can go by mail: its own mailbox, or ASVA's relay."""
    return bool(box_of(cfg)) or configured()


def valid(email: str | None) -> bool:
    return bool(email) and len(email) <= 254 and bool(_EMAIL.match(email.strip()))


def emails_for(db, business_ids) -> dict:
    """{client_id: email} for these shops' customers who have a valid email (from Tally). {} before migration 072.
    Callers pass only shops that can_send."""
    if not business_ids:
        return {}
    try:
        rows = (db.table("clients").select("id, email").in_("business_id", list(business_ids))
                .not_.is_("email", "null").execute().data or [])
    except Exception:                                    # column not there yet: no email reminders
        return {}
    return {r["id"]: r["email"].strip() for r in rows if valid(r.get("email"))}


def shops(db, business_ids) -> dict:
    """{business_id: {"reply_email", "email_reminders", "mailbox_*"}}; a shop not listed has email reminders on, no
    Reply-To, no mailbox of its own."""
    if not business_ids:
        return {}
    for cols in ("id, reply_email, email_reminders, mailbox_user, mailbox_pass, mailbox_host, mailbox_port",
                 "id, reply_email, email_reminders"):             # before migration 078
        try:
            rows = db.table("businesses").select(cols).in_("id", list(business_ids)).execute().data or []
            return {r["id"]: r for r in rows}
        except Exception:
            continue
    return {}


def _inr(v) -> str:
    from app.services.templates import inr_digits
    try:
        return "Rs " + inr_digits(Decimal(str(v)))
    except Exception:
        return f"Rs {v}"


def build(shop: str, customer: str, bills: list, total, oldest_days: int, pay_url: str = "") -> tuple:
    """(subject, text, html) for one customer's reminder: every open bill, one total, one pay button."""
    subject = f"Payment reminder from {shop}: {_inr(total)} due"
    rows = [(str(b.get("invoice_number") or "-"), str(b.get("invoice_date") or "")[:10],
             _inr(b.get("outstanding") if b.get("outstanding") is not None else b.get("amount"))) for b in bills]
    late = f", the oldest {oldest_days} days old" if oldest_days and oldest_days > 0 else ""
    text = "\n".join(
        [f"Dear {customer},", "", f"This is a gentle reminder from {shop}: {_inr(total)} is due on "
         f"{len(bills)} bill{'s' if len(bills) != 1 else ''}{late}.", ""]
        + [f"  Bill {n}  {d}  {a}" for n, d, a in rows]
        + ["", f"Total due: {_inr(total)}"]
        + ([f"Pay online (UPI, GPay, PhonePe or bank transfer): {pay_url}"] if pay_url else [])
        + ["", "If you have already paid, thank you, and please ignore this mail.",
           f"Reply to this mail to reach {shop}.", "", f"Regards,\n{shop}"])
    trs = "".join(f"<tr><td style='padding:8px 0;border-bottom:1px solid #eee'>Bill {escape(n)}</td>"
                  f"<td style='padding:8px 0;border-bottom:1px solid #eee;color:#777'>{escape(d)}</td>"
                  f"<td style='padding:8px 0;border-bottom:1px solid #eee;text-align:right'>{escape(a)}</td></tr>"
                  for n, d, a in rows)
    button = (f"<p style='margin:24px 0'><a href='{escape(pay_url, quote=True)}' style='background:#0a7d33;"
              f"color:#fff;text-decoration:none;padding:12px 22px;border-radius:8px;font-weight:600;"
              f"display:inline-block'>Pay {escape(_inr(total))}</a></p>") if pay_url else ""
    html = (f"<!doctype html><html><body style='margin:0;background:#f6f6f4'>"
            f"<div style='max-width:560px;margin:0 auto;padding:28px 20px;font-family:-apple-system,Segoe UI,"
            f"Helvetica,Arial,sans-serif;color:#222;line-height:1.55'>"
            f"<div style='background:#fff;border:1px solid #e8e8e4;border-radius:12px;padding:28px'>"
            f"<p style='margin:0 0 4px;color:#777;font-size:13px'>{escape(shop)}</p>"
            f"<h1 style='margin:0 0 16px;font-size:22px'>{escape(_inr(total))} due</h1>"
            f"<p>Dear {escape(customer)},</p><p>This is a gentle reminder: {escape(_inr(total))} is due on "
            f"{len(bills)} bill{'s' if len(bills) != 1 else ''}{escape(late)}.</p>"
            f"<table style='width:100%;border-collapse:collapse;font-size:14px'>{trs}"
            f"<tr><td style='padding:10px 0;font-weight:700'>Total</td><td></td>"
            f"<td style='padding:10px 0;text-align:right;font-weight:700'>{escape(_inr(total))}</td></tr></table>"
            f"{button}<p style='color:#555;font-size:14px'>If you have already paid, thank you, and please "
            f"ignore this mail. Reply to this mail to reach {escape(shop)}.</p>"
            f"<p>Regards,<br>{escape(shop)}</p></div>"
            f"<p style='color:#aaa;font-size:12px;text-align:center'>Sent for {escape(shop)} by ASVA</p>"
            f"</div></body></html>")
    return subject, text, html


def _smtp(host: str, port: int, user: str, password: str, msg: EmailMessage | None) -> None:
    """Log in (STARTTLS, or SSL on 465) and send msg; msg None = only check the login. Raises on failure."""
    ctx = ssl.create_default_context()
    if port == 465:
        server = smtplib.SMTP_SSL(host, port, timeout=20, context=ctx)
    else:
        server = smtplib.SMTP(host, port, timeout=20)
        server.starttls(context=ctx)
    with server:
        if user:
            server.login(user, password)
        if msg is not None:
            server.send_message(msg)


def check_box(user: str, password: str, host: str, port: int = 587) -> str | None:
    """None when the mailbox lets us in, else what to tell the owner."""
    try:
        _smtp(host, port, user, password, None)
        return None
    except smtplib.SMTPAuthenticationError:
        return "The e-mail or the app password is not right."
    except Exception as e:
        log.info("mailbox check failed (%s)", type(e).__name__)
        return f"Could not reach {host}. Check the server name."


def send(to: str, subject: str, text: str, html: str, from_name: str, reply_to: str = "",
         pdf: tuple | None = None, box: dict | None = None) -> bool:
    """One mail: from the shop's own mailbox (box) or ASVA's relay. False on any failure; never raises."""
    if not valid(to) or not (box or configured()):
        return False
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr((from_name[:70], box["user"] if box else settings.mail_from.strip()))
    msg["To"] = to.strip()
    if valid(reply_to) and not box:                      # from their own address, replies reach them anyway
        msg["Reply-To"] = reply_to.strip()
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    if pdf:
        msg.add_attachment(base64.b64decode(pdf[1]), maintype="application", subtype="pdf", filename=pdf[0])
    try:
        if box:
            _smtp(box["host"], box["port"], box["user"], box["password"], msg)
        else:
            _smtp(settings.mail_smtp_host, int(settings.mail_smtp_port or 587), settings.mail_smtp_user,
                  settings.mail_smtp_pass, msg)
        return True
    except Exception as e:
        log.warning("Email to customer failed (%s)", type(e).__name__)
        return False


async def send_instead(db, business_id: str, client_id: str | None, message: str,
                       pdf_base64: str | None = None, pdf_name: str | None = None) -> dict:
    """A customer's WhatsApp message sent by e-mail, for a plan without WhatsApp. Same answer shape as send_message."""
    to, cfg, shop = None, {}, "Your supplier"
    if client_id:
        cfg = shops(db, [business_id]).get(business_id, {})
        to = emails_for(db, [business_id]).get(client_id) if can_send(cfg) else None
        rows = db.table("businesses").select("business_name").eq("id", business_id).limit(1).execute().data or []
        shop = names.clean_business((rows[0] if rows else {}).get("business_name") or "") or shop
    if not to or cfg.get("email_reminders") is False:
        return {"sent": False, "reason": "no_email"}
    text = re.sub(r"(?<!\w)\*([^*\n]+)\*(?!\w)", r"\1", message)          # WhatsApp's *bold*
    body = re.sub(r"(https://[^\s<]+)", r"<a href='\1'>\1</a>", escape(text, quote=True)).replace("\n", "<br>")
    page = (f"<!doctype html><html><body style='font-family:Segoe UI,Helvetica,Arial,sans-serif;color:#222;"
            f"line-height:1.55;max-width:560px;margin:0 auto;padding:24px'>{body}"
            f"<p style='color:#777;font-size:13px'>Reply to this mail to reach {escape(shop)}.</p></body></html>")
    subject = f"{'Bill' if pdf_base64 else 'Message'} from {shop}"
    ok = await asyncio.to_thread(send, to, subject, text, page, shop, cfg.get("reply_email") or "",
                                 (pdf_name or "bill.pdf", pdf_base64) if pdf_base64 else None, box_of(cfg))
    return {"sent": ok, "by": "email", "message_id": None, "delivery_status": "sent" if ok else "failed",
            "reason": None if ok else "send_failed", "db_id": None}


async def send_reminder(biz: dict, shop_cfg: dict, client: dict, email: str, bills: list, total,
                        oldest_days: int) -> bool:
    """The customer's reminder by email, if the shop has it on. True when sent."""
    if shop_cfg.get("email_reminders") is False or not valid(email):
        return False
    shop = (biz.get("business_name") or "Your supplier").strip()
    pay_url = ""
    if (biz.get("upi_vpa") or "").strip():
        try:
            from app.services import upi
            ref = str(bills[0].get("invoice_number") or "").strip() if len(bills) == 1 else f"{len(bills)} bills"
            pay_url = upi.pay_page_url(biz["id"], total, ref, client_id=client.get("id"))
        except Exception:
            pay_url = ""
    subject, text, html = build(shop, client.get("name") or "Customer", bills, total, oldest_days, pay_url)
    ok = await asyncio.to_thread(send, email, subject, text, html, shop, shop_cfg.get("reply_email") or "", None,
                                 box_of(shop_cfg))
    if ok:
        log.info("Email reminder sent for %s", biz.get("id"))
    return ok
