"""WhatsApp Cloud API transport for shops connected through Embedded Signup.

Outside a customer's 24-hour reply window WhatsApp only delivers approved
templates, so every customer-facing send here is a UTILITY template with fixed
wording and short single-line fields - never free text, never a discount or a
closing line (either would make it MARKETING at about 7x the price). The two
templates are created in each shop's own WhatsApp account at signup.

Calls use ASVA's own system user token (settings.meta_system_user_token), given
MANAGE on the shop's account at signup; no shop token is stored. Only used when
settings.meta_signup_enabled is on and the shop has a wa_cloud_accounts row.
"""
from __future__ import annotations

import base64
import logging
import re
from datetime import date
from typing import Optional

import httpx

from app.config import settings

log = logging.getLogger(__name__)

GRAPH = "https://graph.facebook.com"
LANG = "en"
MAX_MEDIA = 5 * 1024 * 1024

REMINDER = "asva_payment_reminder"
NEW_BILL = "asva_new_bill"
TEMPLATES = {
    REMINDER: ("Dear {{1}}, a payment reminder from {{2}}. {{3}} is outstanding on {{4}}. "
               "{{5}} Once paid, kindly reply PAID. Thank you.",
               ["Sharma Traders", "Gupta Electricals", "₹18,400", "invoice 4021 (12 days)",
                "Pay online (UPI or bank transfer): https://app.tryasva.com/pay/abc"]),
    NEW_BILL: ("Dear {{1}}, {{2}} has sent you {{3}}. Your total outstanding is {{4}}. "
               "{{5}} Thank you.",
               ["Sharma Traders", "Gupta Electricals", "bill 4021 for ₹18,400", "₹18,400",
                "Pay online (UPI or bank transfer): https://app.tryasva.com/pay/abc"]),
}


def clean(value) -> str:
    """WhatsApp refuses template fields with new lines, tabs or more than four
    spaces in a row, and empty fields."""
    text = re.sub(r"[\r\n\t]+", " ", str(value or "")).strip()
    text = re.sub(r" {4,}", "   ", text)
    return text[:900] or "-"


# ── the fields for each template ──────────────────────────────────────────
def reminder_params(name: str, shop: str, total_text: str, bills: list[dict],
                    pay_line: str, today: Optional[date] = None) -> list[str]:
    from app.services.templates import days_late, due_status
    today = today or date.today()
    if len(bills) == 1:
        what = f"invoice {bills[0].get('invoice_number') or '-'} ({due_status(bills[0], today)})"
    else:
        worst = max(bills, key=lambda b: days_late(b, today))
        what = f"{len(bills)} invoices, the oldest {due_status(worst, today)}"
    return [clean(v) for v in (name, shop, total_text, what, pay_line)]


def bill_params(name: str, shop: str, bills: list[dict], total_text: str,
                pay_line: str) -> list[str]:
    from app.services.templates import inr
    what = (f"bill {bills[0].get('invoice_number') or '-'} for {inr(bills[0].get('amount') or 0)}"
            if len(bills) == 1 else f"{len(bills)} new bills")
    return [clean(v) for v in (name, shop, what, total_text, pay_line)]


# ── the shop's account ─────────────────────────────────────────────────────
def account_for(db, business_id: str) -> Optional[dict]:
    """The shop's Cloud API account, or None (also before migration 065 exists)."""
    try:
        rows = (db.table("wa_cloud_accounts").select("waba_id, phone_number_id, status")
                .eq("business_id", business_id).limit(1).execute()).data or []
    except Exception:
        return None
    return rows[0] if rows and rows[0].get("status") == "connected" else None


def _auth() -> dict:
    return {"Authorization": f"Bearer {settings.meta_system_user_token}"}


def _error(resp) -> str:
    try:
        return str((resp.json().get("error") or {}).get("message") or resp.status_code)[:200]
    except Exception:
        return f"HTTP {resp.status_code}"


async def provision_templates(http, waba_id: str, token: str) -> dict:
    """Create ASVA's templates in a shop's account. Meta reviews each one; an
    existing template is fine. Never raises - signup must not fail on this."""
    out = {}
    for name, (body, example) in TEMPLATES.items():
        try:
            r = await http.post(f"{GRAPH}/{settings.meta_graph_version}/{waba_id}/message_templates",
                                headers={"Authorization": f"Bearer {token}"},
                                json={"name": name, "language": LANG, "category": "UTILITY",
                                      "components": [{"type": "BODY", "text": body,
                                                      "example": {"body_text": [example]}}]})
            out[name] = "submitted" if r.status_code == 200 else _error(r)
        except Exception as e:
            out[name] = f"error: {e}"
    log.info("Templates for %s: %s", waba_id, out)
    return out


def pay_line(pay: dict, link: Optional[str]) -> str:
    """The single-line payment instruction for field {{5}}, by the batch's method."""
    if pay.get("primary") == "cash":
        from app.services.batches import cash_line
        return cash_line(True)
    bank = pay.get("bank")
    if pay.get("primary") == "bank" and bank:
        parts = [f"A/c {bank['no']}"]
        if bank.get("ifsc"):
            parts.append(f"IFSC {bank['ifsc']}")
        if bank.get("bank"):
            parts.append(bank["bank"])
        return "Pay by bank transfer: " + ", ".join(parts) + "."
    if link:
        return f"Pay online (UPI or bank transfer): {link}"
    return "Please pay at your earliest convenience."


# Meta error codes worth telling the owner about; anything else is send_failed.
_CODES = {131047: "outside_24h_window", 132001: "template_not_approved",
          131026: "not_on_whatsapp"}


