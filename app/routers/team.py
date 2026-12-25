"""Team: the owner's page (/admin/team) and each salesman's app (/s/<link>, screens in team_ui.py).

The owner adds a salesman, shares the link on WhatsApp themselves, and gives them
parties. The salesman sees only those parties. While their duty switch is on they log a
visit, a promised date (pauses reminders, like a customer's own promise), money
collected (waits in Payments for the owner to confirm before it goes to Tally) or a
bill (waits here for the owner; Tally Voice then types it on Tally's screen).
"""
from __future__ import annotations

import datetime as _dt
import json
from html import escape
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Body, HTTPException, Query
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel

from app.config import settings
from app.db import require_db
from app.routers import admin
from app.routers.skin import FONT, TEAM_SKIN, THEME_JS
from app.routers.team_ui import SALESMAN_HTML, TICK
from app.services import names, plans, receipts_queue, team, team_bills, whatsapp

router = APIRouter(tags=["team"])


def _js(v) -> str:
    """JSON safe to put inside a <script> tag."""
    return json.dumps(v).replace("</", "<\\/")


def _inr(v) -> str:
    from decimal import Decimal
    from app.services.templates import inr_digits
    return inr_digits(Decimal(str(v or 0)))


_TEAM_CSS = """
 .ptabs{display:flex;gap:4px;margin:18px 0;padding:4px;background:#F2F1EE;border-radius:14px;width:fit-content;max-width:100%}
 .ptabs button{background:none;color:#55534E;border:0;border-radius:11px;padding:11px 18px;min-height:44px;font-weight:600}
 .ptabs button[aria-selected=true]{background:#fff;color:#111;box-shadow:0 1px 3px rgba(0,0,0,.1)}
 .cnt2{display:inline-block;min-width:20px;padding:1px 6px;border-radius:99px;background:#0a7d33;color:#fff;font-size:.76rem;text-align:center}
 .pane[hidden]{display:none}.pane .team{margin-top:0}
 .h{font-size:1.02rem;margin:26px 0 10px}.team .h:first-child{margin-top:0}.h .n{color:#787774;font-weight:500;margin-left:4px}
 .sub{color:#787774;font-size:.84rem}
 .av{flex:none;width:44px;height:44px;border-radius:50%;display:grid;place-items:center;background:#F2F1EE;color:#55534E;font-weight:600}
 .av.on{background:#0a7d33;color:#fff;box-shadow:0 0 0 3px #fff,0 0 0 5px #8fd3a4}
 .who2{min-width:0;flex:1 1 170px;overflow-wrap:anywhere}.st{font-size:.86rem;color:#787774;margin-top:1px}.st.on{color:#0a7d33;font-weight:600}
 .map{flex-basis:100%}.map:empty{display:none}.map iframe{width:100%;height:260px;border:1px solid #EAEAEA;border-radius:12px;display:block}.map a{display:inline-block;margin-top:8px;font-size:.86rem}
 .card.bill{margin-bottom:14px}.bh{display:flex;gap:14px;justify-content:space-between}.bh>div>b{font-size:1.08rem}
 .bt{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}.bt b{display:block;font-size:1.3rem;letter-spacing:-.02em}
 .nt{background:#F7F6F3;border-radius:10px;padding:10px 12px;margin-top:12px;font-size:.92rem}
 .bill table{width:100%;border-collapse:collapse;margin-top:12px;font-size:.92rem}.bill th{text-align:left;font-weight:500;font-size:.8rem;color:#787774;padding:6px 8px 6px 0}
 .bill td{padding:6px 8px 6px 0;border-top:1px solid #F2F1EE;overflow-wrap:anywhere}.bill td input{width:84px;padding:9px 10px;margin:0;font-size:16px}
 .bill .am{text-align:right;font-variant-numeric:tabular-nums;padding-right:0;white-space:nowrap}.bill th:last-child{text-align:right;padding-right:0}
 .ba{display:flex;gap:8px;justify-content:flex-end;align-items:center;margin-top:14px}.err{color:#9F2F2D;font-size:.88rem;margin-right:auto}
 .no{display:flex;gap:8px;margin-top:12px}.no[hidden]{display:none}.no input{flex:1;margin:0}
 @media(max-width:600px){.sm .acts{flex-basis:100%;margin-left:58px!important;flex-wrap:wrap}.bill td input{width:64px}}
 .team{display:grid;grid-template-columns:minmax(0,1fr) 340px;gap:22px;align-items:start;margin-top:20px}
 @media(max-width:900px){.team{grid-template-columns:1fr}}
 .sm{display:flex;flex-wrap:wrap;align-items:center;gap:14px;padding:16px 18px;border-bottom:1px solid #F2F1EE}
 .sm:last-child{border-bottom:0}
 .sm .nm{font-weight:600}.sm .sub{color:#787774;font-size:.84rem;margin-top:2px}
 .sm .fig{margin-left:auto;text-align:right;font-variant-numeric:tabular-nums}
 .sm .fig b{display:block;font-size:1.1rem}
 .sm .acts{display:flex;flex-wrap:wrap;gap:6px;margin-left:58px}
 #p-approve .sm .acts{margin-left:12px}
 .ghost{background:#fff;color:#2F3437;border:1px solid #EAEAEA;padding:8px 12px}
 .ghost:hover{background:#F7F6F3}
 .list{padding:0}
 .feed .row{padding:10px 0;border-bottom:1px solid #F2F1EE;font-size:.9rem}
 .feed .row:last-child{border-bottom:0}
 .feed .t{color:#787774;font-size:.8rem;font-variant-numeric:tabular-nums}
 .pill{display:inline-block;font-size:.74rem;font-weight:600;padding:2px 9px;border-radius:9999px;background:#EDF3EC;color:#346538}
 .pill.v{background:#F2F1EE;color:#55534E}
 .back{position:fixed;inset:0;background:rgba(15,15,15,.35);display:none;align-items:center;justify-content:center;z-index:50}
 .dlg{background:#fff;border-radius:14px;width:min(560px,94vw);max-height:84vh;display:flex;flex-direction:column}
 .dlg .hd2{padding:18px 20px;border-bottom:1px solid #EAEAEA;font-weight:600}
 .dlg .bd{padding:12px 20px;overflow:auto;flex:1}
 .dlg .ft{padding:14px 20px;border-top:1px solid #EAEAEA;display:flex;gap:8px;justify-content:flex-end;align-items:center}
 .pr{display:flex;align-items:center;gap:10px;padding:8px 0;border-bottom:1px solid #F7F6F3;font-size:.92rem;cursor:pointer}
 .pr input{width:18px;height:18px}
 .pr .who{color:#787774;font-size:.8rem;margin-left:auto}
 .up{border-left:3px solid #0a7d33}
 .perms{flex-basis:100%;margin-left:58px;display:flex;flex-wrap:wrap;gap:6px 14px;align-items:center;color:#787774;font-size:.86rem}
 .pm{display:inline-flex;align-items:center;gap:6px;color:#2F3437;cursor:pointer;min-height:32px;margin:0;text-transform:none;letter-spacing:0;font-size:.88rem;font-weight:500}.pm input{width:18px;height:18px;margin:0}
 @media(max-width:600px){.perms{margin-left:0}}
"""


