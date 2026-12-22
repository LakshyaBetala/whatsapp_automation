"""Your plan: what a shop has, what is used this month, and refills. /admin/plan?token= (app=1 from the phone app).

A refill is an order like a plan is (routers/buy.py): recorded for the operator, paid by UPI with its order number,
added from the Command Center (/ops/addon) when the money lands."""
from __future__ import annotations

import datetime as _dt
from html import escape
from urllib.parse import parse_qs, quote

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app.db import require_db
from app.models import PLAN_LABELS, REFILLS, TRIAL_MESSAGE_CAP, messages_included, plan_limits, price_text
from app.routers import admin, buy
from app.routers.skin import FONT, TEAM_SKIN, THEME_JS
from app.services import license as lic
from app.services import names, plans, subscription, team, voice_quota

router = APIRouter()

_CSS = """
 .wrap h2{font-size:1.16rem;letter-spacing:-.02em;margin:28px 0 10px}.card.l{padding:0;overflow:hidden}
 .big{font-size:1.5rem;font-weight:720;letter-spacing:-.025em;display:block;line-height:1.15;margin-bottom:4px}
 .use{padding:18px;border-bottom:1px solid var(--line)}.use:last-child{border:0}
 .use div{display:flex;justify-content:space-between;gap:12px;align-items:baseline}.use b{font-size:1.08rem;font-weight:650}
 .use p{margin:8px 0 0;color:var(--dim);line-height:1.45}.use span{font-variant-numeric:tabular-nums;white-space:nowrap}
 .use progress{appearance:none;-webkit-appearance:none;display:block;width:100%;height:10px;border:0;border-radius:9px;
  overflow:hidden;margin-top:12px;background:var(--fill)}
 .use progress::-webkit-progress-bar{background:var(--fill)}.use progress::-webkit-progress-value{background:var(--gold)}
 .use progress::-moz-progress-bar{background:var(--gold)}
 .fill{display:flex;gap:14px;align-items:center;padding:18px;border-bottom:1px solid var(--line);margin:0}.fill:last-child{border:0}
 .fill div{flex:1;min-width:0}.fill b{display:block;font-size:1.08rem;font-weight:650}.fill p{margin:3px 0 0;color:var(--dim);line-height:1.45}
 .fill button{flex:none;width:auto;font:inherit;font-weight:620;border:0;border-radius:14px;padding:13px 18px;min-height:46px;
  cursor:pointer;background:var(--gold);color:var(--gold-ink)}
 .fill button:focus-visible{outline:3px solid var(--accent);outline-offset:2px}
"""


def _use(title: str, used: int, limit: int, refill: int, note: str) -> str:
    more = f" You also have a refill with {refill:,} left." if refill else ""
    return (f'<div class="use"><div><b>{title}</b><span>{used:,} of {limit:,}</span></div>'
            f'<progress max="{max(1, limit)}" value="{min(used, limit)}" aria-label="{title} used"></progress>'
            f"<p>{note}{more}</p></div>")


