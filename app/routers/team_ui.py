"""The salesman's app (/s/<link>): one page, installable from the browser. routers/team.py serves it.

The duty switch leads: on = location shared and work allowed, off = look only. The server
enforces both; the screen only explains them. Colours are the owner app's (mobile_ui.py).
"""

SALESMAN_HTML = r"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#f5f6f2" media="(prefers-color-scheme:light)">
<meta name="theme-color" content="#0e1411" media="(prefers-color-scheme:dark)">
<meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-title" content="ASVA Sales">
<link rel="manifest" href="__BASE__/app.webmanifest"><link rel="apple-touch-icon" href="/logo.png"><link rel="icon" href="/logo.png">
<title>ASVA Sales</title>
<style>
 :root{--bg:#f5f6f2;--card:#fff;--ink:#132019;--ink2:#37473e;--muted:#63746a;--line:#e3e8e0;--fill:#eef1ea;
  --accent:#0a7d33;--wash:#eaf6ee;--crit:#b5341c;--crit-bg:#fdece8;--warn:#8a5a00;--warn-bg:#fbf3e0;
  --on:#0b5d2a;--on2:#8fe3ae;--go-ink:#fff}
 @media (prefers-color-scheme:dark){:root{--bg:#0e1411;--card:#18201b;--ink:#e9f1eb;--ink2:#b6c6bc;--muted:#8fa297;
  --line:#26302a;--fill:#212a25;--accent:#46d67e;--wash:#16271c;--crit:#ff8a70;--crit-bg:#33201c;--warn:#e7b96b;
  --warn-bg:#2e2717;--on:#0d4a25;--go-ink:#04240f}}
 *{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
 html,body{overflow-x:clip}
 body{margin:0;font:400 16px/1.45 'SF Pro Display',system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;background:var(--bg);
  color:var(--ink);-webkit-font-smoothing:antialiased;padding-bottom:calc(84px + env(safe-area-inset-bottom))}
 button,input{font:inherit;color:inherit}button{cursor:pointer;touch-action:manipulation}
 :focus-visible{outline:2px solid var(--accent);outline-offset:2px}
 main{max-width:560px;margin:0 auto;padding:calc(env(safe-area-inset-top) + 18px) 16px 24px}
 .num{font-variant-numeric:tabular-nums}
 .shop{color:var(--muted);font-size:.86rem}
 h1{margin:0 0 16px;font-size:1.6rem;letter-spacing:-.03em;line-height:1.15}
 /* duty */
 .duty{position:relative;overflow:hidden;display:block;width:100%;text-align:left;border:1px solid var(--line);background:var(--card);
  border-radius:24px;padding:20px;transition:background-color .35s,color .35s,border-color .35s}
 .duty.on{background:var(--on);border-color:var(--on);color:#fff}
 .duty .top{position:relative;display:flex;align-items:center;gap:16px}
 .duty b{display:block;font-size:1.25rem;letter-spacing:-.02em}
 .duty .sub{display:block;font-size:.88rem;color:var(--muted);margin-top:3px;transition:color .35s}.duty.on .sub{color:#cfeeda}
 .sw{flex:none;margin-left:auto;width:74px;height:42px;border-radius:99px;background:var(--fill);border:1px solid var(--line);padding:3px;transition:background-color .25s,border-color .25s}
 .sw i{display:block;width:34px;height:34px;border-radius:99px;background:#fff;box-shadow:0 2px 6px rgba(0,0,0,.22);transition:transform .28s cubic-bezier(.3,1.25,.5,1)}
 .duty.on .sw{background:var(--on2);border-color:var(--on2)}.duty.on .sw i{transform:translateX(32px)}
 .duty.busy{opacity:.75}
 .ring{position:absolute;right:37px;top:50%;width:0;height:0;opacity:0}.duty.on .ring{opacity:1}
 .ring::before,.ring::after{content:'';position:absolute;left:-90px;top:-90px;width:180px;height:180px;border-radius:50%;border:1.5px solid var(--on2);opacity:0}
 @media (prefers-reduced-motion:no-preference){.duty.on .ring::before,.duty.on .ring::after{animation:ring 3.6s ease-out infinite}.duty.on .ring::after{animation-delay:1.8s}
  @keyframes ring{0%{transform:scale(.3);opacity:.55}100%{transform:scale(1.5);opacity:0}}}
 .stats{display:grid;grid-template-columns:1.5fr 1fr 1fr;margin:14px 2px 4px}
 .stats b{display:block;font-size:1.2rem;letter-spacing:-.02em}.stats span{font-size:.78rem;color:var(--muted)}
 /* lists */
 .search{position:sticky;top:0;z-index:5;background:var(--bg);padding:10px 0;margin-top:8px}
 .in1{width:100%;min-height:50px;padding:12px 16px;border:1px solid var(--line);border-radius:14px;background:var(--card);font-size:16px}
 .rows{background:var(--card);border:1px solid var(--line);border-radius:18px;overflow:hidden}
 .row{display:flex;width:100%;align-items:center;gap:12px;min-height:66px;padding:12px 16px;border:0;border-bottom:1px solid var(--line);background:none;text-align:left}
 .row:last-child{border-bottom:0}button.row:active{background:var(--fill)}
 .row .l{flex:1;min-width:0;overflow-wrap:anywhere}.row .l b{display:block;font-weight:600}.row .l span{font-size:.84rem;color:var(--muted)}
 .row .l .late{color:var(--crit)}.row .r{font-weight:700;white-space:nowrap}
 .pill{display:inline-block;font-size:.76rem;font-weight:600;font-style:normal;padding:4px 10px;border-radius:99px;background:var(--fill);color:var(--ink2);white-space:nowrap}
 .pill.waiting{background:var(--warn-bg);color:var(--warn)}.pill.approved,.pill.typing,.pill.done{background:var(--wash);color:var(--accent)}.pill.rejected{background:var(--crit-bg);color:var(--crit)}
 .empty{padding:44px 24px;text-align:center;color:var(--muted)}
 h2{font-size:1rem;margin:24px 2px 10px}
 /* party and bill */
 .bar{display:flex;align-items:center;gap:12px;margin-bottom:18px}
 .back{flex:none;width:44px;height:44px;border-radius:99px;border:1px solid var(--line);background:var(--card);display:grid;place-items:center}
 .bar b{font-size:1.08rem;overflow-wrap:anywhere;line-height:1.25}
 .owe{font-size:2.5rem;font-weight:700;letter-spacing:-.045em;line-height:1}.owe+div{color:var(--muted);font-size:.9rem;margin-top:6px}
 .acts{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:20px}.acts+.acts{margin-top:10px}
 .btn{display:flex;align-items:center;justify-content:center;gap:8px;min-height:52px;padding:12px 16px;border:1px solid var(--line);border-radius:14px;background:var(--card);font-weight:600;text-decoration:none;color:var(--ink)}
 .btn:active{transform:scale(.985)}.btn:disabled{opacity:.55}
 .pri{background:var(--accent);border-color:var(--accent);color:var(--go-ink)}.full{width:100%;margin-top:10px}
 .lock{margin-top:20px;padding:16px;border-radius:16px;background:var(--fill);color:var(--ink2);font-size:.92rem}.lock .btn{margin-top:12px;width:100%}
 label,.lab{display:block;font-size:.84rem;color:var(--muted);margin:16px 0 6px}
 .seg{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}
 .seg button{min-height:48px;border:1px solid var(--line);border-radius:12px;background:var(--card);font-weight:600}
 .seg button.on{border-color:var(--accent);background:var(--wash);color:var(--accent)}
 .ln{padding:14px 16px;border-bottom:1px solid var(--line)}.ln:last-child{border:0}
 .ln .h{display:flex;gap:10px;align-items:flex-start}.ln .h b{flex:1;font-weight:600;overflow-wrap:anywhere}
 .ln .x{border:0;background:none;color:var(--muted);min-width:44px;min-height:44px;margin:-10px -12px -6px 0;font-size:.84rem;padding:0 12px}
 .ln .q{display:grid;grid-template-columns:1fr 1fr auto;gap:10px;align-items:end;margin-top:6px}
 .ln .q label{margin:0 0 4px}.ln .q .in1{min-height:46px;padding:8px 12px}.ln .q strong{padding-bottom:12px;min-width:74px;text-align:right}
 .foot{position:sticky;bottom:calc(env(safe-area-inset-bottom) + 10px);margin-top:18px;padding:14px 16px;background:var(--card);border:1px solid var(--line);border-radius:20px;box-shadow:0 12px 30px -14px rgba(10,30,18,.35)}
 .foot .t{display:flex;justify-content:space-between;align-items:baseline}.foot .t b{font-size:1.35rem;letter-spacing:-.02em}
 .hint{color:var(--muted);font-size:.84rem}
 nav{position:fixed;inset:auto 0 0 0;z-index:9;display:grid;grid-template-columns:repeat(5,1fr);background:var(--card);border-top:1px solid var(--line);padding-bottom:env(safe-area-inset-bottom)}
 nav[hidden]{display:none}
 .ic{position:relative;display:grid;place-items:center;height:24px}.ic i{position:absolute;top:-5px;left:calc(50% + 5px);min-width:17px;height:17px;padding:0 4px;border-radius:99px;background:var(--crit);color:var(--card);font:700 .66rem/17px system-ui}
 .plus .ic{width:46px;height:34px;margin-top:-4px;border-radius:13px;background:var(--accent);color:var(--go-ink)}
 .dot{flex:none;width:10px;height:10px;border-radius:99px;background:var(--crit)}.dot.plan{background:var(--accent)}.dot.promise{background:#d19a1e}
 nav button{border:0;background:none;min-height:62px;color:var(--muted);font-size:.76rem;font-weight:600;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:3px}
 nav button.on{color:var(--accent)}svg{width:22px;height:22px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
 .toast{position:fixed;left:16px;right:16px;bottom:calc(env(safe-area-inset-bottom) + 78px);z-index:20;margin:auto;width:fit-content;max-width:calc(100% - 32px);background:var(--ink);color:var(--bg);padding:12px 18px;border-radius:14px;font-size:.92rem;opacity:0;transform:translateY(8px);transition:.2s;pointer-events:none}
 .toast.show{opacity:1;transform:none}
</style></head><body>
<main id="app"><div class="empty">Opening…</div></main>
<nav id="nav" hidden></nav><div class="toast" id="toast" role="status"></div>
<script>
const API = __API__;
let D = null, TAB = 'home', P = null, ITEMS = null, B = null, VIEW = 'home', Q = '', LOG = null, INSTALL = null, MOVING = false;
const $ = id => document.getElementById(id), app = $('app');
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":"&#39;"}[c]));
const inr = n => '₹' + Number(n || 0).toLocaleString('en-IN', {maximumFractionDigits: 0});
const num = s => { const v = parseFloat(String(s).replace(/[^0-9.]/g, '')); return isFinite(v) ? v : null; };
const clock = t => new Date(t).toLocaleTimeString('en-IN', {hour: 'numeric', minute: '2-digit'});
const day = t => new Date(t).toLocaleDateString('en-IN', {day: 'numeric', month: 'short'});
const I = {parties: '<svg viewBox="0 0 24 24"><path d="M4 9l1.5-5h13L20 9M4 9v11h16V9M4 9h16M10 20v-6h4v6"/></svg>',
  bills: '<svg viewBox="0 0 24 24"><path d="M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6"/></svg>',
  home: '<svg viewBox="0 0 24 24"><path d="M4 11l8-7 8 7v9h-5v-6H9v6H4z"/></svg>',
  agenda: '<svg viewBox="0 0 24 24"><path d="M9 6h11M9 12h11M9 18h11M4 6l1 1 2-2M4 12l1 1 2-2M4 18l1 1 2-2"/></svg>',
  new: '<svg viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg>',
  back: '<svg viewBox="0 0 24 24"><path d="M15 5l-7 7 7 7"/></svg>'};
const WORD = {waiting: 'Waiting for the shop', approved: 'Approved', typing: 'Going into Tally', done: 'In Tally', rejected: 'Not approved'};
function toast(t) { const e = $('toast'); e.textContent = t; e.classList.add('show'); clearTimeout(toast.t); toast.t = setTimeout(() => e.classList.remove('show'), 3200); }
async function call(path, body) {
  let r;
  try { r = await fetch(API + path, body ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : {}); }
  catch (e) { throw Error(body ? 'No internet. Nothing was saved, try again.' : 'No internet.'); }
  const j = await r.json().catch(() => ({}));
  if (r.status === 404 && j.detail === 'gone' || r.status === 402) {
    D = null; VIEW = 'gone'; $('nav').hidden = true;
    app.innerHTML = '<div class="empty" style="padding-top:30vh"><h1>This app is switched off</h1>Ask the shop if you still need it.</div>';
    throw Error('');
  }
  if (r.status === 409 && D) { D.on = false; load().catch(() => {}); }          // switched off since, e.g. after midnight
  if (!r.ok) throw Error(typeof j.detail === 'string' ? j.detail : 'Could not save. Try again.');
  return j;
}
async function load() { const d = await call(''); D = d; if (VIEW === 'home') home(); }

/* ---- where am I: only ever asked while on duty ---- */
function spot() {
  return new Promise(ok => {
    if (!D || !D.location || !navigator.geolocation) return ok({});
    navigator.geolocation.getCurrentPosition(p => ok({lat: p.coords.latitude, lng: p.coords.longitude}),
      e => ok({denied: e.code === 1}), {enableHighAccuracy: true, timeout: 8000, maximumAge: 30000});
  });
}
async function flip() {
  if (MOVING) return;
  MOVING = true; const to = !D.on; if ($('duty')) $('duty').classList.add('busy');
  try {
    const at = await spot();
    if (to && at.denied) { toast('Allow location for this app in your phone settings, then turn on.'); return; }
    await call('/duty', {on: to, lat: at.lat, lng: at.lng});
    if (navigator.vibrate) navigator.vibrate(12);
    D.on = to; D.since = new Date().toISOString();
    toast(to ? (D.location ? 'On duty. The shop can see where you are.' : 'On duty. Have a good day.')
             : (D.location ? 'Off duty. Location sharing stopped.' : 'Off duty.'));
  } catch (e) { if (e.message) toast(e.message); }
  finally { MOVING = false; if (D) paint(); }
}
async function ping() {
  if (!D || !D.on || !D.location || MOVING || document.hidden) return;
  const at = await spot();
  if (at.lat && D && D.on && !MOVING) call('/duty', {lat: at.lat, lng: at.lng}).catch(() => {});
}
setInterval(ping, 60000);
document.addEventListener('visibilitychange', () => { if (!document.hidden && D) { ping(); load().catch(() => {}); } });

/* ---- screens ---- */
function paint() { if (VIEW === 'party') party(); else if (VIEW === 'home') home(); }
function goTab(k) { TAB = k; VIEW = 'home'; Q = ''; scrollTo(0, 0); home(); }
const TABS = [['home', 'Home'], ['agenda', 'Agenda'], ['new', 'New bill'], ['parties', 'Parties'], ['bills', 'Bills']];
function tabs() {
  $('nav').hidden = false; const n = D.agenda.filter(a => a.why !== 'late' && a.day <= D.day).length;
  $('nav').innerHTML = TABS.map(([k, t]) => '<button class="' + (k === 'new' ? 'plus ' : '') + (TAB === k ? 'on' : '') + '"' + (TAB === k ? ' aria-current="page"' : '') +
    ' onclick="goTab(\'' + k + '\')"><span class="ic">' + I[k] + (k === 'agenda' && n ? '<i>' + n + '</i>' : '') + '</span>' + t + '</button>').join('');
}
function duty() {
  return '<button class="duty ' + (D.on ? 'on' : '') + '" id="duty" role="switch" aria-checked="' + !!D.on + '" onclick="flip()"><span class="ring"></span><span class="top"><span><b>' +
    (D.on ? 'On duty' : 'Off duty') + '</b><span class="sub">' +
    (D.on ? 'Since ' + clock(D.since) + (D.location ? '. Sharing your location while this app is open' : '')
          : 'Turn on to start work. Until then you can only look') +
    '</span></span><span class="sw"><i></i></span></span></button>';
}
const lock = t => '<div class="lock">You are off duty. ' + t + '<button class="btn" onclick="flip()">Turn on duty</button></div>';
const when = d => d === D.day ? 'today' : d < D.day ? 'on ' + day(d) + ', not done' : new Date(d).toLocaleDateString('en-IN', {weekday: 'long'}) + ', ' + day(d);
function aRow(a) {
  const p = D.parties.find(x => x.id === a.client_id); if (!p) return '';
  const t = a.why === 'plan' ? (a.note ? esc(a.note) : 'Visit ' + when(a.day)) : a.why === 'promise' ? 'Said they will pay ' + (a.day === D.day ? 'today' : 'on ' + day(a.day)) : p.late_days + ' days late';
  return '<button class="row" data-id="' + esc(p.id) + '" onclick="openP(this.dataset.id)"><span class="dot ' + a.why + '"></span><span class="l"><b>' + esc(p.name) + '</b><span>' + t + '</span></span><span class="r num">' + (p.due > 0 ? inr(p.due) : '') + '</span></button>';
}
const rows = l => '<div class="rows">' + l + '</div>';
function home() {
  VIEW = 'home'; tabs(); const now = D.agenda.filter(a => a.day <= D.day);
  if (TAB === 'home') {
    const got = D.today.filter(a => a.kind === 'collect').reduce((s, a) => s + Number(a.amount || 0), 0);
    app.innerHTML = '<div class="shop">' + esc(D.shop) + '</div><h1>Hi ' + esc(D.name) + '</h1>' + duty() +
      '<div class="stats num"><div><b>' + inr(got) + '</b><span>collected today</span></div><div><b>' + D.today.length +
      '</b><span>visits</span></div><div><b>' + D.bills.filter(b => b.today).length + '</b><span>bills</span></div></div>' +
      '<h2>Next on your agenda</h2>' + rows(now.slice(0, 3).map(aRow).join('') || '<div class="empty">Nothing left for today.</div>') +
      (now.length > 3 ? '<button class="btn full" onclick="goTab(\'agenda\')">See all ' + now.length + '</button>' : '') +
      (D.today.length ? '<h2>Done today</h2>' + rows(D.today.map(a => '<div class="row"><div class="l"><b>' + esc(a.party) + '</b><span>' + clock(a.created_at) +
        (a.promised_on ? ', will pay ' + day(a.promised_on) : '') + (a.note ? '<br>' + esc(a.note) : '') + '</span></div><div class="r num">' +
        (a.kind === 'collect' ? inr(a.amount) : '<em class="pill">Visited</em>') + '</div></div>').join('')) : '') +
      (INSTALL ? '<button class="btn full" onclick="INSTALL.prompt()">Add this app to your home screen</button>' : '');
  } else if (TAB === 'agenda') {
    const sect = (t, l) => l.length ? '<h2>' + t + '</h2>' + rows(l.map(aRow).join('')) : '';
    app.innerHTML = '<h1>Agenda</h1>' + (D.agenda.length ?
      sect('Visits the shop planned', now.filter(a => a.why === 'plan')) + sect('Promised to pay', now.filter(a => a.why === 'promise')) +
      sect('Oldest dues', now.filter(a => a.why === 'late')) + sect('Coming up', D.agenda.filter(a => a.day > D.day))
      : rows('<div class="empty">Nothing planned, promised or late. Well done.</div>'));
  } else if (TAB === 'bills') {
    const bRow = b => '<div class="row"><div class="l"><b>' + esc(b.party) + '</b><span>' + day(b.created_at) + ', ' + b.lines.length + ' item' + (b.lines.length > 1 ? 's' : '') +
      (b.tally_number ? ', bill ' + esc(b.tally_number) : '') + (b.status === 'rejected' && b.reason ? '<br>' + esc(b.reason) : '') +
      '</span><div style="margin-top:6px"><em class="pill ' + b.status + '">' + WORD[b.status] + '</em></div></div><div class="r num">' + inr(b.total) + '</div></div>';
    app.innerHTML = '<h1>Your bills</h1>' + rows(D.bills.map(bRow).join('') || '<div class="empty">No bills yet. Tap New bill to make one. It goes to the shop to approve, then into Tally.</div>');
  } else {
    const nb = TAB === 'new';
    app.innerHTML = '<h1>' + (nb ? 'New bill' : 'Your parties') + '</h1>' + (nb && !D.on ? lock('Turn on duty to make a bill.') :
      '<div class="search"><input class="in1" type="search" id="q" aria-label="Search your parties" placeholder="' + (nb ? 'Who is it for?' : 'Search ' + D.parties.length + (D.parties.length === 1 ? ' party' : ' parties')) +
      '" autocomplete="off" oninput="Q=this.value;showParties()"></div><div class="rows" id="list"></div>');
    if ($('list')) { $('q').value = Q; showParties(); }
  }
}
function showParties() {
  const q = Q.trim().toLowerCase().split(/\s+/), seen = new Set(D.today.map(a => a.party));
  const l = D.parties.filter(p => q.every(w => p.name.toLowerCase().includes(w)));
  $('list').innerHTML = l.slice(0, 300).map(p => '<button class="row" data-id="' + esc(p.id) + '" onclick="' + (TAB === 'new' ? 'billFor' : 'openP') + '(this.dataset.id)"><span class="l"><b>' + esc(p.name) +
    '</b><span class="' + (p.late_days > 30 ? 'late' : '') + '">' + (p.due > 0 ? (p.late_days ? p.late_days + ' days late' : 'Not due yet') : 'Nothing due') +
    (seen.has(p.name) ? ', seen today' : '') + '</span></span><span class="r num">' + (p.due > 0 ? inr(p.due) : '') + '</span></button>').join('')
    || '<div class="empty">' + (D.parties.length ? 'No party by that name.' : 'The shop has not given you any parties yet.') + '</div>';
}
/* depth in the back stack, so finishing a bill always lands on a tab */
const push = v => history.pushState({v, d: ((history.state || {}).d || 0) + 1}, '');
const finish = () => history.go(-((history.state || {}).d || 1));
async function details(id) {
  const d = await call('/party?id=' + encodeURIComponent(id));
  if (P && P.id === id) Object.assign(P, {bills: d.bills, rates: d.rates, pay: d.pay_link});
}
async function billFor(id) { P = {...D.parties.find(p => p.id === id)}; details(id).catch(() => {}); newBill(); }
async function openP(id) {
  P = {...D.parties.find(p => p.id === id)}; VIEW = 'party'; push('party'); scrollTo(0, 0); party();
  try {
    await details(id); if (P && P.id === id && VIEW === 'party') party();
  } catch (e) { if (e.message) toast(e.message); }
}
const bar = t => '<div class="bar"><button class="back" aria-label="Back" onclick="history.back()">' + I.back + '</button><b>' + t + '</b></div>';
function party() {
  $('nav').hidden = true; const ph = String(P.phone || '').replace(/\D/g, '').slice(-10);
  app.innerHTML = bar(esc(P.name)) + '<div class="owe num">' + inr(P.due) + '</div><div>' +
    (P.due > 0 ? (P.late_days ? 'due, oldest ' + P.late_days + ' days late' : 'due, nothing late') : 'nothing due') + '</div>' +
    (ph.length === 10 ? '<div class="acts"><a class="btn" href="tel:+91' + ph + '">Call</a><a class="btn" target="_blank" rel="noopener" href="https://wa.me/91' + ph + '">WhatsApp</a></div>' : '') +
    (D.on ? '<div class="acts"><button class="btn pri" onclick="logV(\'collect\')">Got payment</button><button class="btn pri" onclick="newBill()">New bill</button></div><button class="btn full" onclick="logV(\'visit\')">Visited, no payment</button>'
          : lock('You can look, but not record anything.')) +
    (P.pay ? '<a class="btn full" target="_blank" rel="noopener" href="https://wa.me/' + (ph.length === 10 ? '91' + ph : '') + '?text=' +
      encodeURIComponent(inr(P.due) + ' is due to ' + D.shop + '. Pay here by UPI: ' + P.pay) + '">Send a pay link</a>' : '') +
    '<h2>Open bills</h2><div class="rows">' + (P.bills ? (P.bills.map(b => {
      const late = b.due_date ? Math.round((new Date(D.day) - new Date(b.due_date.slice(0, 10))) / 864e5) : 0;
      return '<div class="row"><div class="l"><b>' + esc(b.invoice_number || 'Bill') + '</b><span class="' + (late > 30 ? 'late' : '') + '">' + [b.invoice_date && day(b.invoice_date), late > 0 && late + ' days late'].filter(Boolean).join(', ') + '</span></div><div class="r num">' + inr(b.outstanding) + '</div></div>'; }).join('')
      || '<div class="empty">No open bills.</div>') : '<div class="empty">Loading bills…</div>') + '</div>';
}
function setMode(btn, k) { LOG.mode = k; for (const b of $('seg').children) b.classList.toggle('on', b === btn); }
function logV(kind) {
  LOG = {kind, mode: 'cash'}; VIEW = 'log'; push('log'); scrollTo(0, 0); $('nav').hidden = true;
  app.innerHTML = bar((kind === 'collect' ? 'Payment from ' : 'Visit to ') + esc(P.name)) +
    (kind === 'collect' ? '<label for="amt">Amount in rupees</label><input class="in1 num" id="amt" inputmode="decimal" style="font-size:1.8rem;font-weight:700;min-height:68px" placeholder="0"><div class="lab">How they paid</div><div class="seg" id="seg">' +
      [['cash', 'Cash'], ['upi', 'UPI'], ['cheque', 'Cheque']].map(([k, t]) => '<button class="' + (k === 'cash' ? 'on' : '') + '" onclick="setMode(this,\'' + k + '\')">' + t + '</button>').join('') + '</div>' : '') +
    '<label for="pd">' + (kind === 'collect' ? 'Will pay the rest on' : 'Will pay on') + ' (optional)</label><input class="in1" id="pd" type="date" min="' + new Date().toLocaleDateString('en-CA') + '">' +
    '<label for="nt">Note (optional)</label><input class="in1" id="nt" maxlength="300" placeholder="Owner not in, come Monday">' +
    '<button class="btn pri full" style="margin-top:22px" id="go" onclick="saveV()">Save</button>';
  if (kind === 'collect') $('amt').focus();
}
async function saveV() {
  const amt = LOG.kind === 'collect' ? num($('amt').value) : null;
  if (LOG.kind === 'collect' && !(amt > 0)) return $('amt').focus();
  const go = $('go'), b = {client_id: P.id, amount: amt, mode: LOG.mode, promised_on: $('pd').value || null, note: $('nt').value};
  go.disabled = true; go.textContent = 'Saving…';
  try {
    const at = await spot(); await call('/log', {...b, lat: at.lat, lng: at.lng});
    toast(amt ? inr(amt) + ' saved. The shop will confirm it.' : 'Visit saved'); finish(); load().catch(() => {});
  } catch (e) { if (e.message) toast(e.message); go.disabled = false; go.textContent = 'Save'; }
}
/* ---- new bill ---- */
async function newBill() {
  if (!B || B.id !== P.id) B = {id: P.id, lines: [], note: '', key: Array.from(crypto.getRandomValues(new Uint8Array(12)), x => x.toString(16).padStart(2, '0')).join('')};
  VIEW = 'bill'; push('bill'); scrollTo(0, 0); bill();
  if (!ITEMS) { try { ITEMS = (await call('/items')).items; } catch (e) { if (e.message) toast(e.message); } if (VIEW === 'bill') find(); }
}
function bill() {
  $('nav').hidden = true;
  app.innerHTML = bar('Bill for ' + esc(P.name)) +
    '<input class="in1" type="search" id="iq" aria-label="Add an item" placeholder="Add an item" autocomplete="off" oninput="find()"><div id="hits" style="margin-top:8px"></div>' +
    '<div class="rows" id="lines" style="margin-top:14px"></div><label for="bn">Note for the shop (optional)</label><input class="in1" id="bn" maxlength="300" value="' + esc(B.note) + '" oninput="B.note=this.value">' +
    '<div class="foot"><div class="t"><span class="hint">Total before GST</span><b class="num" id="tot"></b></div><button class="btn pri full" id="go" onclick="sendBill()">Send to the shop to approve</button></div>';
  lines();
}
function find() {
  const q = $('iq').value.trim(), w = q.toLowerCase().split(/\s+/);
  if (!q) { $('hits').innerHTML = ''; return; }
  const h = (ITEMS || []).filter(i => w.every(x => i.name.toLowerCase().includes(x))).slice(0, 8), rates = P.rates || {};
  $('hits').innerHTML = '<div class="rows">' + (h.map(i => '<button class="row" data-n="' + esc(i.name) + '" onclick="add(this.dataset.n)"><span class="l"><b>' + esc(i.name) +
    '</b></span><span class="r num">' + (rates[i.name] || i.rate ? inr(rates[i.name] || i.rate) : '') + '</span></button>').join('') ||
    (ITEMS ? '<button class="row" onclick="add($(\'iq\').value.trim())"><span class="l"><b>Add &quot;' + esc(q) + '&quot;</b><span>Not in the shop\'s item list. The shop will have to correct it.</span></span></button>'
           : '<div class="empty">Loading items…</div>')) + '</div>';
}
function add(n) {
  const i = (ITEMS || []).find(x => x.name === n) || {}, had = B.lines.find(l => l.item === n);
  if (had) had.qty = (had.qty || 0) + 1; else B.lines.push({item: n, qty: 1, rate: (P.rates || {})[n] || i.rate || null, unit: i.unit || ''});
  $('iq').value = ''; find(); lines();
  const f = $('q' + B.lines.findIndex(l => l.item === n)); if (f) { f.focus(); f.select(); }
}
function drop(i) { B.lines.splice(i, 1); lines(); }
function edit(i, k, v) { B.lines[i][k] = num(v); sums(); }
function lines() {
  $('lines').innerHTML = B.lines.map((l, i) => '<div class="ln"><div class="h"><b>' + esc(l.item) + '</b><button class="x" onclick="drop(' + i + ')">Remove</button></div><div class="q num"><div><label for="q' + i +
    '">Quantity' + (l.unit ? ' (' + esc(l.unit) + ')' : '') + '</label><input class="in1" id="q' + i + '" inputmode="decimal" value="' + (l.qty ?? '') + '" oninput="edit(' + i + ',\'qty\',this.value)"></div><div><label for="r' + i +
    '">Rate</label><input class="in1" id="r' + i + '" inputmode="decimal" placeholder="Shop fills" value="' + (l.rate ?? '') + '" oninput="edit(' + i + ',\'rate\',this.value)"></div><strong id="s' + i + '"></strong></div></div>').join('')
    || '<div class="empty">Search above to add the first item.</div>';
  sums();
}
function sums() {
  let t = 0;
  B.lines.forEach((l, i) => { const a = (l.qty || 0) * (l.rate || 0); t += a; $('s' + i).textContent = a ? inr(a) : ''; });
  $('tot').textContent = inr(t); $('go').disabled = !B.lines.length;
}
async function sendBill() {
  const bad = B.lines.findIndex(l => !(l.qty > 0)); if (bad >= 0) { $('q' + bad).focus(); return toast('Type the quantity.'); }
  const go = $('go'); go.disabled = true; go.textContent = 'Sending…';
  try {
    await call('/bill', {client_id: P.id, lines: B.lines, note: B.note, key: B.key});
    B = null; toast('Sent. You will see here when the shop approves it.'); TAB = 'bills'; finish(); load().catch(() => {});
  } catch (e) { if (e.message) toast(e.message); go.disabled = false; go.textContent = 'Send to the shop to approve'; }
}
addEventListener('popstate', e => {
  if (!D) return;
  scrollTo(0, 0);
  if (e.state && e.state.v === 'party' && P) { VIEW = 'party'; party(); } else { VIEW = 'home'; home(); }
});
addEventListener('beforeinstallprompt', e => { e.preventDefault(); INSTALL = e; });
history.replaceState(null, '');
load().then(ping).catch(e => { if (e.message) app.innerHTML = '<div class="empty" style="padding-top:30vh">' + esc(e.message) + '<button class="btn full" onclick="location.reload()">Try again</button></div>'; });
</script></body></html>"""