def _when(ts) -> str:
    d = _dt.datetime.fromisoformat(str(ts).replace("Z", "+00:00")).astimezone(team.IST)
    clock = d.strftime("%I:%M %p").lstrip("0").lower()
    return clock if d.date() == team._today() else f"{d.day} {d.strftime('%b')}, {clock}"


PERM_NAMES = (("dues", "see dues"), ("collect", "take payments"), ("bills", "make bills"), ("rates", "see rates"))


def _man(s: dict, base: str, location: bool) -> str:
    """One salesman: on or off, where, and today's work."""
    on, seen, since = s["on"], s.get("last_seen_at"), s.get("duty_at")
    place = location and s.get("last_lat") is not None and s.get("last_lng") is not None
    if not since:
        state = "Has not started yet"
    elif place and seen:          # off: the spot where they turned it off (or were last, if they forgot)
        state = ("On duty, seen " if on else "Off duty, last seen ") + _when(seen)
    else:
        state = ("On duty since " if on else "Off duty since ") + _when(since)

    def js(v):
        return escape(_js(v))
    where = (f'<button class="ghost" onclick="map(this,{float(s["last_lat"])},{float(s["last_lng"])})">'
             f'{"Where now" if on else "Last place"}</button>') if place else ""
    can = team.can(s)
    perms = "".join(f'<label class="pm"><input type="checkbox" data-k="{k}"{" checked" if can[k] else ""} '
                    f'onchange="perm({js(s["id"])},this)"> {t}</label>' for k, t in PERM_NAMES)
    work = f'{s["parties"]} parties, {s["visits"]} visits today' + (f', {s["promises"]} promised' if s["promises"] else "")
    return (f'<div class="sm"><div class="av{" on" if on else ""}">{escape(s["name"][:1].upper())}</div>'
            f'<div class="who2"><div class="nm">{escape(s["name"])}</div><div class="st{" on" if on else ""}">{state}</div>'
            f'<div class="sub">{work}</div></div>'
            f'<div class="fig"><b>₹{_inr(s["collected"])}</b><span class="sub">collected today</span></div>'
            f'<div class="acts">{where}<button class="ghost" onclick="pick({js(s["id"])})">Parties</button>'
            f'<button class="ghost" onclick="plan({js(s["id"])})">Plan visits</button>'
            f'<button class="ghost" onclick="share({js(s["name"])},{js(base + s["token"])},{js(s.get("phone") or "")})">Send app</button>'
            f'<button class="ghost" onclick="drop({js(s["id"])},{js(s["name"])})">Remove</button></div><div class="map"></div><div class="perms">Can {perms}</div></div>')


def _cash_waiting(db, biz_id: str) -> list[dict]:
    """Money salesmen say they collected, waiting for the owner's yes before it goes into Tally."""
    return [r for r in receipts_queue.list_for_owner(db, biz_id)
            if r.get("salesman_id") and r.get("status") in ("pending", "failed")]


def _cash_html(cash: list[dict]) -> str:
    rows = "".join(
        f'<div class="sm bill" data-id="{escape(str(r["id"]))}"><div class="who2"><div class="nm">{escape(r.get("party_display") or r.get("party_ledger") or "")}</div>'
        f'<div class="sub">{_when(r["created_at"])}, goes to {escape(r.get("deposit_ledger") or "CASH")}'
        f'{". Tally did not take it, try again" if r["status"] == "failed" else ""}</div></div><div class="fig"><b>₹{_inr(r["amount"])}</b></div>'
        f'<div class="acts"><button class="ghost" onclick="cash(this,&quot;cancel&quot;)">Not received</button>'
        f'<button onclick="cash(this,&quot;confirm&quot;)">Received</button></div></div>' for r in cash)
    return (f'<h2 class="h">Money collected <span class="n">{len(cash)}</span></h2><div class="card list">{rows}</div>') if cash else ""


