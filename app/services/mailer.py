"""Email reminders (20 Dec 2026): the same consolidated reminder as WhatsApp, to a customer's email from Tally.

Sent from ASVA's mail domain (settings.mail_from, e.g. reminders@mail.tryasva.com) with the SHOP's name as the
sender and the shop's own email as Reply-To, so a customer's reply lands with the shop, not with ASVA. Plain SMTP,
so any provider works (Amazon SES, Zoho ZeptoMail, Brevo): MAIL_SMTP_HOST / _PORT / _USER / _PASS and MAIL_FROM.
Off until MAIL_FROM is set. Needs migration 072 (clients.email, businesses.reply_email / email_reminders): before
it, the lookups below find nothing and nothing is emailed - the sweep never breaks for a missing column.

shortcut: sending from the shop's OWN Gmail (OAuth, gmail.send) needs Google's app review; this is the first step.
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
    return bool((settings.mail_from or "").strip() and (settings.mail_smtp_host or "").strip())


def valid(email: str | None) -> bool:
    return bool(email) and len(email) <= 254 and bool(_EMAIL.match(email.strip()))


def emails_for(db, business_ids) -> dict:
    """{client_id: email} for these shops' customers who have a valid email (from Tally). {} before migration 072."""
    if not configured() or not business_ids:
        return {}
    try:
        rows = (db.table("clients").select("id, email").in_("business_id", list(business_ids))
                .not_.is_("email", "null").execute().data or [])
    except Exception:                                    # column not there yet: no email reminders
        return {}
    return {r["id"]: r["email"].strip() for r in rows if valid(r.get("email"))}


def shops(db, business_ids) -> dict:
    """{business_id: {"reply_email", "email_reminders"}}; a shop not listed has email reminders on, no Reply-To."""
    if not configured() or not business_ids:
        return {}
    try:
        rows = (db.table("businesses").select("id, reply_email, email_reminders")
                .in_("id", list(business_ids)).execute().data or [])
    except Exception:
        return {}
    return {r["id"]: r for r in rows}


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


def send(to: str, subject: str, text: str, html: str, from_name: str, reply_to: str = "",
         pdf: tuple | None = None) -> bool:
    """One mail over SMTP (STARTTLS, or SSL on 465). False on any failure; never raises."""
    if not configured() or not valid(to):
        return False
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr((from_name[:70], settings.mail_from.strip()))
    msg["To"] = to.strip()
    if valid(reply_to):
        msg["Reply-To"] = reply_to.strip()
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    if pdf:
        msg.add_attachment(base64.b64decode(pdf[1]), maintype="application", subtype="pdf", filename=pdf[0])
    try:
        port = int(settings.mail_smtp_port or 587)
        ctx = ssl.create_default_context()
        if port == 465:
            server = smtplib.SMTP_SSL(settings.mail_smtp_host, port, timeout=20, context=ctx)
        else:
            server = smtplib.SMTP(settings.mail_smtp_host, port, timeout=20)
            server.starttls(context=ctx)
        with server:
            if settings.mail_smtp_user:
                server.login(settings.mail_smtp_user, settings.mail_smtp_pass)
            server.send_message(msg)
        return True
    except Exception as e:
        log.warning("Email to customer failed (%s)", type(e).__name__)
        return False


async def send_instead(db, business_id: str, client_id: str | None, message: str,
                       pdf_base64: str | None = None, pdf_name: str | None = None) -> dict:
    """A customer's WhatsApp message sent by e-mail, for a plan without WhatsApp. Same answer shape as send_message."""
    to, cfg, shop = None, {}, "Your supplier"
    if client_id and configured():
        to = emails_for(db, [business_id]).get(client_id)
        cfg = shops(db, [business_id]).get(business_id, {})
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
                                 (pdf_name or "bill.pdf", pdf_base64) if pdf_base64 else None)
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
    ok = await asyncio.to_thread(send, email, subject, text, html, shop, shop_cfg.get("reply_email") or "")
    if ok:
        log.info("Email reminder sent for %s", biz.get("id"))
    return ok