@router.get("/admin/plan", response_class=HTMLResponse)
def plan_page(token: str = Query(...), lang: str = Query("english"), app: int = Query(0)):
    who = admin._biz_by_token(token)
    db = require_db()
    biz = (db.table("businesses").select("*").eq("id", who["id"]).limit(1).execute().data or [who])[0]
    live = subscription.live_status(biz.get("plan_expires_on")) in ("active", "grace")
    trial = live and biz.get("subscription_status") == "trial"
    plan, version = plans.plan_of(biz), biz.get("price_version")
    limits = plan_limits(plan, version)
    until = str(biz.get("plan_expires_on") or "")[:10]
    until = _dt.date.fromisoformat(until).strftime("%d %B %Y").lstrip("0") if until else ""
    if not live:
        head, sub = "Free plan", ("Reminders by e-mail, free, and 10 voice commands a day. WhatsApp reminders and "
                                  "salesmen are add-ons.")
    elif trial:
        head, sub = "Free trial", f"Everything is on until {until}."
    else:
        head = f"{PLAN_LABELS.get(plan, plan.value)} plan"
        sub = " ".join(x for x in (f"{price_text(plan, version)}." if price_text(plan, version) else "",
                                   f"Paid until {until}." if until else "") if x)
    rows, talk = "", None
    if live:
        cap = TRIAL_MESSAGE_CAP if trial and messages_included(version) else int(limits["messages"])
        refill_left = int(biz.get("addon_messages") or 0)
        if cap or refill_left:
            rows += _use("WhatsApp messages", lic.messages_used_this_month(db, biz["id"]), cap, refill_left,
                         "For the whole trial." if trial else "Starts again on the 1st.")
    talk = (voice_quota.monthly(db, biz["id"]) if live and not trial else
            voice_quota.daily(biz["id"], "trial" if live else "free"))
    if talk:
        rows += _use("Voice commands", talk["used"], talk["limit"], talk["refill"],
                     "One each time you speak and are understood. Typing is never counted. "
                     + ("Starts again tomorrow." if talk["per"] == "day" else "Starts again on the 1st."))
    men = plans.salesmen_allowed(db, biz)
    if men:
        rows += _use("Salesmen", len(team.salesmen(db, biz["id"])), men, 0, "Each one has an app with only their parties.")
    fills = ""
    for key, r in REFILLS.items() if live and not trial and messages_included(version) else ():
        if key == "voice" and not talk:
            continue
        fills += (f'<form class="fill" method="post" action="/admin/plan/refill"><input type="hidden" name="token" value="{escape(token)}">'
                  f'<input type="hidden" name="item" value="{key}"><div><b>{r["label"]}</b><p>Rs {r["price"]} + GST, once. '
                  "Used only after the month's own number, and good for a year.</p></div><button>Add</button></form>")
    shop = escape(names.clean_business(biz.get("business_name") or ""))
    bar = ('<header>' + ('<a href="/m" aria-label="Back to ASVA"><svg viewBox="0 0 24 24"><path d="M15 5l-7 7 7 7"/></svg></a>' if app else "")
           + f'<div><b>Your plan</b><small>{shop}</small></div><img src="/logo.png" alt=""></header>')
    body = (f'<div class="card"><span class="big">{escape(head)}</span><span class="sub">{escape(sub)}</span></div>'
            + (f'<h2>Used so far</h2><div class="card l">{rows}</div>' if rows else "")
            + (f'<h2>Refills</h2><div class="card l">{fills}</div>' if fills else "")
            + ("" if live and not trial else '<h2>Plans</h2><div class="card l"><form class="fill" action="https://tryasva.com/pricing">'
               "<div><b>See the plans</b><p>Tally Voice from Rs 299 a month. The ASVA app and WhatsApp credits are add-ons.</p></div><button>Open</button></form></div>"))
    return HTMLResponse(admin._ui_translate(
        f'<!doctype html><html lang="en"><meta charset="utf-8"><title>Your plan - ASVA</title>{FONT}{THEME_JS}{admin._FAVICON}'
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
        f'<style>{admin._CSS}{TEAM_SKIN}{_CSS}</style>{bar}<div class="wrap">{body}</div></html>', lang),
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


@router.post("/admin/plan/refill")
async def refill(request: Request):
    form = {k: v[0] for k, v in parse_qs((await request.body()).decode("utf-8", "replace"), max_num_fields=5).items()}
    biz = admin._biz_by_token(form.get("token", ""))
    item = form.get("item", "")
    r = REFILLS.get(item)
    if not r:
        raise HTTPException(status_code=400, detail="unknown refill")
    _, gst, total = buy.plus_gst(r["price"])
    ref, name = buy.new_ref(), names.clean_business(biz.get("business_name") or "")
    buy.record(ref, f"Refill {ref}: {r['label']} Rs {total:,} - {name}",
               f"Shop: {name} ({biz['id']}).\nRs {r['price']:,} + GST Rs {gst:,} = Rs {total:,}.\n"
               f"They pay by UPI with the note 'ASVA refill {ref}'. When it lands: Command Center, this shop, Refill.")
    return RedirectResponse(f"/pay?plan={quote(item)}&v=refill&ref={ref}", status_code=303)