def _bills_html(db, biz_id: str) -> str:
    """Bills waiting for the owner, then the approved ones Tally Voice will type."""
    waiting = list(reversed(team_bills.listing(db, biz_id, ["waiting"])))
    ready = list(reversed(team_bills.listing(db, biz_id, ["approved", "typing"])))
    due: dict = {}
    ids = list({w["client_id"] for w in waiting if w.get("client_id")})
    if ids:
        for b in (db.table("bills").select("client_id, outstanding").eq("business_id", biz_id)
                  .in_("status", ["pending", "partial", "overdue"]).in_("client_id", ids).execute().data or []):
            due[b["client_id"]] = due.get(b["client_id"], 0) + float(b.get("outstanding") or 0)
    html = ""
    for w in waiting:
        lines = ""
        for ln in w["lines"]:
            item = escape(ln["item"])
            rate = "" if ln.get("rate") is None else format(ln["rate"], ".10g")
            lines += (f'<tr data-item="{item}" data-unit="{escape(ln.get("unit") or "")}"><td>{item}</td>'
                      f'<td><input aria-label="Quantity of {item}" class="qty" inputmode="decimal" value="{ln["qty"]:.10g}" oninput="tot(this)"></td>'
                      f'<td><input aria-label="Rate of {item}" class="rate" inputmode="decimal" placeholder="Rate" value="{rate}" oninput="tot(this)"></td>'
                      f'<td class="am"></td></tr>')
        owes = due.get(w.get("client_id"), 0)
        html += (f'<div class="card bill" data-id="{escape(str(w["id"]))}"><div class="bh"><div><b>{escape(w["party"])}</b>'
                 f'<div class="sub">{escape(w["salesman_name"])}, {_when(w["created_at"])}. '
                 f'{"Already owes you ₹" + _inr(owes) if owes else "Owes you nothing now"}</div></div><div class="bt"></div></div>'
                 + (f'<div class="nt">{escape(w["note"])}</div>' if w.get("note") else "")
                 + f'<table><thead><tr><th>Item</th><th>Qty</th><th>Rate</th><th>Amount</th></tr></thead><tbody>{lines}</tbody></table>'
                 '<div class="ba"><span class="err" role="alert"></span><button class="ghost" onclick="no(this)">Reject</button>'
                 '<button onclick="yes(this)">Approve</button></div>'
                 '<div class="no" hidden><input maxlength="200" aria-label="Reason" placeholder="Reason, shown to the salesman">'
                 '<button class="ghost" onclick="rej(this)">Reject bill</button></div></div>')
    if waiting:
        html = f'<h2 class="h">Bills to approve <span class="n">{len(waiting)}</span></h2>' + html
    if ready:
        rows = ""
        for r in ready:
            more = ("Being typed now" if r["status"] == "typing" else "") or escape(r.get("reason") or "")
            rows += (f'<div class="sm bill" data-id="{escape(str(r["id"]))}"><div class="who2"><div class="nm">{escape(r["party"])}</div>'
                     f'<div class="sub">{escape(r["salesman_name"])}{". " + more if more else ""}</div></div>'
                     f'<div class="fig"><b>₹{_inr(r["total"])}</b></div><div class="acts">'
                     f'<button class="ghost" onclick="act(this,&quot;done&quot;)">I made it myself</button></div></div>')
        html += (f'<h2 class="h">Approved, not in Tally yet <span class="n">{len(ready)}</span></h2><div class="card list">'
                 '<div class="sm sub">Open Tally on the shop computer. Tally Voice asks, and on your yes types them one by one.</div>'
                 f'{rows}</div>')
    return html


_BILL_JS = """
const money = v => '₹' + v.toLocaleString('en-IN', {maximumFractionDigits: 2}), val = e => parseFloat(e.value.replace(/[^0-9.]/g, ''));
function tot(el) { const c = el.closest('.bill'); let t = 0; c.querySelectorAll('tbody tr').forEach(r => {
  const a = (val(r.querySelector('.qty')) || 0) * (val(r.querySelector('.rate')) || 0); t += a; r.querySelector('.am').textContent = a ? money(a) : ''; });
  c.querySelector('.bt').innerHTML = '<b>' + money(t) + '</b><span class="sub">before GST</span>'; }
document.querySelectorAll('.bill tbody').forEach(tot);
async function act(btn, what, extra) { const c = btn.closest('.bill'), was = btn.textContent; btn.disabled = true; btn.textContent = 'Saving...';
  try { await post('/team/api/' + what, {id: c.dataset.id, ...extra}); edited = false; location.reload(); }
  catch (e) { let m = 'Could not save. Try again.'; try { const d = JSON.parse(e).detail; if (typeof d === 'string') m = d; } catch (x) {}
    const er = c.querySelector('.err'); if (er) er.textContent = m; else alert(m); btn.disabled = false; btn.textContent = was; } }
function yes(btn) { act(btn, 'approve', {lines: [...btn.closest('.bill').querySelectorAll('tbody tr')].map(r => ({item: r.dataset.item, unit: r.dataset.unit,
  qty: val(r.querySelector('.qty')) || 0, rate: val(r.querySelector('.rate')) || null}))}); }
function no(btn) { const n = btn.closest('.bill').querySelector('.no'); n.hidden = !n.hidden; if (!n.hidden) n.querySelector('input').focus(); }
async function cash(btn, what) { const was = btn.textContent; btn.disabled = true; btn.textContent = 'Saving...';
  try { await post('/m/api/pending/' + what, {id: btn.closest('.bill').dataset.id}); location.reload(); }
  catch (e) { btn.disabled = false; btn.textContent = was; alert('Could not save. Try again.'); } }
function pane(k) { document.querySelectorAll('.pane').forEach(p => p.hidden = p.id !== 'p-' + k);
  document.querySelectorAll('.ptabs button').forEach(b => b.setAttribute('aria-selected', b.dataset.k === k)); history.replaceState(null, '', '#' + k); }
pane(['approve', 'men', 'today'].includes(location.hash.slice(1)) ? location.hash.slice(1) : document.querySelector('.ptabs').dataset.first);
function rej(btn) { act(btn, 'reject', {reason: btn.closest('.no').querySelector('input').value}); }
function map(btn, la, ln) { const m = btn.closest('.sm').querySelector('.map'), d = 0.006; if (m.innerHTML) { m.innerHTML = ''; return; }
  m.innerHTML = '<iframe title="Map" loading="lazy" src="https://www.openstreetmap.org/export/embed.html?bbox=' + [ln - d, la - d / 2, ln + d, la + d / 2].join('%2C') +
    '&layer=mapnik&marker=' + la + '%2C' + ln + '"></iframe><a target="_blank" rel="noopener" href="https://maps.google.com/?q=' + la + ',' + ln + '">Open in Google Maps</a>'; }
"""


