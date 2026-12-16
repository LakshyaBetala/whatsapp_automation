"""Salesmen on the phone: take an order at the customer's shop, the owner confirms it (17 Dec 2026).

The owner adds a salesman by name (phone app > Setup > Salesmen) and sends him his link, /m/s?k=<key>. The key is
the salesman's own (table salesmen, migration 072), never the shop's token, so the link can do three things only:
find a party, see what that party owes, and put in an order in his own words. The order is an ordinary Order Desk
draft (orders.capture: matched, priced, nothing sent to anyone) marked taken_by, and shows on the owner's Today like
a customer's WhatsApp order. Removing the salesman kills the link at once.

  owner (shop token):  GET /m/api/salesmen   POST /m/api/salesmen   POST /m/api/salesmen/remove
  salesman (his key):  GET /m/api/s/me   GET /m/api/s/parties?q=   POST /m/api/s/order   GET /m/s (the page)
"""
from __future__ import annotations

import datetime as _dt
import logging
import secrets

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from app.db import require_db
from app.routers.mobile import _biz, _inr, _owes

log = logging.getLogger(__name__)
router = APIRouter(prefix="/m")
MAX_SALESMEN = 30


def _no_table(e: Exception) -> HTTPException:
    log.warning("salesmen table missing? %s", e)
    return HTTPException(status_code=503, detail="Salesmen are not set up on this server yet.")


# ── the owner ────────────────────────────────────────────────────────────
def _link(key: str) -> str:
    from app.config import settings
    return (settings.public_base_url or "https://app.tryasva.com").rstrip("/") + "/m/s?k=" + key


@router.get("/api/salesmen")
def salesmen_list(token: str = Query("")):
    biz = _biz(token)
    db = require_db()
    try:
        rows = (db.table("salesmen").select("id, name, key, created_at").eq("business_id", biz["id"])
                .is_("revoked_at", "null").order("created_at").execute()).data or []
    except Exception as e:
        raise _no_table(e)
    since = _dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=7)
    try:
        taken = (db.table("orders").select("taken_by").eq("business_id", biz["id"])
                 .gte("created_at", since.isoformat()).execute()).data or []
    except Exception:
        taken = []
    n = {}
    for t in taken:
        if t.get("taken_by"):
            n[t["taken_by"]] = n.get(t["taken_by"], 0) + 1
    return {"salesmen": [{"id": r["id"], "name": r["name"], "link": _link(r["key"]),
                          "orders_week": n.get(r["name"], 0)} for r in rows]}


class _Add(BaseModel):
    token: str
    name: str = Field(min_length=1, max_length=40)


@router.post("/api/salesmen")
def salesmen_add(p: _Add):
    biz = _biz(p.token)
    db = require_db()
    name = " ".join(p.name.split())
    try:
        live = (db.table("salesmen").select("id, name").eq("business_id", biz["id"])
                .is_("revoked_at", "null").execute()).data or []
    except Exception as e:
        raise _no_table(e)
    if len(live) >= MAX_SALESMEN:
        raise HTTPException(status_code=409, detail=f"Up to {MAX_SALESMEN} salesmen.")
    if any(r["name"].lower() == name.lower() for r in live):
        raise HTTPException(status_code=409, detail=f"{name} is already added.")
    key = secrets.token_urlsafe(18)
    db.table("salesmen").insert({"business_id": biz["id"], "name": name, "key": key}).execute()
    return {"ok": True, "name": name, "link": _link(key)}


class _Remove(BaseModel):
    token: str
    id: str


@router.post("/api/salesmen/remove")
def salesmen_remove(p: _Remove):
    biz = _biz(p.token)
    require_db().table("salesmen").update({"revoked_at": _dt.datetime.now(_dt.timezone.utc).isoformat()}) \
        .eq("id", p.id).eq("business_id", biz["id"]).execute()
    return {"ok": True}


# ── the salesman ─────────────────────────────────────────────────────────
def _salesman(key: str) -> tuple[dict, dict]:
    """(salesman, shop) for a live key, else 401. The key is long and random; nothing else is accepted."""
    if not key or len(key) < 16:
        raise HTTPException(status_code=401, detail="This link is not valid. Ask the shop for a new one.")
    db = require_db()
    try:
        s = (db.table("salesmen").select("id, name, business_id").eq("key", key)
             .is_("revoked_at", "null").limit(1).execute()).data or []
    except Exception as e:
        raise _no_table(e)
    if not s:
        raise HTTPException(status_code=401, detail="This link is not valid. Ask the shop for a new one.")
    b = (db.table("businesses").select("id, business_name").eq("id", s[0]["business_id"])
         .limit(1).execute()).data or []
    if not b:
        raise HTTPException(status_code=401, detail="This link is not valid. Ask the shop for a new one.")
    return s[0], b[0]


