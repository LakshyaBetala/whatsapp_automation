"""Team: the owner's salesmen page (/admin/team) and each salesman's phone page (/s/<link>).

The owner adds a salesman, shares the link on WhatsApp themselves, and gives them
parties. The salesman sees only those parties with what each owes, and logs a
visit, a promised date (pauses reminders, like a customer's own promise) or money
collected (waits in Payments for the owner to confirm before it goes to Tally).
"""
from __future__ import annotations

import datetime as _dt
import json
from html import escape
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from app.config import settings
from app.db import require_db
from app.routers import admin
from app.services import plans, team

router = APIRouter(tags=["team"])


def _js(v) -> str:
    """JSON safe to put inside a <script> tag."""
    return json.dumps(v).replace("</", "<\\/")


def _inr(v) -> str:
    from decimal import Decimal
    from app.services.templates import inr_digits
    return inr_digits(Decimal(str(v or 0)))


_TEAM_CSS = """
 .team{display:grid;grid-template-columns:minmax(0,1fr) 340px;gap:22px;align-items:start;margin-top:20px}
 @media(max-width:900px){.team{grid-template-columns:1fr}}
 .sm{display:flex;align-items:center;gap:14px;padding:16px 18px;border-bottom:1px solid #F2F1EE}
 .sm:last-child{border-bottom:0}
 .sm .nm{font-weight:600}.sm .sub{color:#787774;font-size:.84rem;margin-top:2px}
 .sm .fig{margin-left:auto;text-align:right;font-variant-numeric:tabular-nums}
 .sm .fig b{display:block;font-size:1.1rem}
 .sm .acts{display:flex;gap:6px;margin-left:12px}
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
"""