@router.get("/admin/team", response_class=HTMLResponse)
def team_page(token: str = Query(...), lang: str = Query("english"), app: int = Query(0), tab: int = Query(0)):
    biz = admin._biz_by_token(token)
    db = require_db()
    limit = plans.salesmen_allowed(db, biz)
    rows = team.summary(db, biz["id"])
    feed = team.day(db, biz["id"])
    who = {s["id"]: s["name"] for s in rows}
    parties = [{"id": c["id"], "name": c["name"]} for c in admin._all_parties(db, biz["id"])]
    base = settings.public_base_url.rstrip("/") + "/s/"

    if not limit:
        main = (f'<div class="card up"><h3 style="margin:0 0 6px">Add a salesman for Rs 99 a month</h3>'
                '<div class="hint" style="margin:0 0 14px">Each salesman gets an app with only their own parties. They '
                'record visits and cash, and make bills for you to approve. Nothing reaches Tally without your yes. '
                'It works with the ASVA app add-on. Message us on WhatsApp to add one.</div>'
                f'<a href="https://tryasva.com/pricing"><button>See the add-ons</button></a></div>')
    else:
        items = ("".join(_man(s, base, plans.feature(biz, "visit_location")) for s in rows)
                 or '<div class="sm"><div class="sub">No salesmen yet. Add the first one here.</div></div>')
        main = f'<div class="card list">{items}</div>'

    def feed_row(a):
        when = _dt.datetime.fromisoformat(a["created_at"].replace("Z", "+00:00")).astimezone(team.IST).strftime("%I:%M %p")
        what = (f'<span class="pill">₹{_inr(a["amount"])} {escape(a.get("mode") or "")}</span>' if a["kind"] == "collect"
                else '<span class="pill v">visit</span>')
        bits = [escape(a["note"])] if a.get("note") else []
        if a.get("promised_on"):
            bits.append(f'will pay {_dt.date.fromisoformat(a["promised_on"]).strftime("%d %b")}')
        if a.get("lat") is not None:
            bits.append(f'<a target="_blank" rel="noopener" href="https://maps.google.com/?q={a["lat"]},{a["lng"]}">'
                        f'see on map</a>')
        extra = " · ".join(bits)
        return (f'<div class="row"><span class="t">{when}</span> {escape(who.get(a["salesman_id"], ""))} at '
                f'<b>{escape(a["party"])}</b> {what}<div class="hint" style="margin:2px 0 0">{extra}</div></div>')

    side = ""
    if limit:
        left = max(0, limit - len(rows))
        side = (f'<div class="card"><h3 style="margin:0 0 4px">Add a salesman</h3>'
                f'<div class="hint" style="margin:0">{left} of {limit} left on your plan.</div>'
                f'<label>Name</label><input id="nm" maxlength="60" placeholder="Ravi">'
                f'<label>Phone (to send the link)</label><input id="ph" inputmode="tel" placeholder="98400 00000">'
                f'<div style="margin-top:16px"><button onclick="add()" {"disabled" if not left else ""}>Add</button>'
                f'<span id="amsg" class="okmsg"></span></div></div>')
    activity = ('<div class="card feed">'
             + ("".join(feed_row(a) for a in feed[:60]) or '<div class="hint">Nothing logged yet today.</div>')
             + '</div>')

    if limit:
        cash, bills = _cash_waiting(db, biz["id"]), _bills_html(db, biz["id"])
        waiting = len(cash) + len(team_bills.listing(db, biz["id"], ["waiting"]))
        todo = bills + _cash_html(cash) or ('<div class="card"><h3 style="margin:0 0 4px">Nothing to approve</h3>'
                                            '<div class="hint" style="margin:0">Bills your salesmen make and money they collect wait here for your yes.</div></div>')
        n = f' <span class="cnt2">{waiting}</span>' if waiting else ""
        panes = (f'<div class="ptabs" role="tablist" data-first="{"approve" if waiting else "men"}">'
                 f'<button role="tab" data-k="approve" onclick="pane(this.dataset.k)">Approve{n}</button>'
                 '<button role="tab" data-k="men" onclick="pane(this.dataset.k)">Salesmen</button>'
                 '<button role="tab" data-k="today" onclick="pane(this.dataset.k)">Today</button></div>'
                 f'<section class="pane" id="p-approve">{todo}</section>'
                 f'<section class="pane" id="p-men"><div class="team"><div>{main}</div><div>{side}</div></div></section>'
                 f'<section class="pane" id="p-today">{activity}</section>')
    else:
        panes = f'<div style="margin-top:20px">{main}</div>'
    nav = "" if app else admin._topnav(token, lang, "team", biz=biz)
    head = (f'<header><a href="/m" aria-label="Back to ASVA"><svg viewBox="0 0 24 24"><path d="M15 5l-7 7 7 7"/></svg></a><div><b>Team</b>'
            f'<small>{escape(names.clean_business(biz["business_name"] or ""))}</small></div><img src="/logo.png" alt=""></header>') if app and not tab else "<base target=\"_top\"><style>html{background:var(--page)}.wrap{padding-bottom:190px}</style>" if tab else ""
    body = f"""<h1>Team</h1><div class="muted">{escape(biz['business_name'] or '')}</div>
{panes}
<div class="back" id="back"><div class="dlg">
 <div class="hd2" id="dt">Parties</div>
 <div class="bd"><div id="pd" hidden><label for="pday">Day</label><input id="pday" type="date" onchange="plan(cur, this.value)">
  <label for="pnote">What for (optional)</label><input id="pnote" maxlength="200" placeholder="Collect the old bill"><div style="height:14px"></div></div>
  <input id="q" placeholder="Search parties" aria-label="Search parties" oninput="draw()"><div id="pl" style="margin-top:8px"></div></div>
 <div class="ft"><span id="cnt" class="hint" style="margin:0 auto 0 0"></span>
  <button class="ghost" onclick="closeD()">Cancel</button><button onclick="savePick()">Save</button></div>
</div></div>
<script>
const TOKEN = {_js(token)}, PARTIES = {_js(parties)}, OWNER = {_js(team.assigned(db, biz['id']))}, NAMES = {_js(who)};
const PLANS = {_js(team.plans_ahead(db, biz['id']))}, DAY0 = {_js(team._today().isoformat())}, DAYN = {_js((team._today() + _dt.timedelta(days=14)).isoformat())};
let cur = null, chosen = new Set(), planDay = null;
async function post(u, b) {{
  const r = await fetch(u, {{method:'POST', headers:{{'Content-Type':'application/json'}}, body: JSON.stringify({{token: TOKEN, ...b}})}});
  return r.ok ? r.json() : Promise.reject(await r.text());
}}
async function add() {{
  const n = document.getElementById('nm').value.trim(), m = document.getElementById('amsg');
  if (!n) return document.getElementById('nm').focus();
  try {{ const r = await post('/team/api/add', {{name: n, phone: document.getElementById('ph').value}});
    share(n, r.link, document.getElementById('ph').value); location.reload(); }}
  catch (e) {{ m.textContent = 'Could not add'; }}
}}
function share(name, link, phone) {{
  const t = encodeURIComponent('Hi ' + name + ', this is your ASVA Sales app. 1. Install it: ' + location.origin + '/download/ASVA-Sales.apk  2. Then open your own link: ' + link);
  const p = (phone || '').replace(/\\D/g, '').slice(-10);
  window.open('https://wa.me/' + (p.length === 10 ? '91' + p : '') + '?text=' + t, '_blank');
}}
async function drop(id, name) {{
  if (!window.__sure || window.__sure !== id) {{ window.__sure = id; event.target.textContent = 'Sure?'; return; }}
  await post('/team/api/remove', {{salesman_id: id}}); location.reload();
}}
function pick(id) {{
  planDay = null; document.getElementById('pd').hidden = true;
  cur = id; chosen = new Set(Object.keys(OWNER).filter(k => OWNER[k] === id));
  document.getElementById('dt').textContent = 'Parties for ' + NAMES[id];
  document.getElementById('back').style.display = 'flex'; document.getElementById('q').value = ''; draw();
}}
function plan(id, day) {{
  cur = id; planDay = day || DAY0; const p = PLANS.filter(x => x.salesman_id === id && x.day === planDay);
  chosen = new Set(p.map(x => x.client_id));
  document.getElementById('dt').textContent = 'Visits for ' + NAMES[id]; document.getElementById('pd').hidden = false;
  const d = document.getElementById('pday'); d.min = DAY0; d.max = DAYN; d.value = planDay;
  document.getElementById('pnote').value = (p.find(x => x.note) || {{}}).note || '';
  document.getElementById('back').style.display = 'flex'; document.getElementById('q').value = ''; draw();
}}
async function perm(id, el) {{
  el.disabled = true;
  try {{ await post('/team/api/perms', {{salesman_id: id, perms: {{[el.dataset.k]: el.checked}}}}); }}
  catch (e) {{ el.checked = !el.checked; alert('Could not save. Try again.'); }}
  el.disabled = false;
}}
function closeD() {{ document.getElementById('back').style.display = 'none'; }}
function draw() {{
  const q = document.getElementById('q').value.trim().toLowerCase();
  const list = PARTIES.filter(p => (!planDay || OWNER[p.id] === cur) && (!q || p.name.toLowerCase().includes(q)))
    .sort((a, b) => chosen.has(b.id) - chosen.has(a.id)).slice(0, 200);
  const esc = s => s.replace(/[&<>"]/g, c => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}}[c]));
  document.getElementById('pl').innerHTML = list.map(p => {{
    const o = OWNER[p.id] && OWNER[p.id] !== cur ? '<span class="who">' + esc(NAMES[OWNER[p.id]] || '') + '</span>' : '';
    return '<label class="pr"><input type="checkbox" data-id="' + p.id + '"' + (chosen.has(p.id) ? ' checked' : '') +
      ' onchange="tog(this)"> ' + esc(p.name) + o + '</label>';
  }}).join('') || '<div class="hint">No party by that name.</div>';
  document.getElementById('cnt').textContent = chosen.size + ' chosen';
}}
function tog(el) {{ el.checked ? chosen.add(el.dataset.id) : chosen.delete(el.dataset.id); document.getElementById('cnt').textContent = chosen.size + ' chosen'; }}
async function savePick() {{
  if (planDay) {{ await post('/team/api/plan', {{salesman_id: cur, day: planDay, client_ids: [...chosen], note: document.getElementById('pnote').value}});
    return location.reload(); }}
  const was = Object.keys(OWNER).filter(k => OWNER[k] === cur);
  await post('/team/api/assign', {{salesman_id: cur, add: [...chosen], drop: was.filter(k => !chosen.has(k))}});
  location.reload();
}}
{_BILL_JS if limit else ''}
document.addEventListener('keydown', e => {{ if (e.key === 'Escape') closeD(); }});
let edited = false; document.addEventListener('input', () => edited = true);
const busyNow = () => edited || document.getElementById('back').style.display === 'flex' || !!document.querySelector('.map iframe, .no:not([hidden])') ||
  ['INPUT','TEXTAREA'].includes((document.activeElement||{{}}).tagName);
setInterval(() => {{ window.__ASVA_DIRTY__ = busyNow(); }}, 500);
setInterval(() => {{ if (!document.hidden && !busyNow()) location.reload(); }}, 60000);
</script>"""
    return HTMLResponse(admin._ui_translate(
        f'<!doctype html><meta charset="utf-8"><title>{escape(biz.get("business_name") or "ASVA")} - Team</title>'
        f'{FONT + THEME_JS if app else ""}{admin._FAVICON}<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
        f'<style>{admin._CSS}{_TEAM_CSS}{TEAM_SKIN if app else ""}</style>{head}<div class="wrap">{nav}{body}</div>',
        lang))