@router.get("/api/s/me")
def s_me(k: str = Query("")):
    s, b = _salesman(k)
    from app.services import orders
    return {"name": s["name"], "shop": b.get("business_name") or "the shop",
            "orders_on": orders.enabled(require_db(), b["id"])}


@router.get("/api/s/parties")
def s_parties(k: str = Query(""), q: str = Query("", max_length=60)):
    """Parties whose name has these letters, with what each owes, so the salesman can collect while he is there."""
    s, b = _salesman(k)
    q = q.strip()
    if len(q) < 2:
        return {"parties": []}
    db = require_db()
    rows = (db.table("clients").select("id, name").eq("business_id", b["id"]).is_("archived_at", "null")
            .ilike("name", f"%{q}%").order("name").limit(15).execute()).data or []
    owes = _owes(db, b["id"], {r["id"] for r in rows})
    out = []
    for r in rows:
        amt, late = owes.get(r["id"], (0, 0))
        out.append({"id": r["id"], "name": r["name"], "owes": _inr(amt) if amt else None,
                    "days_late": late or 0})
    return {"parties": out}


class _Order(BaseModel):
    k: str
    party: str
    text: str = Field(min_length=1, max_length=2000)


@router.post("/api/s/order")
def s_order(p: _Order):
    s, b = _salesman(p.k)
    db = require_db()
    from app.services import orders
    if not orders.enabled(db, b["id"]):
        raise HTTPException(status_code=409, detail="Orders are not switched on for this shop. Call the shop.")
    c = (db.table("clients").select("id, name, business_id").eq("id", p.party)
         .eq("business_id", b["id"]).limit(1).execute()).data or []
    if not c:
        raise HTTPException(status_code=404, detail="That party is not in this shop.")
    o = orders.capture(db, b["id"], c[0], p.text)
    if not o or not o.get("id"):
        raise HTTPException(status_code=400, detail="No items could be read. Put each item on its own line.")
    try:
        db.table("orders").update({"taken_by": s["name"]}).eq("id", o["id"]).execute()
    except Exception:                      # migration 072 not applied: the order still reaches the owner
        log.warning("orders.taken_by missing; order %s stored without the salesman's name", o["id"])
    lines = [ln for ln in (o.get("lines") or []) if ln.get("item_name")]
    return {"ok": True, "matched": len(lines), "lines": len(o.get("lines") or []),
            "total": _inr(o["total"]) if o.get("total") else None}


