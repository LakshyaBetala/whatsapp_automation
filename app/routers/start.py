"""Quick setup: everything a shop needs to be ready, on one page, each step checked live.

/admin/start?token= opens in the desktop app; app=1 is the same page from the phone app. Steps link to the
screens that already do the work; this page only says what is done and what is next."""
from __future__ import annotations

from html import escape
from urllib.parse import quote

from fastapi import APIRouter, Query
from fastapi.responses import HTMLResponse

from app.config import settings
from app.db import require_db
from app.routers import admin, mobile
from app.routers.skin import FONT, TEAM_SKIN, THEME_JS
from app.services import mailer, names, plans, team, upi

router = APIRouter()


def steps(db, biz: dict, token: str, app: int = 0) -> list[dict]:
    """[{key, title, text, done, must, label, href}] in the order a new shop does them. must: needed before ASVA
    can do its work; the others are extras and never hold the shop at 'not ready'."""
    bid, q = biz["id"], "token=" + quote(token, safe="")
    synced = admin._last_synced_at(db, bid)
    parties = admin._all_parties(db, bid)
    on = sum(1 for c in parties if c.get("reminders_enabled") and not c.get("excluded"))
    out = [
        {"key": "tally", "title": "Connect Tally", "done": bool(synced), "must": True, "href": "", "label": "",
         "text": (f"Connected. {len(parties)} parties read, last update {admin._fmt_ago(synced)}." if synced else
                  "Open Tally with your company on the shop computer, with ASVA running. The first read takes a few minutes.")},
        {"key": "pay", "title": "Where customers pay you", "done": bool(biz.get("upi_vpa")), "must": True,
         "href": f"/admin/setup?{q}", "label": "Change" if biz.get("upi_vpa") else "Add UPI ID",
         "text": f"Customers pay to {biz['upi_vpa']}." if biz.get("upi_vpa") else
                 "Your UPI ID goes on every bill and reminder, with the language and tone you choose."}]
    if bid in plans.mail_only(db, [bid]):
        n = len(mailer.emails_for(db, [bid]))
        out.append({"key": "mail", "title": "Customers' e-mail addresses", "done": n > 0, "must": True,
                    "href": f"/m?{q}", "label": "Add on phone",
                    "text": f"{n} customer{'' if n == 1 else 's'} can be reached by e-mail." if n else
                            "Your plan sends by e-mail. Add addresses to the customer accounts in Tally, or on a party in the phone app."})
    else:
        up = mobile._wa_health(biz)["state"]
        up = "up" if up == "unknown" and biz.get("wa_ready") else up      # not checked lately, but it was fine
        out.append({"key": "wa", "title": "Connect WhatsApp", "done": up == "up", "must": True,
                    "href": f"/admin/whatsapp?{q}", "label": "Open" if up == "up" else "Scan the code",
                    "text": {"up": "Connected. Messages go from your own number.",
                             "down": "Disconnected. Scan the code once more to carry on."}.get(
                                 up, "Scan one code with the shop's phone. Messages then go from your own number.")})
    box = mailer.shops(db, [bid]).get(bid, {}).get("mailbox_user")
    out.append({"key": "mailbox", "title": "Reminders from your e-mail", "done": True if box else None, "must": False,
                "href": f"/admin/mailbox?{q}" + ("&app=1" if app else ""), "label": "Open" if box else "Connect",
                "text": f"Customers with an e-mail get reminders from {box}, free." if box else
                        "Free: customers with an e-mail in Tally get reminders from your own address."})
    out.append({"key": "pick", "title": "Choose who to remind", "done": on > 0, "must": True,
                "href": f"/admin/pick?{q}", "label": "Add more" if on else "Choose",
                "text": f"ASVA is reminding {on} part{'y' if on == 1 else 'ies'}." if on else
                        "Start with the ten who owe the most. Nobody is messaged until you choose them."})
    if not app:
        out.append({"key": "phone", "title": "ASVA on your phone", "done": None, "must": False, "href": "", "label": "",
                    "text": "Scan with your phone camera, then add it to the home screen. Keep this code private: it opens your shop.",
                    "qr": f"{settings.public_base_url.rstrip('/')}/m?{q}"})
    limit = plans.salesmen_allowed(db, biz)
    if limit:
        men = len(team.salesmen(db, bid))
        out.append({"key": "team", "title": "Salesmen", "done": True if men else None, "must": False,
                    "href": f"/admin/team?{q}" + ("&app=1" if app else ""), "label": "Open" if men else "Add a salesman",
                    "text": f"{men} with the app. Their bills wait for your yes." if men else
                            f"Your plan has room for {limit}. Each one gets an app with only their own parties."})
    out.append({"key": "voice", "title": "Tally Voice (beta)", "done": None, "must": False, "href": "/download/voice",
                "label": "Get it", "text": "Hold Ctrl+Space on the shop computer and say the bill. It is typed into Tally."})
    return out


def left(db, biz: dict) -> int:
    """How many needed steps are open; 0 also when it cannot be told, so nobody is nagged by mistake."""
    try:
        return sum(1 for s in steps(db, biz, "") if s["must"] and not s["done"])
    except Exception:
        return 0