class AddPayload(BaseModel):
    token: str
    name: str
    phone: Optional[str] = None


class RemovePayload(BaseModel):
    token: str
    salesman_id: str


class AssignPayload(BaseModel):
    token: str
    salesman_id: str
    add: list[str] = []
    drop: list[str] = []


def _mine(db, biz_id: str, salesman_id: str) -> None:
    if salesman_id not in {s["id"] for s in team.salesmen(db, biz_id)}:
        raise HTTPException(status_code=404, detail="no such salesman")


@router.post("/team/api/add")
def team_add(p: AddPayload):
    biz = admin._biz_by_token(p.token)
    db = require_db()
    if not p.name.strip():
        raise HTTPException(status_code=400, detail="name needed")
    if len(team.salesmen(db, biz["id"])) >= plans.salesmen_allowed(db, biz):
        raise HTTPException(status_code=402, detail=f"upgrade to {plans.UPGRADE_FOR['salesmen']} for more salesmen")
    s = team.add(db, biz["id"], p.name, p.phone)
    return {"ok": True, "id": s.get("id"), "link": settings.public_base_url.rstrip("/") + "/s/" + s["token"]}


@router.post("/team/api/remove")
def team_remove(p: RemovePayload):
    biz = admin._biz_by_token(p.token)
    db = require_db()
    _mine(db, biz["id"], p.salesman_id)
    team.remove(db, biz["id"], p.salesman_id)
    return {"ok": True}