def choice_list(text: str, options: list[str]) -> dict:
    """An interactive list: the customer taps a row instead of typing its number.
    Row ids are "1".."n" and "0" (none of these), the same answers typed text
    gives, so the reply is handled one way. Meta's limits: 10 rows, title 24
    characters, description 72, body 1024."""
    rows = [{"id": str(i), "title": o[:24], **({"description": o[:72]} if len(o) > 24 else {})}
            for i, o in enumerate(options[:9], 1)]
    rows.append({"id": "0", "title": "None of these"})
    return {"type": "list", "body": {"text": text[:1024]},
            "action": {"button": "Choose", "sections": [{"title": "Options", "rows": rows}]}}


async def send(account: dict, to_number: str, template: Optional[tuple[str, list[str]]],
               text: str = "", http=None,
               options: Optional[list[str]] = None) -> tuple[Optional[str], Optional[str]]:
    """Send a template, or - with no template - plain text, which Meta only
    delivers within 24 hours of the customer's last message. Returns
    (wamid, None) or (None, reason)."""
    payload = {"messaging_product": "whatsapp", "recipient_type": "individual",
               "to": re.sub(r"\D", "", str(to_number))}
    if template:
        name, params = template
        if name not in TEMPLATES:
            return None, "unknown_template"
        payload.update(type="template", template={
            "name": name, "language": {"code": LANG},
            "components": [{"type": "body", "parameters":
                            [{"type": "text", "text": clean(p)} for p in params]}]})
    elif text.strip() and options:
        payload.update(type="interactive", interactive=choice_list(text, options))
    elif text.strip():
        payload.update(type="text", text={"body": text[:4096], "preview_url": True})
    else:
        return None, "needs_template"
    own = http is None
    http = http or httpx.AsyncClient(timeout=30)
    try:
        r = await http.post(f"{GRAPH}/{settings.meta_graph_version}/{account['phone_number_id']}/messages",
                            headers=_auth(), json=payload)
        if r.status_code != 200:
            log.warning("Cloud API send failed: %s", _error(r))
            try:
                code = int((r.json().get("error") or {}).get("code") or 0)
            except Exception:
                code = 0
            return None, _CODES.get(code, "send_failed")
        return ((r.json().get("messages") or [{}])[0].get("id") or "cloud-sent"), None
    except Exception as e:
        log.warning("Cloud API send error: %s", e)
        return None, "send_failed"
    finally:
        if own:
            await http.aclose()


async def download_media(media_id: str, http=None) -> Optional[bytes]:
    """A customer's photo (payment screenshot): look up its URL, then fetch it."""
    own = http is None
    http = http or httpx.AsyncClient(timeout=30)
    try:
        r = await http.get(f"{GRAPH}/{settings.meta_graph_version}/{media_id}", headers=_auth())
        url = r.json().get("url") if r.status_code == 200 else None
        if not url:
            return None
        f = await http.get(url, headers=_auth())
        return f.content if f.status_code == 200 and len(f.content) <= MAX_MEDIA else None
    except Exception:
        log.warning("media download failed for %s", media_id)
        return None
    finally:
        if own:
            await http.aclose()


def parse_webhook(body: dict) -> tuple[list[dict], list[dict]]:
    """(customer messages, delivery statuses) from a Meta webhook body."""
    inbound, statuses = [], []
    for entry in body.get("entry") or []:
        for change in entry.get("changes") or []:
            if change.get("field") != "messages":
                continue
            value = change.get("value") or {}
            pnid = (value.get("metadata") or {}).get("phone_number_id")
            for m in value.get("messages") or []:
                kind = m.get("type")
                item = {"phone_number_id": pnid, "from": m.get("from"), "id": m.get("id"),
                        "text": "", "media_id": None, "media_type": None}
                if kind == "text":
                    item["text"] = (m.get("text") or {}).get("body") or ""
                elif kind in ("image", "document", "audio"):
                    media = m.get(kind) or {}
                    item.update(text=media.get("caption") or "", media_id=media.get("id"),
                                media_type=media.get("mime_type"))
                elif kind == "button":
                    item["text"] = (m.get("button") or {}).get("text") or ""
                elif kind == "interactive":          # a tapped row or button: its id
                    i = m.get("interactive") or {}
                    item["text"] = ((i.get("list_reply") or i.get("button_reply") or {})
                                    .get("id") or "")
                else:
                    continue
                inbound.append(item)
            for s in value.get("statuses") or []:
                statuses.append({"id": s.get("id"), "status": s.get("status")})
    return inbound, statuses


def media_b64(raw: Optional[bytes]) -> Optional[str]:
    return base64.b64encode(raw).decode("ascii") if raw else None


def business_for(db, phone_number_id: Optional[str]) -> Optional[str]:
    """Which shop owns the number a webhook came in on."""
    if not phone_number_id:
        return None
    try:
        rows = (db.table("wa_cloud_accounts").select("business_id")
                .eq("phone_number_id", str(phone_number_id)).limit(1).execute()).data or []
    except Exception:
        return None
    return rows[0]["business_id"] if rows else None


def apply_status(db, status: dict, business_id: str | None = None) -> None:
    """Move a sent message forward (sent -> delivered -> read) or mark it failed.
    Meta can deliver these out of order, so 'delivered' never overwrites 'read'.
    business_id: a shop's own WhatsApp reporting ticks may touch only its own rows."""
    wamid, s = status.get("id"), status.get("status")
    if not wamid or s not in ("delivered", "read", "failed"):
        return
    q = db.table("messages").update({"delivery_status": s}).eq("aisensy_message_id", wamid)
    if business_id:
        q = q.eq("business_id", business_id)
    if s == "delivered":
        q = q.in_("delivery_status", ["queued", "sent"])
    q.execute()
