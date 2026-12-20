"""Buying a plan from tryasva.com/pricing.

GET  /api/prices  the yearly price list with GST, read by the pricing page so the
                  total it shows is the total charged (one switch: GST_RATE_PCT).
POST /buy         the pricing form. The server picks the price (never the
                  browser), records the order for the operator (Command Center
                  log + email) and sends the buyer to /pay with an order number
                  that rides in the UPI note, so the payment can be matched.

The plan is switched on by the operator once the payment lands (/license/renew,
or a new shop) - automatic activation needs a payment gateway, which needs the
company's KYC. Personal details never go in a URL; only plan + order number do.
"""
from __future__ import annotations

import datetime as _dt
import html
import logging
import re
import secrets
from urllib.parse import parse_qs

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from app.config import settings
from app.db import get_client
from app.models import (ADDON_MESSAGES, ADDON_PRICE, EXTRA_SALESMAN_PRICE, FOUNDER_SHOPS, PLAN_LABELS, PRICE_FULL_MONTHLY,
                        PRICE_FULL_YEARLY, PRICE_LAUNCH_YEARLY, PRICE_MAIL_YEARLY, REFILLS, Plan, is_yearly, plan_limits)
from app.services import mailer  # noqa: F401  (tests switch it through this module)
from app.services.plans import FEATURES, founders_left, on_sale

log = logging.getLogger(__name__)
router = APIRouter(tags=["buy"])

PLANS = (Plan.starter, Plan.growth, Plan.pro)            # Lite, Collect, Recover
SITE_ORIGINS = {"https://tryasva.com", "https://www.tryasva.com"}
REF = re.compile(r"^[A-F0-9]{6}$")


def yearly_price(plan: Plan, version: str = PRICE_LAUNCH_YEARLY) -> tuple[int, int, int]:
    """(price, GST, total) on a + GST list (a year, or a month on the monthly one). GST is 0 until
    GST_RATE_PCT is set, which may only happen once Almmatix has its GSTIN."""
    return plus_gst(int(plan_limits(plan, version)["price"]))


def plus_gst(base: int) -> tuple[int, int, int]:
    """(price, GST, total)."""
    gst = round(base * settings.gst_rate_pct / 100)
    return base, gst, base + gst


def new_ref() -> str:
    return secrets.token_hex(3).upper()


@router.get("/api/prices")
def prices(request: Request):
    monthly, yearly = on_sale()
    body = {"gst_rate_pct": settings.gst_rate_pct,
            "addon": {"messages": ADDON_MESSAGES, "price": ADDON_PRICE},
            "refills": [{"item": k, **r} for k, r in REFILLS.items()],
            "extra_salesman": EXTRA_SALESMAN_PRICE,
            "plans": []}
    for p in PLANS:
        base, gst, total = yearly_price(p, yearly)
        mb, mg, mt = yearly_price(p, monthly)
        lim = plan_limits(p, yearly)
        body["plans"].append({"plan": p.value, "label": PLAN_LABELS[p], "price": base,
                              "gst": gst, "total": total, "messages": lim["messages"],
                              "debtors": lim["debtors"], "voice": lim["voice"],
                              "salesmen": FEATURES[p]["salesmen"],
                              "monthly": {"price": mb, "gst": mg, "total": mt}})
        if yearly == PRICE_MAIL_YEARLY:                  # the price once the founder places are gone
            body["plans"][-1]["regular"] = {"price": plan_limits(p, PRICE_FULL_YEARLY)["price"],
                                            "monthly": plan_limits(p, PRICE_FULL_MONTHLY)["price"]}
    if yearly == PRICE_MAIL_YEARLY:
        body["founder"] = {"left": founders_left(), "of": FOUNDER_SHOPS}
    resp = JSONResponse(body)
    origin = request.headers.get("origin", "")
    if origin in SITE_ORIGINS:                       # a plain GET: no preflight needed
        resp.headers["Access-Control-Allow-Origin"] = origin
        resp.headers["Vary"] = "Origin"
    return resp


def _mobile(raw: str) -> str | None:
    """'91XXXXXXXXXX' for an Indian mobile, else None."""
    d = re.sub(r"\D", "", raw or "")
    if len(d) == 10:
        d = "91" + d
    return d if len(d) == 12 and d.startswith("91") and d[2] in "6789" else None


def _problem(text: str) -> HTMLResponse:
    return HTMLResponse(
        "<!doctype html><meta charset='utf-8'><meta name='viewport' content='width=device-width,"
        "initial-scale=1'><title>Please check</title><body style='font-family:system-ui;"
        "max-width:380px;margin:70px auto;padding:0 20px;color:#2F3437;line-height:1.6'>"
        f"<h2>Please check one thing</h2><p>{html.escape(text)}</p>"
        "<p><a href='https://tryasva.com/pricing'>Back to pricing</a></p>", status_code=400)


@router.post("/buy")
async def buy(request: Request):
    form = {k: v[0].strip() for k, v in parse_qs((await request.body()).decode("utf-8", "replace"),
                                                  max_num_fields=10).items()}
    try:
        plan = Plan(form.get("plan", ""))
    except ValueError:
        plan = None
    if plan not in PLANS:
        return _problem("Pick one of the three plans.")
    business = form.get("business_name", "")[:80]
    if len(business) < 2:
        return _problem("Write your shop or business name.")
    phone = _mobile(form.get("whatsapp_number", ""))
    if not phone:
        return _problem("Write the 10-digit mobile number your shop uses on WhatsApp.")
    owner = form.get("owner_name", "")[:60]

    ref = new_ref()
    monthly, yearly = on_sale()
    version = monthly if form.get("period") == "monthly" else yearly
    base, gst, total = yearly_price(plan, version)
    label = PLAN_LABELS[plan]
    every = "yearly" if is_yearly(version) else "monthly"
    title = f"New order {ref}: {label} {every} Rs {total:,} - {business}"
    body = (f"Plan: {label} ({plan.value}), {every}, price list {version}. "
            f"Rs {base:,} + GST Rs {gst:,} = Rs {total:,}.\n"
            f"Business: {business}\nOwner: {owner or '-'}\nWhatsApp: +{phone}\n"
            f"They pay by UPI with the note 'ASVA {label} {ref}'. When it lands: create the shop, "
            f"or POST /license/renew with plan={plan.value} for an existing one; set price_version={version}.")
    record(ref, title, body)
    log.info("Order %s: %s Rs %s", ref, plan.value, total)
    return RedirectResponse(f"/pay?plan={plan.value}&v={version}&ref={ref}", status_code=303)


def record(ref: str, title: str, body: str) -> None:
    """An order for the operator: the Command Center's log and an email. Never fails the buyer."""
    db = get_client()
    try:
        if db is not None:
            db.table("alert_log").insert({
                "kind": "order", "severity": "info", "title": title[:200], "body": body,
                # already 'resolved': the watchdog must not treat an order as a problem
                "resolved_at": _dt.datetime.now(_dt.timezone.utc).isoformat()}).execute()
    except Exception:
        log.exception("Could not record order %s", ref)
    try:
        from app.services import alerts
        alerts.send_email(f"[ASVA order] {title}", body)
    except Exception:
        log.exception("Order email failed for %s", ref)