@router.post("/team/api/assign")
def team_assign(p: AssignPayload):
    biz = admin._biz_by_token(p.token)
    db = require_db()
    _mine(db, biz["id"], p.salesman_id)
    if p.add:
        team.assign(db, biz["id"], p.salesman_id, p.add)
    # Only take back parties that are still this salesman's (another may have them now).
    owner = team.assigned(db, biz["id"])
    back = [c for c in p.drop if owner.get(c) == p.salesman_id]
    if back:
        team.assign(db, biz["id"], None, back)
    return {"ok": True}


class PermsPayload(BaseModel):
    token: str
    salesman_id: str
    perms: dict


@router.post("/team/api/perms")
def team_perms(p: PermsPayload):
    biz = admin._biz_by_token(p.token)
    db = require_db()
    s = next((x for x in team.salesmen(db, biz["id"]) if x["id"] == p.salesman_id), None)
    if not s:
        raise HTTPException(status_code=404, detail="no such salesman")
    return {"ok": True, "perms": team.set_perms(db, biz["id"], s, p.perms)}


class PlanPayload(BaseModel):
    token: str
    salesman_id: str
    day: str
    client_ids: list[str] = []
    note: Optional[str] = ""


@router.post("/team/api/plan")
def team_plan(p: PlanPayload):
    """The salesman's agenda for a day: which of their parties to visit."""
    biz = admin._biz_by_token(p.token)
    db = require_db()
    _mine(db, biz["id"], p.salesman_id)
    try:
        team.set_plan(db, biz["id"], p.salesman_id, p.day, p.client_ids, p.note or "")
    except ValueError:
        raise HTTPException(status_code=400, detail="Pick a day in the next two weeks.")
    return {"ok": True}


class ApprovePayload(BaseModel):
    token: str
    id: str
    lines: Optional[list[dict]] = None


class BillPayload(BaseModel):
    token: str
    id: str
    reason: Optional[str] = ""


class TypedPayload(BaseModel):
    token: str
    id: str
    ok: bool
    number: Optional[str] = ""
    error: Optional[str] = ""


@router.post("/team/api/approve")
def team_approve(p: ApprovePayload):
    biz = admin._biz_by_token(p.token)
    try:
        team_bills.approve(require_db(), biz["id"], p.id, p.lines)
    except LookupError:
        raise HTTPException(status_code=404, detail="no such bill")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True}


@router.post("/team/api/reject")
def team_reject(p: BillPayload):
    biz = admin._biz_by_token(p.token)
    if not team_bills.reject(require_db(), biz["id"], p.id, p.reason or ""):
        raise HTTPException(status_code=409, detail="This bill was already handled.")
    return {"ok": True}


@router.post("/team/api/done")
def team_done(p: BillPayload):
    """The owner made this bill in Tally by hand: do not offer to type it."""
    biz = admin._biz_by_token(p.token)
    if not team_bills.mark_done(require_db(), biz["id"], p.id):
        raise HTTPException(status_code=409, detail="This bill was already handled.")
    return {"ok": True}


@router.get("/team/api/waiting")
def team_waiting(token: str = Query(...)):
    """For the phone app's Today: is there a team, and how many bills wait for a yes."""
    biz = admin._biz_by_token(token)
    db = require_db()
    return {"allowed": plans.feature(biz, "salesmen"), "team": len(team.salesmen(db, biz["id"])),
            "waiting": len(team_bills.listing(db, biz["id"], ["waiting"])) + len(_cash_waiting(db, biz["id"]))}


# Tally Voice on the shop PC: what to type, take one, how it went.
@router.get("/team/api/approved")
def team_approved(token: str = Query(...)):
    biz = admin._biz_by_token(token)
    return {"bills": team_bills.for_tally(require_db(), biz["id"])}