@router.get("/admin/team", response_class=HTMLResponse)
def team_page(token: str = Query(...), lang: str = Query("english")):
    biz = admin._biz_by_token(token)
    db = require_db()
    limit = plans.feature(biz, "salesmen")
    rows = team.summary(db, biz["id"])
    feed = team.day(db, biz["id"])
    names = {s["id"]: s["name"] for s in rows}
    parties = [{"id": c["id"], "name": c["name"]} for c in admin._all_parties(db, biz["id"])]
    base = settings.public_base_url.rstrip("/") + "/s/"

    if not limit:
        main = (f'<div class="card up"><h3 style="margin:0 0 6px">Salesmen come with the Collect plan</h3>'
                f'<div class="hint" style="margin:0 0 14px">Give each salesman a link on their phone: they see only '
                f'their parties and what each owes, and log visits, promised dates and cash collected. '
                f'You confirm the cash before it goes into Tally.</div>'
                f'<a href="https://tryasva.com/pricing"><button>See Collect</button></a></div>')
    else:
        items = "".join(
            f'<div class="sm"><div><div class="nm">{escape(s["name"])}</div>'
            f'<div class="sub">{s["parties"]} parties · {s["visits"]} visits today'
            f'{" · " + str(s["promises"]) + " promised" if s["promises"] else ""}</div></div>'
            f'<div class="fig"><b>₹{_inr(s["collected"])}</b><span class="sub">collected today</span></div>'
            f'<div class="acts"><button class="ghost" onclick="pick({escape(_js(s["id"]))})">Parties</button>'
            f'<button class="ghost" onclick="share({escape(_js(s["name"]))},{escape(_js(base + s["token"]))},'
            f'{escape(_js(s.get("phone") or ""))})">Send link</button>'
            f'<button class="ghost" onclick="drop({escape(_js(s["id"]))},{escape(_js(s["name"]))})">Remove</button></div></div>'
            for s in rows) or '<div class="sm"><div class="sub">No salesmen yet. Add the first one on the right.</div></div>'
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
        return (f'<div class="row"><span class="t">{when}</span> {escape(names.get(a["salesman_id"], ""))} at '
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
    side += (f'<div class="card feed" style="margin-top:16px"><h3 style="margin:0 0 6px">Today</h3>'
             + ("".join(feed_row(a) for a in feed[:60]) or '<div class="hint">Nothing logged yet today.</div>')
             + '</div>')

    body = f"""<h1>Team</h1><div class="muted">{escape(biz['business_name'] or '')}</div>
<div class="team"><div>{main}</div><div>{side}</div></div>
<div class="back" id="back"><div class="dlg">
 <div class="hd2" id="dt">Parties</div>
 <div class="bd"><input id="q" placeholder="Search parties" oninput="draw()"><div id="pl" style="margin-top:8px"></div></div>
 <div class="ft"><span id="cnt" class="hint" style="margin:0 auto 0 0"></span>
  <button class="ghost" onclick="closeD()">Cancel</button><button onclick="savePick()">Save</button></div>
</div></div>
<script>
const TOKEN = {_js(token)}, PARTIES = {_js(parties)}, OWNER = {_js(team.assigned(db, biz['id']))}, NAMES = {_js(names)};
let cur = null, chosen = new Set();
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
  const t = encodeURIComponent('Hi ' + name + ', open this on your phone to see your parties and log collections: ' + link);
  const p = (phone || '').replace(/\\D/g, '').slice(-10);
  window.open('https://wa.me/' + (p.length === 10 ? '91' + p : '') + '?text=' + t, '_blank');
}}
async function drop(id, name) {{
  if (!window.__sure || window.__sure !== id) {{ window.__sure = id; event.target.textContent = 'Sure?'; return; }}
  await post('/team/api/remove', {{salesman_id: id}}); location.reload();
}}
function pick(id) {{
  cur = id; chosen = new Set(Object.keys(OWNER).filter(k => OWNER[k] === id));
  document.getElementById('dt').textContent = 'Parties for ' + NAMES[id];
  document.getElementById('back').style.display = 'flex'; document.getElementById('q').value = ''; draw();
}}
function closeD() {{ document.getElementById('back').style.display = 'none'; }}
function draw() {{
  const q = document.getElementById('q').value.trim().toLowerCase();
  const list = PARTIES.filter(p => !q || p.name.toLowerCase().includes(q))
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
  const was = Object.keys(OWNER).filter(k => OWNER[k] === cur);
  await post('/team/api/assign', {{salesman_id: cur, add: [...chosen], drop: was.filter(k => !chosen.has(k))}});
  location.reload();
}}
document.addEventListener('keydown', e => {{ if (e.key === 'Escape') closeD(); }});
setInterval(function(){{ try{{ window.__ASVA_DIRTY__ = document.getElementById('back').style.display === 'flex' ||
  ['INPUT','TEXTAREA'].includes((document.activeElement||{{}}).tagName); }}catch(e){{}} }}, 500);
</script>"""
    return HTMLResponse(admin._ui_translate(
        f'<!doctype html><meta charset="utf-8"><title>{escape(biz.get("business_name") or "ASVA")} - Team</title>'
        f'{admin._FAVICON}<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<style>{admin._CSS}{_TEAM_CSS}</style><div class="wrap">{admin._topnav(token, lang, "team")}{body}</div>',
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
    if len(team.salesmen(db, biz["id"])) >= plans.feature(biz, "salesmen"):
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


# ── The salesman's phone page ─────────────────────────────────────────

def _salesman(token: str):
    db = require_db()
    s = team.by_token(db, token)
    if not s:
        raise HTTPException(status_code=404, detail="This link is no longer active. Ask the shop for a new one.")
    biz = (db.table("businesses").select("id, business_name, plan").eq("id", s["business_id"])
           .limit(1).execute().data or [{}])[0]
    if not plans.feature(biz, "salesmen"):
        raise HTTPException(status_code=402, detail="The shop's plan no longer includes salesmen.")
    return db, s, biz


class LogPayload(BaseModel):
    client_id: str
    note: Optional[str] = ""
    promised_on: Optional[str] = None
    amount: Optional[float] = None
    mode: Optional[str] = "cash"
    lat: Optional[float] = None
    lng: Optional[float] = None


@router.get("/s/{token}/api")
def salesman_data(token: str):
    db, s, biz = _salesman(token)
    acts = team.day(db, biz["id"], salesman_id=s["id"])
    return {"name": s["name"], "shop": biz.get("business_name") or "", "parties": team.parties_for(db, biz["id"], s["id"]),
            "today": [{k: a.get(k) for k in ("party", "kind", "amount", "mode", "promised_on", "created_at")} for a in acts],
            "location": bool(plans.feature(biz, "visit_location"))}


@router.post("/s/{token}/api/log")
def salesman_log(token: str, p: LogPayload):
    db, s, biz = _salesman(token)
    r = team.log_visit(db, s, p.client_id, note=p.note or "", promised_on=p.promised_on, amount=p.amount,
                       mode=p.mode or "cash", lat=p.lat, lng=p.lng,
                       keep_location=bool(plans.feature(biz, "visit_location")))
    if not r["ok"]:
        raise HTTPException(status_code=400, detail=r["error"])
    return r


@router.get("/s/{token}", response_class=HTMLResponse)
def salesman_page(token: str):
    try:
        _salesman(token)
    except HTTPException as e:
        return HTMLResponse(f'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                            f'<title>ASVA</title><body style="font-family:system-ui;padding:40px 24px;color:#2F3437">'
                            f'<h2 style="margin:0 0 8px">Link not active</h2><p style="color:#787774">{escape(str(e.detail))}</p>',
                            status_code=e.status_code)
    return HTMLResponse(_SALESMAN_HTML.replace("__API__", _js(f"/s/{quote(token)}/api")))


_SALESMAN_HTML = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#F7F6F3"><title>My parties</title>
<style>
 *{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
 body{margin:0;font-family:system-ui,-apple-system,'Segoe UI',sans-serif;background:#F7F6F3;color:#2F3437;
  padding:env(safe-area-inset-top) 0 calc(env(safe-area-inset-bottom) + 20px)}
 header{padding:22px 18px 10px}
 .shop{color:#787774;font-size:.85rem}
 h1{margin:2px 0 0;font-size:1.45rem;letter-spacing:-.02em}
 .stats{display:grid;grid-template-columns:1fr 1fr;gap:10px;padding:8px 18px 4px}
 .st{background:#fff;border:1px solid #EAEAEA;border-radius:14px;padding:14px}
 .st b{display:block;font-size:1.35rem;font-variant-numeric:tabular-nums;letter-spacing:-.02em}
 .st span{color:#787774;font-size:.78rem}
 .search{margin:14px 18px 6px;position:sticky;top:0;z-index:2}
 input,select,textarea{font:inherit;font-size:16px;width:100%;padding:12px 14px;border:1px solid #E3E2DE;border-radius:12px;background:#fff;color:inherit}
 ul{list-style:none;margin:8px 0 0;padding:0 18px}
 li{background:#fff;border:1px solid #EAEAEA;border-radius:14px;padding:14px 16px;margin-bottom:8px;display:flex;align-items:center;gap:12px;cursor:pointer;min-height:64px}
 li:active{transform:scale(.99)}
 li>div:first-child{min-width:0;overflow-wrap:anywhere}
 .pn{font-weight:600}.pl{color:#787774;font-size:.8rem;margin-top:3px}
 .late{color:#9F2F2D}
 .amt{margin-left:auto;font-weight:700;font-variant-numeric:tabular-nums;white-space:nowrap}
 .done{font-size:.72rem;font-weight:600;color:#346538;background:#EDF3EC;border-radius:9999px;padding:2px 8px;margin-left:6px}
 .empty{color:#787774;text-align:center;padding:40px 20px}
 .sheet{position:fixed;inset:0;background:rgba(15,15,15,.35);display:none;align-items:flex-end;z-index:9}
 .card{background:#fff;width:100%;border-radius:20px 20px 0 0;padding:20px 18px calc(env(safe-area-inset-bottom) + 18px);max-height:92vh;overflow:auto}
 .card h2{margin:0;font-size:1.2rem}.card .sub{color:#787774;font-size:.88rem;margin:2px 0 14px}
 .tabs{display:grid;grid-template-columns:1fr 1fr;background:#F2F1EE;border-radius:12px;padding:4px;margin-bottom:14px}
 .tabs button{border:0;background:none;padding:10px;border-radius:9px;font:inherit;font-weight:600;color:#787774}
 .tabs button.on{background:#fff;color:#2F3437;box-shadow:0 1px 2px rgba(0,0,0,.06)}
 label{display:block;font-size:.8rem;color:#787774;margin:12px 0 6px}
 .modes{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}
 .modes button{padding:11px;border:1px solid #E3E2DE;background:#fff;border-radius:12px;font:inherit;font-weight:600;color:#55534E}
 .modes button.on{border-color:#0a7d33;color:#0a7d33;background:#F1F8F2}
 .go{width:100%;margin-top:18px;padding:15px;border:0;border-radius:14px;background:#0a7d33;color:#fff;font:inherit;font-size:1.02rem;font-weight:600}
 .go:disabled{opacity:.5}
 .cancel{width:100%;margin-top:8px;padding:12px;border:0;background:none;color:#787774;font:inherit}
 .call{color:#0a7d33;text-decoration:none;font-weight:600;font-size:.88rem}
 .toast{position:fixed;left:50%;bottom:calc(env(safe-area-inset-bottom) + 24px);transform:translateX(-50%);background:#2F3437;color:#fff;padding:11px 18px;border-radius:9999px;font-size:.9rem;opacity:0;transition:opacity .2s;pointer-events:none}
 .toast.show{opacity:1}
 .hint{color:#787774;font-size:.8rem;margin-top:8px}
</style>
<body>
<header><div class="shop" id="shop">&nbsp;</div><h1 id="hi">My parties</h1></header>
<div class="stats"><div class="st"><b id="col">₹0</b><span>collected today</span></div>
 <div class="st"><b id="vis">0</b><span>visits today</span></div></div>
<div class="search"><input id="q" type="search" placeholder="Search party" oninput="draw()" autocomplete="off"></div>
<ul id="list"><li class="empty" style="display:block">Loading…</li></ul>
<div class="sheet" id="sheet" onclick="if(event.target===this)closeS()"><div class="card" role="dialog" aria-modal="true" aria-labelledby="pt">
 <h2 id="pt"></h2><div class="sub" id="ps"></div>
 <div class="tabs"><button id="t1" class="on" onclick="tab('collect')">Got payment</button><button id="t2" onclick="tab('visit')">Visited</button></div>
 <div id="fc"><label for="amt">Amount (₹)</label><input id="amt" inputmode="decimal" placeholder="0">
  <label>How</label><div class="modes"><button data-m="cash" class="on">Cash</button><button data-m="upi">UPI</button><button data-m="cheque">Cheque</button></div></div>
 <label for="pd">Will pay on (optional)</label><input id="pd" type="date">
 <label for="nt">Note (optional)</label><input id="nt" maxlength="300" placeholder="e.g. owner not in, come Monday">
 <div class="hint" id="lh"></div>
 <button class="go" id="go" onclick="save()">Save</button><button class="cancel" onclick="closeS()">Cancel</button>
</div></div>
<div class="toast" id="toast"></div>
<script>
const API = __API__;
let D = {parties: [], today: []}, cur = null, kind = 'collect', mode = 'cash';
const $ = id => document.getElementById(id);
const inr = n => '₹' + Number(n || 0).toLocaleString('en-IN', {maximumFractionDigits: 0});
const esc = s => String(s || '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
async function load() {
  const r = await fetch(API); if (!r.ok) { $('list').innerHTML = '<li class="empty" style="display:block">This link is not active.</li>'; return; }
  D = await r.json(); $('shop').textContent = D.shop; $('hi').textContent = 'Hi ' + D.name;
  $('col').textContent = inr(D.today.filter(a => a.kind === 'collect').reduce((s, a) => s + Number(a.amount || 0), 0));
  $('vis').textContent = D.today.length; draw();
}
function draw() {
  const q = $('q').value.trim().toLowerCase(), seen = new Set(D.today.map(a => a.party));
  const l = D.parties.filter(p => !q || p.name.toLowerCase().includes(q));
  $('list').innerHTML = l.map((p, i) => '<li onclick="openS(\\'' + p.id + '\\')"><div><div class="pn">' + esc(p.name) +
    (seen.has(p.name) ? '<span class="done">done</span>' : '') + '</div><div class="pl' + (p.late_days > 30 ? ' late' : '') + '">' +
    (p.due > 0 ? (p.late_days ? p.late_days + ' days late' : 'not due yet') : 'nothing due') + '</div></div><div class="amt">' + inr(p.due) + '</div></li>').join('')
    || '<li class="empty" style="display:block">' + (D.parties.length ? 'No party by that name.' : 'The shop has not given you any parties yet.') + '</li>';
}
function openS(id) {
  cur = D.parties.find(p => p.id === id); $('pt').textContent = cur.name;
  const ph = (cur.phone || '').replace(/\\D/g, '').slice(-10);
  $('ps').innerHTML = inr(cur.due) + ' due' + (ph.length === 10 ? ' · <a class="call" href="tel:+91' + ph + '">Call</a>' : '');
  $('amt').value = ''; $('pd').value = ''; $('nt').value = ''; tab('collect');
  $('pd').min = new Date().toISOString().slice(0, 10);
  $('lh').textContent = D.location ? 'Your location is saved with this entry so the shop knows the visit happened.' : '';
  $('sheet').style.display = 'flex'; setTimeout(() => $('amt').focus(), 50);
}
function closeS() { $('sheet').style.display = 'none'; }
function tab(k) { kind = k; $('t1').classList.toggle('on', k === 'collect'); $('t2').classList.toggle('on', k === 'visit'); $('fc').style.display = k === 'collect' ? '' : 'none'; }
document.querySelectorAll('.modes button').forEach(b => b.onclick = () => { mode = b.dataset.m; document.querySelectorAll('.modes button').forEach(x => x.classList.toggle('on', x === b)); });
function where() {
  return new Promise(ok => { if (!D.location || !navigator.geolocation) return ok({});
    navigator.geolocation.getCurrentPosition(p => ok({lat: p.coords.latitude, lng: p.coords.longitude}), () => ok({}), {timeout: 6000, maximumAge: 120000}); });
}
async function save() {
  const amt = kind === 'collect' ? Number(($('amt').value || '').replace(/[^0-9.]/g, '')) : null;
  if (kind === 'collect' && !(amt > 0)) return $('amt').focus();
  $('go').disabled = true; $('go').textContent = 'Saving…';
  try {
    const body = {client_id: cur.id, amount: amt, mode, promised_on: $('pd').value || null, note: $('nt').value, ...(await where())};
    const r = await fetch(API + '/log', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
    if (!r.ok) throw 0;
    closeS(); toast(kind === 'collect' ? inr(amt) + ' saved. The shop will confirm it.' : 'Visit saved'); load();
  } catch (e) { toast('Could not save. Check your internet and try again.'); }
  $('go').disabled = false; $('go').textContent = 'Save';
}
function toast(t) { $('toast').textContent = t; $('toast').classList.add('show'); setTimeout(() => $('toast').classList.remove('show'), 2600); }
document.addEventListener('keydown', e => { if (e.key === 'Escape') closeS(); });
load();
</script>"""