_CSS = """
 .top{display:flex;align-items:center;gap:16px}.top b{font-size:1.5rem;letter-spacing:-.025em;display:block;line-height:1.15}
 .ring{flex:none;width:68px;height:68px;border-radius:50%;display:grid;place-items:center;font-weight:750;font-size:1.1rem;
  background:radial-gradient(var(--card) 57%,transparent 59%),conic-gradient(var(--gold) var(--p),var(--fill) 0)}
 .stp{display:flex;gap:14px;padding:18px;border-bottom:1px solid var(--line);align-items:flex-start}.stp:last-child{border:0}
 .stp .m{flex:none;width:34px;height:34px;border-radius:12px;display:grid;place-items:center;background:var(--fill);color:var(--dim);font-weight:700}
 .stp.ok .m{background:var(--head);color:var(--gold)}.stp.next .m{background:var(--gold);color:var(--gold-ink)}
 .stp .m svg{width:18px;height:18px;fill:none;stroke:currentColor;stroke-width:3.2;stroke-linecap:round;stroke-linejoin:round}
 .stp .b{flex:1;min-width:0}.stp .b b{display:block;font-size:1.08rem;font-weight:650}.stp p{margin:3px 0 0;color:var(--dim);line-height:1.45;overflow-wrap:anywhere}
 .stp a{flex:none;align-self:center;text-decoration:none;font-weight:620;border-radius:14px;padding:12px 16px;background:var(--fill);color:var(--ink)}
 .stp.next a{background:var(--gold);color:var(--gold-ink)}.stp a:focus-visible{outline:3px solid var(--accent);outline-offset:2px}
 .stp img{display:block;margin-top:12px;width:150px;height:150px;border-radius:14px;background:#fff}
 .wrap h2{font-size:1.16rem;letter-spacing:-.02em;margin:28px 0 10px}.card.l{padding:0;overflow:hidden}
 @media(max-width:480px){.stp{flex-wrap:wrap}.stp .b{flex-basis:calc(100% - 50px)}.stp a{margin-left:48px}}
"""
_TICK = '<svg viewBox="0 0 24 24" aria-label="Done"><path d="M5 13l4.500 4.500L19 7"/></svg>'


def _row(n: int, s: dict, nxt: bool) -> str:
    qr = upi.qr_png_base64(s["qr"]) if s.get("qr") else None
    act = f'<a href="{escape(s["href"])}">{escape(s["label"])}</a>' if s["href"] else ""
    return (f'<div class="stp{" ok" if s["done"] else " next" if nxt else ""}"><span class="m">{_TICK if s["done"] else n}</span>'
            f'<div class="b"><b>{escape(s["title"])}</b><p>{escape(s["text"])}</p>'
            + (f'<img alt="Code that opens ASVA on your phone" src="data:image/png;base64,{qr}">' if qr else "") + f"</div>{act}</div>")


@router.get("/admin/start", response_class=HTMLResponse)
def start_page(token: str = Query(...), lang: str = Query("english"), app: int = Query(0)):
    biz = admin._biz_by_token(token)
    st = steps(require_db(), biz, token, app)
    must = [s for s in st if s["must"]]
    extra = [s for s in st if not s["must"]]
    done = sum(1 for s in must if s["done"])
    first = next((s["key"] for s in must if not s["done"]), "")
    ready = done == len(must)
    shop = escape(names.clean_business(biz["business_name"] or ""))
    back = "/m" if app else f"/admin?token={escape(token)}&amp;lang={escape(lang)}"   # desktop Today opens it in place: it needs a way back too
    head = (f'<header><a href="{back}" aria-label="Back to ASVA"><svg viewBox="0 0 24 24"><path d="M15 5l-7 7 7 7"/></svg></a>'
            + f'<div><b>Quick setup</b><small>{shop}</small></div><img src="/logo.png" alt=""></header>')
    title = "Your shop is ready" if ready else f"{len(must) - done} step{'' if len(must) - done == 1 else 's'} to go"
    sub = ("ASVA is watching your dues. The extras below are yours whenever you want them." if ready else
           "Do the gold one next. Each step ticks itself when it is done.")
    body = (f'<div class="card"><div class="top"><div class="ring" style="--p:{round(100 * done / len(must))}%">{done}/{len(must)}</div>'
            f'<div><b>{title}</b><span class="sub">{sub}</span></div></div></div>'
            '<h2>Get going</h2><div class="card l">' + "".join(_row(i + 1, s, s["key"] == first) for i, s in enumerate(must)) + "</div>"
            '<h2>More you can do</h2><div class="card l">' + "".join(_row(len(must) + i + 1, s, False) for i, s in enumerate(extra)) + "</div>")
    again = "" if ready else "<script>setInterval(function(){if(!document.hidden)location.reload()},20000)</script>"
    return HTMLResponse(admin._ui_translate(
        f'<!doctype html><html lang="en"><meta charset="utf-8"><title>Quick setup - ASVA</title>{FONT}{THEME_JS}{admin._FAVICON}'
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
        f'<style>{admin._CSS}{TEAM_SKIN}{_CSS}</style>{head}<div class="wrap">{body}</div>{again}</html>', lang),
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