@router.post("/team/api/claim")
def team_claim(p: BillPayload):
    biz = admin._biz_by_token(p.token)
    return {"ok": team_bills.claim(require_db(), biz["id"], p.id)}


@router.post("/team/api/typed")
def team_typed(p: TypedPayload):
    biz = admin._biz_by_token(p.token)
    db = require_db()
    ok = (team_bills.mark_done(db, biz["id"], p.id, p.number or "") if p.ok
          else team_bills.release(db, biz["id"], p.id, p.error or ""))
    return {"ok": ok}


# ── The salesman's app ────────────────────────────────────────────────

def _salesman(token: str, work: bool = False):
    """The salesman behind a link. work=True also needs the duty switch on."""
    db = require_db()
    s = team.by_token(db, token)
    if not s:
        raise HTTPException(status_code=404, detail="gone")
    biz = (db.table("businesses").select("id, business_name, plan, plan_expires_on").eq("id", s["business_id"])
           .limit(1).execute().data or [{}])[0]
    if not plans.feature(biz, "salesmen"):
        raise HTTPException(status_code=402, detail="The shop's plan no longer includes salesmen.")
    if work and not team.on_duty(s):
        raise HTTPException(status_code=409, detail="Turn on duty first.")
    return db, s, biz


class LogPayload(BaseModel):
    client_id: str
    note: Optional[str] = ""
    promised_on: Optional[str] = None
    amount: Optional[float] = None
    mode: Optional[str] = "cash"
    lat: Optional[float] = None
    lng: Optional[float] = None


class DutyPayload(BaseModel):
    on: Optional[bool] = None          # None = only "I am here now"
    lat: Optional[float] = None
    lng: Optional[float] = None


class NewBillPayload(BaseModel):
    client_id: str
    lines: list[dict]
    note: Optional[str] = ""
    key: Optional[str] = None


@router.get("/s/{token}/api")
def salesman_data(token: str):
    db, s, biz = _salesman(token)
    acts = team.day(db, biz["id"], salesman_id=s["id"])
    start = team._day_start_utc(team._today())
    bills = team_bills.listing(db, biz["id"], ["waiting", "approved", "typing", "done", "rejected"], salesman_id=s["id"])
    parties, can = team.parties_for(db, biz["id"], s["id"]), team.can(s)
    agenda = team.agenda(db, biz["id"], s["id"], parties)
    if not can["dues"]:                     # the owner keeps what each party owes to themselves
        agenda = [a for a in agenda if a.get("why") not in ("late", "silent")]
        parties = [{**p, "due": 0, "late_days": 0} for p in parties]
    if not can["rates"]:                    # the rates the owner typed on approval stay the owner's (22 Dec)
        bills = [{**b, "total": None, "lines": [{**ln, "rate": None} if isinstance(ln, dict) else ln
                                                 for ln in (b.get("lines") or [])]} for b in bills]
    return {"name": s["name"], "can": can, "shop": names.clean_business(biz.get("business_name") or ""),
            "parties": parties, "agenda": agenda, "day": team._today().isoformat(),
            "today": [{k: a.get(k) for k in ("party", "kind", "amount", "mode", "note", "promised_on", "created_at")} for a in acts],
            "bills": [{**{k: b.get(k) for k in ("id", "party", "lines", "total", "status", "reason", "tally_number", "created_at")},
                       "today": str(b.get("created_at") or "") >= start} for b in bills],
            "on": team.on_duty(s), "since": s.get("duty_at"),
            "location": bool(plans.feature(biz, "visit_location"))}


@router.get("/s/{token}/api/party")
def salesman_party(token: str, id: str = Query(...)):
    db, s, biz = _salesman(token)
    p = team.party(db, biz["id"], s["id"], id)
    if not p:
        raise HTTPException(status_code=403, detail="This party is not yours.")
    can = team.can(s)
    return {**p, **({} if can["dues"] else {"bills": [], "pay_link": None}), **({} if can["rates"] else {"rates": {}})}


@router.get("/s/{token}/api/items")
def salesman_items(token: str):
    db, s, biz = _salesman(token)
    rows = team.items(db, biz["id"])
    return {"items": rows if team.can(s)["rates"] else [{**i, "rate": None} for i in rows]}


@router.post("/s/{token}/api/duty")
def salesman_duty(token: str, p: DutyPayload):
    db, s, biz = _salesman(token)
    team.set_duty(db, s, p.on, p.lat, p.lng, keep_location=bool(plans.feature(biz, "visit_location")))
    return {"ok": True}


@router.post("/s/{token}/api/log")
def salesman_log(token: str, p: LogPayload):
    db, s, biz = _salesman(token, work=True)
    if p.amount and not team.can(s)["collect"]:
        raise HTTPException(status_code=403, detail="The shop has not allowed you to take payments.")
    where = bool(plans.feature(biz, "visit_location"))
    r = team.log_visit(db, s, p.client_id, note=p.note or "", promised_on=p.promised_on, amount=p.amount,
                       mode=p.mode or "cash", lat=p.lat, lng=p.lng, keep_location=where)
    if not r["ok"]:
        raise HTTPException(status_code=400, detail=r["error"])
    team.set_duty(db, s, None, p.lat, p.lng, keep_location=where)
    return r