@router.get("/s", response_class=HTMLResponse)
def s_page():
    return HTMLResponse(SALES_HTML, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


# One screen: who is this for, what did they order. Big type, works one-handed on a cheap phone.
SALES_HTML = r"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="referrer" content="no-referrer"><title>ASVA order</title>
<style>
 :root{--bg:#f5f6f2;--card:#fff;--ink:#132019;--muted:#6d7f74;--line:#e7ebe4;--accent:#0a7d33;--crit:#c23b22;--wash:#eaf6ee}
 @media (prefers-color-scheme:dark){:root{--bg:#0e1411;--card:#18201b;--ink:#e9f1eb;--muted:#879a8f;--line:#26302a;
   --accent:#46d67e;--crit:#ff8a70;--wash:#16271c}}
 *{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
 body{margin:0;font-family:system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;background:var(--bg);color:var(--ink)}
 header{padding:calc(env(safe-area-inset-top) + 14px) 16px 12px;border-bottom:1px solid var(--line)}
 header b{display:block;font-size:1.05rem}header span{color:var(--muted);font-size:.8rem}
 .wrap{padding:16px;max-width:560px;margin:0 auto}
 label{display:block;font-weight:700;margin:4px 0 8px}
 input,textarea{width:100%;font:inherit;font-size:16px;padding:13px 14px;border-radius:12px;border:1px solid var(--line);
   background:var(--card);color:var(--ink)}
 textarea{min-height:150px;resize:vertical}
 .list{margin-top:8px;border:1px solid var(--line);border-radius:12px;overflow:hidden;background:var(--card)}
 .pr{display:flex;justify-content:space-between;gap:10px;width:100%;text-align:left;padding:13px 14px;border:0;
   border-bottom:1px solid var(--line);background:none;color:inherit;font:inherit;cursor:pointer}
 .pr:last-child{border-bottom:0}.pr small{color:var(--muted)}.owe{color:var(--crit);font-weight:700;white-space:nowrap}
 .chosen{padding:13px 14px;border-radius:12px;background:var(--wash);display:flex;justify-content:space-between;
   align-items:center;gap:10px;margin-bottom:16px}
 .btn{appearance:none;border:1px solid var(--line);background:var(--card);color:var(--ink);font:inherit;font-weight:700;
   padding:12px 16px;border-radius:12px;cursor:pointer}
 .pri{background:var(--accent);border-color:var(--accent);color:#fff;width:100%;padding:15px;font-size:1.02rem;margin-top:14px}
 .msg{margin-top:16px;padding:14px;border-radius:12px;background:var(--card);border:1px solid var(--line);line-height:1.5}
 .err{color:var(--crit)} .hint{color:var(--muted);font-size:.8rem;margin-top:8px;line-height:1.5}
</style></head><body><header><b id="shop">ASVA</b><span id="who">&nbsp;</span></header>
<div class="wrap" id="app"></div>
<script>
var K = new URLSearchParams(location.search).get('k') || '', PARTY = null, T = null;
var app = document.getElementById('app');
function esc(s){ return String(s == null ? '' : s).replace(/[&<>"']/g, function(c){
  return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]; }); }
async function call(path, body){
  var r = body ? await fetch('/m/api/s/' + path, {method:'POST', headers:{'Content-Type':'application/json'},
                                                  body: JSON.stringify(Object.assign({k: K}, body))})
               : await fetch('/m/api/s/' + path + (path.indexOf('?') < 0 ? '?' : '&') + 'k=' + encodeURIComponent(K));
  var j = {}; try { j = await r.json(); } catch (e) {}
  if (!r.ok) throw new Error(j.detail || 'Could not reach ASVA. Check the internet.');
  return j;
}
function pick(){
  PARTY = null;
  app.innerHTML = '<label for="q">Which party?</label><input id="q" placeholder="Type 2 letters of the name" autocomplete="off">'
    + '<div id="res"></div>';
  var q = document.getElementById('q'); q.focus();
  q.oninput = function(){ clearTimeout(T); T = setTimeout(find, 250); };
}
async function find(){
  var q = document.getElementById('q').value.trim(), res = document.getElementById('res');
  if (q.length < 2) { res.innerHTML = ''; return; }
  try { var r = await call('parties?q=' + encodeURIComponent(q)); }
  catch (e) { res.innerHTML = '<div class="msg err">' + esc(e.message) + '</div>'; return; }
  res.innerHTML = r.parties.length ? '<div class="list">' + r.parties.map(function(p, i){
      return '<button class="pr" data-i="' + i + '"><span>' + esc(p.name) + (p.days_late ? '<br><small>'
        + p.days_late + ' days late</small>' : '') + '</span>' + (p.owes ? '<span class="owe">owes Rs '
        + esc(p.owes) + '</span>' : '<small>nothing due</small>') + '</button>'; }).join('') + '</div>'
    : '<div class="hint">No party with that name. Check the spelling, or call the shop.</div>';
  res.querySelectorAll('.pr').forEach(function(b){ b.onclick = function(){ order(r.parties[+b.dataset.i]); }; });
}
function order(p){
  PARTY = p;
  app.innerHTML = '<div class="chosen"><span><b>' + esc(p.name) + '</b>' + (p.owes ? '<br><small>owes Rs '
    + esc(p.owes) + (p.days_late ? ', ' + p.days_late + ' days late' : '') + '</small>' : '') + '</span>'
    + '<button class="btn" onclick="pick()">Change</button></div>'
    + '<label for="t">What do they want?</label><textarea id="t" placeholder="One item a line, like&#10;20 box finolex 2.5&#10;10 havells fan"></textarea>'
    + '<button class="btn pri" id="go">Send to the shop</button>'
    + '<div class="hint">The shop checks every order before it is billed. Nothing is sent to the party.</div>';
  document.getElementById('t').focus();
  document.getElementById('go').onclick = send;
}
async function send(){
  var t = document.getElementById('t').value.trim(), b = document.getElementById('go');
  if (!t) { document.getElementById('t').focus(); return; }
  b.disabled = true; b.textContent = 'Sending...';
  try { var r = await call('order', {party: PARTY.id, text: t}); }
  catch (e) { b.disabled = false; b.textContent = 'Send to the shop';
              app.insertAdjacentHTML('beforeend', '<div class="msg err">' + esc(e.message) + '</div>'); return; }
  app.innerHTML = '<div class="msg"><b>Sent to the shop.</b><br>' + esc(PARTY.name) + ': ' + r.matched + ' of '
    + r.lines + ' item' + (r.lines === 1 ? '' : 's') + ' matched' + (r.total ? ', about Rs ' + esc(r.total) : '')
    + '. The shop will check it and bill it.</div><button class="btn pri" onclick="pick()">Next order</button>';
}
(async function(){
  try { var me = await call('me'); }
  catch (e) { app.innerHTML = '<div class="msg err">' + esc(e.message) + '</div>'; return; }
  document.getElementById('shop').textContent = me.shop;
  document.getElementById('who').textContent = 'Orders by ' + me.name;
  if (!me.orders_on) { app.innerHTML = '<div class="msg">The shop has not switched on orders yet. Call the shop.</div>'; return; }
  pick();
})();
</script></body></html>"""