@router.post("/s/{token}/api/number")
def salesman_number(token: str, tasks: BackgroundTasks, p: dict = Body(...)):
    """The salesman is with the customer: he can give the right WhatsApp number when ours is missing or not working."""
    from app.routers.tally import _normalize_phone
    db, s, biz = _salesman(token, work=True)
    client = team.owns(db, biz["id"], s["id"], str(p.get("client_id") or ""))
    if not client:
        raise HTTPException(status_code=403, detail="This party is not yours.")
    phone = _normalize_phone(str(p.get("number") or ""))
    if not phone:
        raise HTTPException(status_code=400, detail="Enter the 10 digit mobile number.")
    if not team.number_wanted(db, biz["id"], client["id"]):
        raise HTTPException(status_code=403, detail="This number is working. Ask the shop to change it.")
    db.table("clients").update({"whatsapp_number": phone}).eq("id", client["id"]).eq("business_id", biz["id"]).execute()
    tasks.add_task(whatsapp.notify_owner, biz["id"],
                   f"{s['name']} set the WhatsApp number of {client['name']} to {phone[-10:]}. "
                   "Reminders will go there. Change it in ASVA if it is wrong.", template_name="team_number")
    return {"ok": True, "number": phone}


@router.post("/s/{token}/api/bill")
def salesman_bill(token: str, p: NewBillPayload, tasks: BackgroundTasks):
    db, s, biz = _salesman(token, work=True)
    can = team.can(s)
    if not can["bills"]:
        raise HTTPException(status_code=403, detail="The shop has not allowed you to make bills.")
    lines = p.lines if can["rates"] else [{**ln, "rate": None} for ln in p.lines if isinstance(ln, dict)]
    client = team.owns(db, biz["id"], s["id"], p.client_id)
    if not client:
        raise HTTPException(status_code=403, detail="This party is not yours.")
    try:
        b = team_bills.create(db, s, client, lines, p.note or "", p.key)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    # One message when the first bill starts waiting, not one for each.
    if not b.get("again") and len(team_bills.listing(db, biz["id"], ["waiting"])) == 1:
        tasks.add_task(whatsapp.notify_owner, biz["id"],
                       f"{s['name']} made a bill for {client['name']}: Rs {_inr(b['total'])} before GST. "
                       f"Open ASVA to approve it.", template_name="team_bill")
    return {"ok": True, "id": b.get("id"), "status": b["status"]}


_LAUNCH_HTML = r"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><meta name="theme-color" content="#17211b">
<title>ASVA Sales</title><link rel="icon" href="/logo.png">
<style>body{margin:0;min-height:100vh;display:flex;flex-direction:column;justify-content:center;padding:32px 24px;box-sizing:border-box;
background:#17211b;color:#f2f6f3;font:16px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
img{width:64px;height:64px;border-radius:18px}h1{font-size:1.6rem;margin:22px 0 8px;letter-spacing:-.02em}p{color:#a3bcab;margin:0 0 22px}
input{width:100%;box-sizing:border-box;height:54px;border-radius:16px;border:1px solid #2d4034;background:#22312a;color:#f2f6f3;padding:0 16px;font-size:16px}
button{margin-top:12px;width:100%;height:54px;border:0;border-radius:16px;background:#F2B705;color:#14201B;font-weight:700;font-size:1rem}
small{display:block;margin-top:14px;color:#f0a8a0;min-height:1.4em}</style>
<img src="/logo.png" alt=""><h1>Your sales app</h1>
<p>Open the link your shop sent you on WhatsApp once. After that, this app opens straight to your parties.</p>
<input id="l" placeholder="Paste the link here" autocomplete="off" aria-label="Your link">
<button onclick="go()">Open</button><small id="e" role="alert"></small>
<script>
let s = null; try { s = localStorage.getItem('asva_sales'); } catch (e) {}
if (s && /^\/s\/[\w-]{16,}$/.test(s)) location.replace(s);
function go() { const m = document.getElementById('l').value.match(/\/s\/([\w-]{16,})/);
  if (m) location.href = '/s/' + m[1]; else document.getElementById('e').textContent = 'That is not your ASVA link. Ask the shop to send it again.'; }
</script></html>"""


@router.get("/s", response_class=HTMLResponse)
def salesman_launch():
    """The ASVA Sales app opens here: straight on to the salesman's own link once it has been opened on this phone."""
    return HTMLResponse(_LAUNCH_HTML)


@router.get("/s/sw.js")
def salesman_worker():
    from app.services import push
    return PlainTextResponse(push.WORKER_JS, media_type="application/javascript", headers={"Cache-Control": "no-store"})


@router.post("/s/{token}/api/alerts")
def salesman_alerts(token: str, p: dict = Body(...)):
    """This phone wants the morning note about today's stops."""
    from app.services import push
    db, s, biz = _salesman(token)
    if not push.add(db, biz["id"], str(p.get("endpoint") or ""), s["id"]):
        raise HTTPException(status_code=400, detail="This phone cannot get alerts.")
    return {"ok": True}


@router.get("/s/{token}/app.webmanifest")
def salesman_manifest(token: str):
    home = f"/s/{quote(token, safe='')}"
    return JSONResponse({"name": "ASVA Sales", "short_name": "ASVA Sales", "id": home, "start_url": home, "scope": home,
                         "display": "standalone", "background_color": "#14201B", "theme_color": "#17211b",
                         "icons": [{"src": "/logo.png", "sizes": "512x512", "type": "image/png", "purpose": p}
                                   for p in ("any", "maskable")]}, media_type="application/manifest+json")


@router.get("/s/{token}", response_class=HTMLResponse)
def salesman_page(token: str):
    try:
        _salesman(token)
    except HTTPException as e:
        return HTMLResponse('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
                            '<title>ASVA</title><body style="font-family:system-ui;padding:40px 24px;color:#132019">'
                            '<h2 style="margin:0 0 8px">This app is switched off</h2>'
                            '<p style="color:#63746a">Ask the shop if you still need it.</p>'
                            "<script>try{localStorage.removeItem('asva_sales')}catch(e){}</script>", status_code=e.status_code)
    from app.services import push
    home = f"/s/{quote(token, safe='')}"
    return HTMLResponse(SALESMAN_HTML.replace("__API__", _js(home + "/api")).replace("__BASE__", home)
                        .replace("__TICK__", _js(TICK)).replace("__ALERTS__", push.CLIENT_JS))
