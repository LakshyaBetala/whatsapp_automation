"""The salesman's app (/s/<link>): installable from the browser. routers/team.py serves it.

Looks like the ASVA desktop app on purpose: its dark shell, gold tick, Anek type and the same
four themes (desktop/renderer/index.html). The duty switch leads: on = location shared and
work allowed, off = look only. The server enforces both; the screen only explains them.
"""

from app.routers.skin import FONT, THEMES

TICK = '<svg class="tick" viewBox="0 0 100 100" aria-hidden="true"><path d="M27 42l19 30 27-44"/></svg>'

SALESMAN_HTML = r"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" id="tc" content="#17211b">
<meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-title" content="ASVA Sales">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<link rel="manifest" href="__BASE__/app.webmanifest"><link rel="apple-touch-icon" href="/logo.png"><link rel="icon" href="/logo.png">
__FONT__
<title>ASVA Sales</title>
<style>
__THEMES__
 :root{--ease:cubic-bezier(.22,1,.36,1)}
 *{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
 html,body{overflow-x:clip}
 html{background:var(--head)}
 body{margin:0;min-height:100vh;min-height:100dvh;font:420 1rem/1.45 'Anek Latin','Anek Devanagari',system-ui,'Segoe UI',sans-serif;background:var(--page);color:var(--ink);
  -webkit-font-smoothing:antialiased;padding-bottom:calc(104px + env(safe-area-inset-bottom))}
 body.form{padding-bottom:calc(24px + env(safe-area-inset-bottom))}
 button,input{font:inherit;color:inherit}button{cursor:pointer;touch-action:manipulation;border:0;background:none;padding:0}
 :focus-visible{outline:2px solid var(--gold);outline-offset:2px}
 svg{width:24px;height:24px;fill:none;stroke:currentColor;stroke-width:1.75;stroke-linecap:round;stroke-linejoin:round;flex:none}
 .tick{stroke:var(--gold-ink);stroke-width:13;width:30px;height:30px}
 .num{font-variant-numeric:tabular-nums}
 .w{max-width:560px;margin:0 auto;padding-left:18px;padding-right:18px}
 h1,h2{font-weight:680;letter-spacing:-.02em;margin:0}

 /* ── the shell: ASVA's dark bar on top, its menu as a dock below ── */
 #top{background:var(--head);color:var(--hink);padding-top:calc(env(safe-area-inset-top) + 14px);padding-bottom:42px}
 .brand{display:flex;align-items:center;gap:10px;min-height:44px}
 .brand img{width:36px;height:36px;border-radius:10px;box-shadow:0 0 0 1px var(--hline)}
 .brand .wm{font-weight:800;font-size:1.36rem;letter-spacing:.035em;line-height:1}
 .brand .wm small{display:block;font-weight:450;font-size:.8rem;letter-spacing:0;color:var(--hdim);margin-top:4px;max-width:210px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
 .me{margin-left:auto;width:44px;height:44px;border-radius:14px;background:var(--head2);border:1px solid var(--hline);font-weight:700;font-size:1.06rem;display:grid;place-items:center}
 .titles{display:flex;align-items:center;gap:12px;min-height:44px}.titles h1{font-size:1.44rem;line-height:1.15;overflow-wrap:anywhere}
 .ib{flex:none;width:44px;height:44px;border-radius:14px;background:var(--head2);border:1px solid var(--hline);display:grid;place-items:center}
 .sheet{position:relative;margin-top:-24px;background:var(--page);border-radius:26px 26px 0 0;padding-top:22px;min-height:40vh}
 #dock{position:fixed;inset:auto 0 0 0;z-index:9;background:var(--head);border-top:1px solid var(--hline);padding:8px 10px calc(8px + env(safe-area-inset-bottom));box-shadow:0 -14px 34px -18px rgba(8,16,12,.5)}
 #dock[hidden]{display:none}
 #dock>div{max-width:540px;margin:0 auto;display:grid;grid-template-columns:repeat(5,1fr);gap:4px}
 #dock button{position:relative;min-height:58px;border-radius:16px;color:var(--hdim);font-size:.76rem;font-weight:560;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:3px;transition:background-color .2s,color .2s}
 #dock button.on{background:var(--on);color:#fff}
 #dock .plus{color:var(--hink)}#dock .plus span{display:grid;place-items:center;width:54px;height:54px;margin-top:-32px;border-radius:19px;background:var(--gold);color:var(--gold-ink);box-shadow:0 0 0 5px var(--head),0 10px 20px -6px rgba(242,183,5,.5);transition:transform .16s var(--ease)}
 #dock .plus svg{width:28px;height:28px;stroke-width:2.4}#dock .plus.on{background:none;color:var(--gold)}#dock .plus:active span{transform:scale(.93)}
 #dock i{position:absolute;top:5px;left:calc(50% + 6px);min-width:18px;height:18px;padding:0 5px;border-radius:9px;background:var(--gold);color:var(--gold-ink);font:700 .7rem/18px 'Anek Latin',sans-serif}

 /* ── the duty switch: the knob is the ASVA tick ── */
 .day{display:flex;align-items:flex-end;gap:18px;margin:20px 0 18px}
 .day .big{flex:1}.day .big b{display:block;font-size:2.9rem;font-weight:700;letter-spacing:-.045em;line-height:1}
 .day span{font-size:.88rem;color:var(--hdim)}.day .sm b{display:block;font-size:1.44rem;font-weight:660;line-height:1.1;letter-spacing:-.02em}
 .duty{position:relative;display:block;width:100%;height:76px;border-radius:25px;background:var(--head2);border:1px solid var(--hline);text-align:left;overflow:hidden;transition:background-color .35s,border-color .35s}
 .duty .knob{position:absolute;left:5px;top:5px;width:64px;height:64px;border-radius:20px;background:#46544c;display:grid;place-items:center;transition:left .46s var(--ease),background-color .3s,box-shadow .3s;z-index:1}
 .duty .knob .tick{stroke:#1a2620}
 .duty .tx{position:absolute;inset:0 18px 0 86px;display:flex;flex-direction:column;justify-content:center;transition:inset .46s var(--ease)}
 .duty b{font-size:1.16rem;font-weight:660;line-height:1.2}.duty small{font-size:.86rem;color:var(--hdim);line-height:1.3;margin-top:2px}
 .duty.on{background:var(--on);border-color:transparent}.duty.on .knob{left:calc(100% - 69px);background:var(--gold);box-shadow:0 6px 18px -4px rgba(0,0,0,.45)}.duty.on .knob .tick{stroke:var(--gold-ink)}
 .duty.on .tx{inset:0 86px 0 20px}.duty.on small{color:#d4e6da}
 .duty.busy .knob{opacity:.7}.duty:active .knob{width:70px}.duty.on:active .knob{left:calc(100% - 75px)}

 /* ── blocks ── */
 .hd{display:flex;align-items:baseline;justify-content:space-between;gap:12px;margin:26px 0 12px}.hd h2{font-size:1.16rem}.hd button{color:var(--accent);font-weight:620;min-height:44px;margin:-12px 0;padding:0 2px}
 .hd:first-child{margin-top:2px}
 .quick{display:grid;grid-template-columns:repeat(4,1fr);gap:8px}
 .quick button{display:flex;flex-direction:column;align-items:center;gap:8px;font-size:.86rem;font-weight:560;line-height:1.15;padding:2px 0}
 .quick span{width:100%;max-width:78px;height:62px;border-radius:20px;background:var(--card);border:1px solid var(--line);display:grid;place-items:center;color:var(--accent);transition:transform .14s var(--ease),background-color .14s}
 .quick svg{width:27px;height:27px}.quick button:active span{transform:scale(.94);background:var(--wash)}.quick.off button:not(:last-child){opacity:.45}
 .panel{background:var(--card);border:1px solid var(--line);border-radius:22px;overflow:hidden}
 .row{display:flex;width:100%;align-items:center;gap:13px;min-height:72px;padding:12px 16px;text-align:left;border-bottom:1px solid var(--line);transition:background-color .12s}
 .row:last-child{border-bottom:0}button.row:active{background:var(--fill)}
 .row .l{flex:1;min-width:0;overflow-wrap:anywhere}.row .l b{display:block;font-weight:620;font-size:1.03rem;line-height:1.25}.row .l small{display:block;font-size:.88rem;color:var(--dim);margin-top:3px;line-height:1.3}
 .row .r{font-weight:680;font-size:1.06rem;white-space:nowrap;text-align:right;letter-spacing:-.01em}
 .av{flex:none;width:46px;height:46px;border-radius:15px;display:grid;place-items:center;font-weight:700;font-size:.98rem;background:var(--fill);color:var(--ink)}
 .av.late{background:var(--late-bg);color:var(--late)}.av.due{background:var(--due-bg);color:var(--due)}.av.paid{background:var(--paid-bg);color:var(--paid)}
 .tag{display:inline-block;font-size:.8rem;font-weight:620;line-height:1.2;padding:4px 9px;border-radius:9px;white-space:nowrap}
 .tag.late{background:var(--late-bg);color:var(--late)}.tag.due{background:var(--due-bg);color:var(--due)}.tag.paid{background:var(--paid-bg);color:var(--paid)}.tag.n{background:var(--fill);color:var(--dim)}
 .none{padding:34px 26px;text-align:center;color:var(--dim)}.none b{display:block;color:var(--ink);font-size:1.08rem;font-weight:640;margin-bottom:4px}.none svg{width:34px;height:34px;color:var(--accent);margin-bottom:10px}

 /* the route: today's stops on one line, ticked off in gold */
 .route{position:relative}
 .stop{position:relative;display:flex;gap:14px;width:100%;text-align:left;padding:0 0 12px}
 .stop .pin{position:relative;flex:none;width:34px;display:flex;justify-content:center;padding-top:18px}
 .stop .pin::after{content:'';position:absolute;top:0;bottom:-12px;left:16px;width:2px;background:var(--line)}
 .stop:first-child .pin::after{top:30px}.stop:last-child .pin::after{bottom:auto;height:30px}.stop:only-child .pin::after{display:none}
 .stop .pin em{position:relative;z-index:1;width:26px;height:26px;border-radius:9px;background:var(--page);border:2px solid var(--dim);display:grid;place-items:center;font:700 .82rem/1 'Anek Latin',sans-serif;color:var(--dim)}
 .stop.plan .pin em{border-color:var(--accent);color:var(--accent)}.stop.promise .pin em{border-color:var(--due);color:var(--due)}.stop.late .pin em{border-color:var(--late);color:var(--late)}
 .stop.done .pin em{background:var(--gold);border-color:var(--gold)}.stop .pin .tick{width:19px;height:19px;stroke-width:15}
 .stop .box{flex:1;min-width:0;display:flex;align-items:center;gap:12px;background:var(--card);border:1px solid var(--line);border-radius:18px;padding:13px 15px;min-height:68px}
 button.stop:active .box{background:var(--fill)}.stop .l{flex:1;min-width:0;overflow-wrap:anywhere}.stop .l b{display:block;font-weight:620;line-height:1.25}.stop .l small{display:block;font-size:.88rem;color:var(--dim);margin-top:3px}
 .stop .r{font-weight:680;white-space:nowrap}.stop.done .box{background:none;border-color:transparent;padding-left:4px}
 .prog{height:8px;border-radius:4px;background:var(--fill);overflow:hidden;margin:0 0 18px}.prog i{display:block;height:100%;border-radius:4px;background:var(--gold);transition:width .5s var(--ease)}

 /* header tools */
 .find{display:flex;align-items:center;gap:10px;height:52px;margin-top:16px;padding:0 16px;border-radius:17px;background:var(--head2);border:1px solid var(--hline);color:var(--hdim)}
 .find input{flex:1;min-width:0;height:100%;border:0;background:none;outline:0;color:var(--hink);font-size:1.06rem}.find input::placeholder{color:var(--hdim);opacity:1}
 .find:focus-within{border-color:var(--gold)}.find input::-webkit-search-cancel-button{filter:invert(1) grayscale(1)}
 .chips{display:flex;gap:8px;overflow-x:auto;margin:0 -18px 16px;padding:0 18px;scrollbar-width:none}.chips::-webkit-scrollbar{display:none}
 .chips button{flex:none;min-height:42px;padding:0 15px;border-radius:14px;background:var(--card);border:1px solid var(--line);font-weight:580;color:var(--dim);white-space:nowrap}
 .chips button.on{background:var(--on);border-color:var(--on);color:#fff}
 .strip{display:grid;grid-template-columns:repeat(7,1fr);gap:6px;margin-top:16px}
 .strip button{position:relative;height:66px;border-radius:17px;color:var(--hdim);font-size:.8rem;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:1px;padding-bottom:7px}
 .strip b{font-size:1.2rem;font-weight:660;color:var(--hink)}.strip button.on{background:var(--gold);color:var(--gold-ink)}.strip button.on b{color:inherit}
 .strip i{position:absolute;bottom:8px;width:5px;height:5px;border-radius:3px;background:var(--gold)}.strip .on i{background:var(--gold-ink)}

 /* party */
 .owe{margin-top:18px;font-size:2.9rem;font-weight:700;letter-spacing:-.045em;line-height:1}
 .age{display:flex;gap:3px;height:10px;margin:16px 0 10px;border-radius:5px;overflow:hidden;background:var(--head2)}.age i{min-width:5px}
 .key{display:flex;flex-wrap:wrap;gap:5px 16px;font-size:.86rem;color:var(--hdim);min-height:20px}.key span::before{content:'';display:inline-block;width:9px;height:9px;border-radius:3px;margin-right:6px;background:var(--c)}
 .reach{display:grid;grid-auto-flow:column;grid-auto-columns:1fr;gap:8px;margin-top:18px}
 .reach a{display:flex;align-items:center;justify-content:center;gap:8px;min-height:48px;border-radius:15px;background:var(--head2);border:1px solid var(--hline);color:var(--hink);text-decoration:none;font-weight:580;font-size:.95rem}.reach svg{width:20px;height:20px}
 .two{display:grid;grid-template-columns:1fr 1fr;gap:10px}
 .btn{display:flex;align-items:center;justify-content:center;gap:9px;width:100%;min-height:56px;padding:10px 16px;border-radius:18px;font-weight:640;font-size:1.04rem;background:var(--card);border:1px solid var(--line);text-decoration:none;color:var(--ink);transition:transform .12s var(--ease),filter .12s}
 .btn:active{transform:scale(.98)}.btn:disabled{opacity:.5}.btn.go{background:var(--accent);border-color:var(--accent);color:var(--accent-ink)}.btn.gold{background:var(--gold);border-color:var(--gold);color:var(--gold-ink)}
 .btn+.btn{margin-top:10px}.two .btn+.btn{margin-top:0}
 .lock{display:flex;align-items:center;gap:14px;padding:16px;border-radius:22px;background:var(--due-bg);color:var(--due);line-height:1.35}.lock div{flex:1;font-weight:560}.lock .btn{width:auto;min-height:46px;border-radius:14px;font-size:.96rem}

 /* forms */
 label,.lab{display:block;font-size:.94rem;font-weight:560;color:var(--dim);margin:22px 0 8px}
 .in1{width:100%;min-height:54px;padding:12px 16px;border:1px solid var(--line);border-radius:17px;background:var(--card);font-size:1.04rem}.in1:focus{outline:2px solid var(--accent);outline-offset:-1px}
 .amt{display:flex;align-items:baseline;gap:6px;margin-top:14px;font-size:3.1rem;font-weight:700;letter-spacing:-.04em;line-height:1.1}.amt input{width:100%;min-width:0;border:0;background:none;outline:0;color:var(--hink);font-weight:700;letter-spacing:-.04em;padding:0;caret-color:var(--gold)}.amt input::placeholder{color:var(--hdim);opacity:.55}.amt span{color:var(--hdim)}
 .fill{display:flex;gap:8px;margin-top:16px;flex-wrap:wrap}.fill button{min-height:42px;padding:0 14px;border-radius:14px;background:var(--head2);border:1px solid var(--hline);font-weight:560}
 .seg{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}.seg button{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:6px;min-height:80px;border-radius:19px;background:var(--card);border:1px solid var(--line);font-weight:600;color:var(--dim)}
 .seg button.on{border-color:var(--accent);background:var(--wash);color:var(--accent);box-shadow:inset 0 0 0 1px var(--accent)}
 .ln{padding:16px;border-bottom:1px solid var(--line)}.ln:last-child{border:0}.ln .h{display:flex;gap:10px;align-items:flex-start}.ln .h b{flex:1;font-weight:620;line-height:1.3;overflow-wrap:anywhere}
 .ln .x{min-width:44px;min-height:44px;margin:-11px -12px 0 0;color:var(--dim);display:grid;place-items:center}.ln .x svg{width:19px;height:19px}
 .ln .q{display:flex;gap:10px;align-items:flex-end;margin-top:10px}.ln label{margin:0 0 5px;font-size:.84rem}.ln strong{margin-left:auto;padding-bottom:13px;font-weight:680;white-space:nowrap}
 .step{display:flex;align-items:center;border:1px solid var(--line);border-radius:15px;background:var(--fill);overflow:hidden}.step button{width:44px;height:48px;font-size:1.3rem;font-weight:500}.step input{width:56px;height:48px;border:0;background:var(--card);text-align:center;font-weight:640;outline-offset:-2px}
 .rate{width:86px;height:50px;border:1px solid var(--line);border-radius:15px;background:var(--card);padding:0 12px;font-weight:600}
 .pay{position:sticky;bottom:calc(env(safe-area-inset-bottom) + 12px);z-index:3;margin-top:20px;padding:14px 14px 14px 20px;border-radius:24px;background:var(--head);color:var(--hink);display:flex;align-items:center;gap:14px;box-shadow:0 18px 34px -16px rgba(8,16,12,.6)}
 .pay div{flex:1}.pay small{display:block;font-size:.84rem;color:var(--hdim)}.pay b{font-size:1.5rem;font-weight:700;letter-spacing:-.03em;line-height:1.15}.pay .btn{width:auto;min-height:52px;padding:0 20px}
 .track{display:grid;grid-template-columns:repeat(3,1fr);gap:4px;margin-top:12px;font-size:.8rem;font-weight:560;color:var(--dim)}.track span{padding-top:9px;position:relative}.track span::before{content:'';position:absolute;top:0;left:0;right:0;height:4px;border-radius:2px;background:var(--fill)}
 .track .y{color:var(--ink)}.track .y::before{background:var(--gold)}
 .bill{padding:16px;border-bottom:1px solid var(--line)}.bill:last-child{border:0}.bill .t{display:flex;gap:12px;align-items:flex-start}.bill .l{flex:1;min-width:0}.bill .l b{display:block;font-weight:620;font-size:1.03rem;line-height:1.25;overflow-wrap:anywhere}.bill .l small{color:var(--dim);font-size:.88rem}.bill .r{font-weight:680;font-size:1.06rem}
 .why{margin-top:12px;padding:10px 13px;border-radius:13px;background:var(--late-bg);color:var(--late);font-size:.93rem;font-weight:560}
 /* you */
 .pick{display:grid;grid-template-columns:1fr 1fr;gap:10px}.pick button{display:flex;align-items:center;gap:12px;min-height:64px;padding:10px 12px;border-radius:19px;background:var(--card);border:1px solid var(--line);font-weight:600;text-align:left}
 .pick button.on{border-color:var(--accent);box-shadow:inset 0 0 0 1px var(--accent)}.pick i{flex:none;width:42px;height:42px;border-radius:13px;background:linear-gradient(135deg,var(--head) 50%,var(--page) 50%);border:1px solid var(--line);display:grid;place-items:center}.pick i::after{content:'';width:12px;height:12px;border-radius:5px;background:var(--on)}
 #toast{position:fixed;left:18px;right:18px;bottom:calc(env(safe-area-inset-bottom) + 100px);z-index:20;margin:auto;width:fit-content;max-width:calc(100% - 36px);display:flex;gap:10px;align-items:center;background:var(--ink);color:var(--page);padding:13px 18px;border-radius:17px;font-weight:560;opacity:0;transform:translateY(10px);transition:opacity .2s,transform .3s var(--ease);pointer-events:none;box-shadow:0 14px 30px -12px rgba(0,0,0,.5)}
 #toast.show{opacity:1;transform:none}
 .splash{position:fixed;inset:0;z-index:30;background:#14201B;display:grid;place-items:center;align-content:center;gap:16px;color:#f2f6f3;text-align:center;padding:30px}.splash img{width:92px;height:92px}.splash h1{font-size:1.5rem}.splash p{margin:0;color:#a3bcab;max-width:30ch}.splash .btn{margin-top:8px}
 @media (prefers-reduced-motion:no-preference){.sheet>.w{animation:rise .32s var(--ease)}@keyframes rise{from{opacity:.0;transform:translateY(10px)}}
  .duty.on .knob::after{content:'';position:absolute;inset:0;border-radius:20px;border:2px solid var(--gold);animation:ring 2.6s ease-out infinite}@keyframes ring{to{transform:scale(1.5);opacity:0}}}
 @media (prefers-reduced-motion:reduce){*{transition:none!important}}
</style></head><body>
<div id="top"></div><div class="sheet"><div class="w" id="app"></div></div>
<nav id="dock" aria-label="Screens" hidden></nav><div id="toast" role="status"></div>
<div class="splash" id="splash"><img src="/logo.png" alt="ASVA"></div>
<script>
__ALERTS__
const API = __API__, TICK = __TICK__;
let D = null, TAB = 'home', P = null, ITEMS = null, B = null, VIEW = 'home', Q = '', LOG = null, INSTALL = null, MOVING = false, DAY = null, FILT = 'all', BF = 'all', PICK = 'bill';
const $ = id => document.getElementById(id), app = $('app'), topEl = $('top');
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":"&#39;"}[c]));
const inr = n => '₹' + Number(n || 0).toLocaleString('en-IN', {maximumFractionDigits: 0});
const num = s => { const v = parseFloat(String(s).replace(/[^0-9.]/g, '')); return isFinite(v) ? v : null; };
const clock = t => new Date(t).toLocaleTimeString('en-IN', {hour: 'numeric', minute: '2-digit'});
const day = t => new Date(t).toLocaleDateString('en-IN', {day: 'numeric', month: 'short'});
const s1 = p => '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="' + p + '"/></svg>';
const I = {home: s1('M4 11l8-7 8 7v9h-5v-6H9v6H4z'), agenda: s1('M6 4v3M18 4v3M4 9h16M5 6h14a1 1 0 011 1v12a1 1 0 01-1 1H5a1 1 0 01-1-1V7a1 1 0 011-1zM9 14.500l2 2 4-4'),
  plus: s1('M12 5v14M5 12h14'), parties: s1('M4 9l1.500-5h13L20 9M4 9v11h16V9M4 9h16M10 20v-6h4v6'), bills: s1('M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6'),
  cash: s1('M3 7h18v11H3zM12 15a2.500 2.500 0 100-5 2.500 2.500 0 000 5M6 10v5M18 10v5'), upi: s1('M7 2h10v20H7zM11 18.500h2M10 9l2-2 2 2M12 7v6'), cheque: s1('M3 6h18v12H3zM6 10h7M6 14h4M14 15l1.500-2 1 1.500 1.500-2'),
  visit: s1('M12 21s7-6.200 7-11a7 7 0 10-14 0c0 4.800 7 11 7 11zM12 12.500a2.500 2.500 0 100-5 2.500 2.500 0 000 5'), back: s1('M15 5l-7 7 7 7'), find: s1('M11 18a7 7 0 100-14 7 7 0 000 14M16 16l4 4'),
  call: s1('M6 3h3l2 5-2.500 1.500a11 11 0 006 6L16 13l5 2v3a2 2 0 01-2 2A16 16 0 014 5a2 2 0 012-2z'), wa: s1('M4 20l1.200-4A8 8 0 1112 20a8 8 0 01-4-1zM9 9.500c.5 2.500 2.500 4.500 5 5'), link: s1('M10 14a4 4 0 005.700 0l3-3a4 4 0 00-5.700-5.700l-1 1M14 10a4 4 0 00-5.700 0l-3 3A4 4 0 0011 18.700l1-1'), x: s1('M6 6l12 12M18 6L6 18')};
function toast(t) { const e = $('toast'); e.textContent = t; e.classList.add('show'); clearTimeout(toast.t); toast.t = setTimeout(() => e.classList.remove('show'), 2800); }
function splash(h, p, btn) { $('splash').hidden = false; $('splash').style.display = ''; $('splash').innerHTML = '<img src="/logo.png" alt="ASVA"><h1>' + h + '</h1><p>' + p + '</p>' + (btn || ''); }
async function call(path, body) {
  let r;
  try { r = await fetch(API + path, body ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : {}); }
  catch (e) { throw Error(body ? 'No internet. Nothing was saved, try again.' : 'No internet.'); }
  const j = await r.json().catch(() => ({}));
  if (r.status === 404 && j.detail === 'gone' || r.status === 402) { D = null; VIEW = 'gone'; splash('This app is switched off', 'Ask the shop if you still need it.'); throw Error(''); }
  if (r.status === 409 && D) { D.on = false; load().catch(() => {}); }          // switched off since, e.g. after midnight
  if (!r.ok) throw Error(typeof j.detail === 'string' ? j.detail : 'Could not save. Try again.');
  return j;
}
async function load() { const d = await call(''); D = d; if (VIEW === 'home') home(); }

/* ---- themes: the same four as ASVA on the computer ---- */
const THEMES = {green: 'Green', blue: 'Blue', midnight: 'Midnight', slate: 'Slate'};
function theme(k) {
  const t = THEMES[k] ? k : matchMedia('(prefers-color-scheme:dark)').matches ? 'midnight' : 'green';
  document.documentElement.dataset.theme = t; $('tc').content = getComputedStyle(document.documentElement).getPropertyValue('--head').trim(); return t;
}
const saved = () => { try { return localStorage.getItem('asva_theme'); } catch (e) { return null; } };
function setTheme(k) { try { localStorage.setItem('asva_theme', k); } catch (e) {} theme(k); you(); }
theme(saved());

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
  MOVING = true; const to = !D.on; let ok = false; if ($('duty')) $('duty').classList.add('busy');
  try {
    const at = await spot();
    if (to && at.denied) { toast('Allow location for this app in your phone settings, then turn on.'); return; }
    await call('/duty', {on: to, lat: at.lat, lng: at.lng}); ok = true;
    if (navigator.vibrate) navigator.vibrate(14);
    D.on = to; D.since = new Date().toISOString();
  } catch (e) { if (e.message) toast(e.message); }
  finally {
    MOVING = false;
    if (D && $('duty')) {                                                      // let the knob travel, then repaint
      $('duty').classList.remove('busy');
      if (ok) { $('duty').classList.toggle('on', to); $('duty').querySelector('.tx').innerHTML = dutyText(); $('duty').setAttribute('aria-checked', to); setTimeout(() => VIEW === 'home' && TAB === 'home' && home(), 480); }
    } else if (D) VIEW === 'party' ? party() : VIEW === 'home' ? home() : 0;
  }
}
async function ping() {
  if (!D || !D.on || !D.location || MOVING || document.hidden) return;
  const at = await spot();
  if (at.lat && D && D.on && !MOVING) call('/duty', {lat: at.lat, lng: at.lng}).catch(() => {});
}
setInterval(ping, 60000);
document.addEventListener('visibilitychange', () => { if (!document.hidden && D) { ping(); load().catch(() => {}); } });
const dutyText = () => D.on ? '<b>On duty</b><small>Since ' + clock(D.since) + (D.location ? ', location shared' : '') + '</small>'
  : '<b>Off duty</b><small>Tap to start your day</small>';

/* ---- pieces ---- */
const put = (t, b, form) => { topEl.innerHTML = '<div class="w">' + t + '</div>'; app.innerHTML = b; app.style.animation = 'none'; void app.offsetWidth; app.style.animation = ''; document.body.classList.toggle('form', !!form); $('dock').hidden = !!form; };
const title = (t, back) => '<div class="titles">' + (back ? '<button class="ib" aria-label="Back" onclick="history.back()">' + I.back + '</button>' : '') + '<h1>' + t + '</h1></div>';
const hd = (t, b) => '<div class="hd"><h2>' + t + '</h2>' + (b || '') + '</div>';
const none = (icon, b, t) => '<div class="panel"><div class="none">' + I[icon] + '<b>' + b + '</b>' + (t || '') + '</div></div>';
const searchBar = (id, ph, fn) => '<label class="find" style="margin-bottom:0">' + I.find + '<input type="search" id="' + id + '" aria-label="' + ph + '" placeholder="' + ph + '" autocomplete="off" oninput="' + fn + '"></label>';
const chips = (list, cur, fn) => '<div class="chips">' + list.map(([k, t]) => '<button class="' + (k === cur ? 'on' : '') + '" aria-pressed="' + (k === cur) + '" onclick="' + fn + '(\'' + k + '\')">' + t + '</button>').join('') + '</div>';
const can = k => !D.can || D.can[k] !== false;
const state = p => !can('dues') ? 'n' : p.due <= 0 ? 'paid' : p.late_days > 30 ? 'late' : p.late_days ? 'due' : 'n';
const initials = n => esc(n.split(/[^A-Za-z0-9\u0900-\u097F]+/).filter(Boolean).slice(0, 2).map(w => w[0].toUpperCase()).join(''));
const party1 = id => D.parties.find(x => x.id === id);
function dock() {
  const n = D.agenda.filter(a => a.why !== 'late' && a.day <= D.day).length;
  $('dock').innerHTML = '<div>' + [['home', 'Home'], ['agenda', 'Agenda'], ['new', 'New bill'], ['parties', 'Parties'], ['bills', 'Bills']].filter(([k]) => can('bills') || !['new', 'bills'].includes(k)).map(([k, t]) =>
    '<button class="' + (k === 'new' ? 'plus ' : '') + (TAB === k ? 'on' : '') + '"' + (TAB === k ? ' aria-current="page"' : '') + ' onclick="goTab(\'' + k + '\')">' +
    (k === 'new' ? '<span>' + I.plus + '</span>' : I[k]) + t + (k === 'agenda' && n ? '<i>' + n + '</i>' : '') + '</button>').join('') + '</div>';
}
function goTab(k) { TAB = k; VIEW = 'home'; Q = ''; DAY = null; if (k === 'new') PICK = 'bill'; scrollTo(0, 0); home(); }
function quick(what) { if (!D.on) return toast('Turn on duty first.'); TAB = 'new'; PICK = what; Q = ''; VIEW = 'home'; scrollTo(0, 0); home(); }
const needDuty = t => '<div class="lock"><div>' + t + '</div><button class="btn gold" onclick="flip()">Turn on</button></div>';

/* a stop on the route: to do (numbered) or done (ticked) */
function stop(a, i) {
  const p = party1(a.client_id); if (!p) return '';
  const t = a.why === 'plan' ? esc(a.note || 'Planned by the shop') + (a.day < D.day ? ', from ' + day(a.day) : '') : a.why === 'promise' ? 'Said they will pay ' + (a.day === D.day ? 'today' : 'on ' + day(a.day)) : a.why === 'silent' ? 'Not answering reminders, please meet them' : p.late_days + ' days late';
  return '<button class="stop ' + a.why + '" data-id="' + esc(p.id) + '" onclick="openP(this.dataset.id)"><span class="pin"><em>' + (i + 1) + '</em></span><span class="box"><span class="l"><b>' + esc(p.name) + '</b><small>' + t + '</small></span><span class="r num">' + (p.due > 0 ? inr(p.due) : '') + '</span></span></button>';
}
const doneStop = a => '<div class="stop done"><span class="pin"><em>' + TICK + '</em></span><div class="box"><span class="l"><b>' + esc(a.party) + '</b><small>' + clock(a.created_at) + (a.promised_on ? ', will pay ' + day(a.promised_on) : '') + (a.note ? ', ' + esc(a.note) : '') + '</small></span>' +
  (a.kind === 'collect' ? '<span class="tag paid num">+' + inr(a.amount) + '</span>' : '<span class="tag n">Visited</span>') + '</div></div>';

/* ---- the five screens ---- */
function home() {
  VIEW = 'home'; ({home: hHome, agenda: hAgenda, new: hPick, parties: hParties, bills: hBills})[TAB](); dock(); $('splash').style.display = 'none';
}
function hHome() {
  const now = D.agenda.filter(a => a.day <= D.day), got = D.today.filter(a => a.kind === 'collect').reduce((s, a) => s + Number(a.amount || 0), 0);
  const done = new Set(D.today.map(a => a.party)).size, all = done + now.length;
  put('<div class="brand"><img src="/logo.png" alt=""><div class="wm">ASVA<small>' + esc(D.shop) + '</small></div><button class="me" aria-label="You and themes" onclick="openYou()">' + initials(D.name) + '</button></div>' +
    '<div class="day num"><div class="big"><b>' + inr(got) + '</b><span>collected today</span></div><div class="sm"><b>' + D.today.length + '</b><span>visits</span></div><div class="sm"><b>' + D.bills.filter(b => b.today).length + '</b><span>bills</span></div></div>' +
    '<button class="duty ' + (D.on ? 'on' : '') + '" id="duty" role="switch" aria-label="Duty" aria-checked="' + !!D.on + '" onclick="flip()"><span class="knob">' + TICK + '</span><span class="tx">' + dutyText() + '</span></button>',
    '<div class="quick ' + (D.on ? '' : 'off') + '">' + [['collect', 'cash', 'Got payment'], ['bill', 'bills', 'New bill'], ['visit', 'visit', 'Visited']].filter(([k]) => can(k === 'bill' ? 'bills' : k)).map(([k, i, t]) => '<button onclick="quick(\'' + k + '\')"><span>' + I[i] + '</span>' + t + '</button>').join('') +
    '<button onclick="goTab(\'parties\')"><span>' + I.parties + '</span>Parties</button></div>' +
    hd('Your route today', now.length > 4 ? '<button onclick="goTab(\'agenda\')">All ' + now.length + '</button>' : '') +
    (all ? '<div class="prog" role="img" aria-label="' + done + ' of ' + all + ' done"><i style="width:' + Math.round(100 * done / all) + '%"></i></div>' : '') +
    (now.length ? '<div class="route">' + now.slice(0, 4).map(stop).join('') + '</div>' : none('agenda', done ? 'Route finished' : 'Nothing for today', done ? 'Everyone on your list is done.' : 'No visits planned, promised or late.')) +
    (INSTALL ? '<button class="btn" style="margin-top:14px" onclick="INSTALL.prompt()">Add to your home screen</button>' : ''));
}
function hAgenda() {
  DAY = DAY || D.day; const t0 = new Date(D.day + 'T00:00:00'), iso = d => d.toLocaleDateString('en-CA');
  const days = Array.from({length: 7}, (_, i) => { const d = new Date(t0); d.setDate(d.getDate() + i); return d; });
  const on = k => D.agenda.filter(a => k === D.day ? a.day <= k : a.day === k), l = on(DAY), g = (w, t) => { const x = l.filter(a => a.why === w); return x.length ? hd(t) + '<div class="route">' + x.map(a => stop(a, l.indexOf(a))).join('') + '</div>' : ''; };
  const sum = l.reduce((s, a) => s + ((party1(a.client_id) || {}).due || 0), 0);
  put(title('Agenda') + '<div class="strip">' + days.map(d => { const k = iso(d); return '<button class="' + (k === DAY ? 'on' : '') + '" aria-pressed="' + (k === DAY) + '" onclick="DAY=\'' + k + '\';hAgenda()">' + d.toLocaleDateString('en-IN', {weekday: 'short'}) + '<b class="num">' + d.getDate() + '</b>' + (on(k).length ? '<i></i>' : '') + '</button>'; }).join('') + '</div>',
    (l.length ? '<div class="chips" style="margin-bottom:0"><span class="tag n" style="padding:8px 12px">' + l.length + (l.length > 1 ? ' stops' : ' stop') + '</span>' + (can('dues') ? '<span class="tag n num" style="padding:8px 12px">' + inr(sum) + ' to collect</span>' : '') + '</div>' : '') +
    (g('plan', 'Planned by the shop') + g('promise', 'Promised to pay') + g('silent', 'Not answering reminders') + g('late', 'Oldest dues') || none('agenda', 'Nothing on this day', 'The shop can plan visits for you, and promises show here too.')) +
    (DAY === D.day && D.today.length ? hd('Done') + '<div class="route">' + D.today.map(doneStop).join('') + '</div>' : ''));
}
function hPick() {
  const w = {bill: ['New bill', 'Who is it for?'], collect: ['Got payment', 'Who paid?'], visit: ['Visited', 'Who did you meet?']}[PICK];
  put(title(w[0]) + (D.on ? searchBar('q', w[1], 'Q=this.value;showParties()') : ''), D.on ? '<div class="panel" id="list"></div>' : needDuty('You are off duty. Turn on duty to make a bill or record anything.'));
  if ($('list')) { $('q').value = Q; showParties(); }
}
function hParties() {
  const owe = D.parties.filter(p => p.due > 0);
  put(title('Parties') + searchBar('q', 'Search ' + D.parties.length + (D.parties.length === 1 ? ' party' : ' parties'), 'Q=this.value;showParties()'),
    chips([['all', 'All ' + D.parties.length], ['owe', 'Owes ' + inr(owe.reduce((s, p) => s + p.due, 0))], ['late', 'Late ' + owe.filter(p => p.late_days).length], ['seen', 'Seen today']].filter(([k]) => can('dues') || !['owe', 'late'].includes(k)), FILT, 'filt') + '<div class="panel" id="list"></div>');
  $('q').value = Q; showParties();
}
function filt(k) { FILT = k; hParties(); }
function showParties() {
  const q = Q.trim().toLowerCase().split(/\s+/), seen = new Set(D.today.map(a => a.party)), f = TAB === 'new' ? 'all' : FILT;
  const l = D.parties.filter(p => q.every(w => p.name.toLowerCase().includes(w)) && (f === 'all' || f === 'owe' && p.due > 0 || f === 'late' && p.due > 0 && p.late_days || f === 'seen' && seen.has(p.name)));
  $('list').innerHTML = l.slice(0, 300).map(p => '<button class="row" data-id="' + esc(p.id) + '" onclick="' + (TAB === 'new' ? 'picked' : 'openP') + '(this.dataset.id)"><span class="av ' + state(p) + '">' + initials(p.name) + '</span><span class="l"><b>' + esc(p.name) +
    '</b><small>' + (!can('dues') ? (seen.has(p.name) ? 'Seen today' : '') : (p.due > 0 ? (p.late_days ? p.late_days + ' days late' : 'Not due yet') : 'Nothing due') + (seen.has(p.name) ? ', seen today' : '')) + '</small></span><span class="r num">' + (p.due > 0 ? inr(p.due) : '') + '</span></button>').join('')
    || '<div class="none">' + I.parties + '<b>' + (D.parties.length ? 'No one here' : 'No parties yet') + '</b>' + (D.parties.length ? 'Try another name or filter.' : 'The shop will give you your parties.') + '</div>';
}
function hBills() {
  const is = {all: () => true, open: b => b.status === 'waiting', go: b => b.status === 'approved' || b.status === 'typing', done: b => b.status === 'done', no: b => b.status === 'rejected'}, n = k => D.bills.filter(is[k]).length;
  const step = {waiting: 1, approved: 2, typing: 2, done: 3};
  put(title('Your bills'), chips([['all', 'All'], ['open', 'Waiting ' + n('open')], ['go', 'Approved ' + n('go')], ['done', 'In Tally ' + n('done')], ['no', 'Not approved ' + n('no')]], BF, 'bfilt') +
    (D.bills.filter(is[BF]).length ? '<div class="panel">' + D.bills.filter(is[BF]).map(b => '<div class="bill"><div class="t"><div class="l"><b>' + esc(b.party) + '</b><small>' + day(b.created_at) + ', ' + b.lines.length + (b.lines.length > 1 ? ' items' : ' item') + (b.tally_number ? ', bill ' + esc(b.tally_number) : '') + '</small></div><div class="r num">' + (b.total == null ? '' : inr(b.total)) + '</div></div>' +
      (b.status === 'rejected' ? '<div class="why">Not approved' + (b.reason ? ': ' + esc(b.reason) : '') + '</div>' : '<div class="track">' + ['Sent', 'Approved', 'In Tally'].map((t, i) => '<span class="' + (i < step[b.status] ? 'y' : '') + '">' + t + '</span>').join('') + '</div>') + '</div>').join('') + '</div>'
      : none('bills', 'No bills here', 'A bill you make goes to the shop to approve, then into Tally.')));
}
function bfilt(k) { BF = k; hBills(); }
function openYou() { push('you'); you(); }
function you() {
  VIEW = 'you'; const cur = document.documentElement.dataset.theme;
  put(title(esc(D.name), true) + '<div class="key" style="margin-top:14px">' + D.parties.length + ' parties with ' + esc(D.shop) + '</div>', hd('Theme') + '<div class="pick">' + Object.entries(THEMES).map(([k, t]) => '<button class="' + (k === cur ? 'on' : '') + '" aria-pressed="' + (k === cur) + '" onclick="setTheme(\'' + k + '\')"><i data-theme="' + k + '"></i>' + t + '</button>').join('') + '</div>' +
    (localStorage.getItem('asva_alerts') ? '' : hd('Morning alert') + '<div class="panel"><div class="none" style="text-align:left;padding:18px">One note a day with your stops.<button class="btn go" style="margin-top:14px" onclick="alertsOn()">Turn on</button></div></div>') +
    hd('Your location') + '<div class="panel"><div class="none" style="text-align:left;padding:18px">' + (D.location ? 'Shared with the shop only while duty is on and this app is open. Turn duty off and sharing stops; the shop then sees the place where you turned it off.' : 'This app does not share your location.') + '</div></div>' +
    (INSTALL ? '<button class="btn go" style="margin-top:20px" onclick="INSTALL.prompt()">Add to your home screen</button>' : ''), true);
}

async function alertsOn() {
  try { const e = await asvaAlerts('/s/sw.js', p => call('/alerts', {endpoint: p})); if (e) return toast(e); localStorage.setItem('asva_alerts', '1'); toast('Done. You get one note each morning.'); you(); }
  catch (e) { toast(e.message || 'Could not turn on. Try again.'); }
}

/* depth in the back stack, so finishing always lands on a tab */
const push = v => history.pushState({v, d: ((history.state || {}).d || 0) + 1}, '');
const finish = () => history.go(-((history.state || {}).d || 1));
async function details(id) {
  const d = await call('/party?id=' + encodeURIComponent(id));
  if (P && P.id === id) Object.assign(P, {bills: d.bills, rates: d.rates, pay: d.pay_link, fix: d.number_wanted});
}
async function openP(id) {
  P = {...party1(id)}; VIEW = 'party'; push('party'); scrollTo(0, 0); party();
  try { await details(id); if (P && P.id === id && VIEW === 'party') party(); } catch (e) { if (e.message) toast(e.message); }
}
function picked(id) {
  P = {...party1(id)}; const got = details(id).catch(() => {});
  if (PICK === 'bill') return newBill();
  logV(PICK); got.then(() => VIEW === 'log' && presets());
}
async function saveNum(b) {
  b.disabled = true;
  try { const r = await call('/number', {client_id: P.id, number: $('wn').value}); P.phone = party1(P.id).phone = r.number; P.fix = false; toast('Saved. Reminders will go here.'); party(); }
  catch (e) { b.disabled = false; if (e.message) toast(e.message); }
}
const lateBy = b => b.due_date ? Math.round((new Date(D.day) - new Date(b.due_date.slice(0, 10))) / 864e5) : 0;
function ageing() {
  if (!P.bills || !P.bills.length) return '<div class="age"></div><div class="key"></div>';
  const g = [['Not due', '#7fbf95', d => d <= 0], ['Up to 30 days', '#F2B705', d => d > 0 && d <= 30], ['31 to 60', '#ee8a3c', d => d > 30 && d <= 60], ['Over 60', '#e2574c', d => d > 60]].map(([t, c, f]) => [t, c, P.bills.filter(b => f(lateBy(b))).reduce((s, b) => s + Number(b.outstanding || 0), 0)]).filter(x => x[2] > 0);
  return '<div class="age">' + g.map(x => '<i style="background:' + x[1] + ';flex:' + x[2] + '"></i>').join('') + '</div><div class="key num">' + g.map(x => '<span style="--c:' + x[1] + '">' + x[0] + ' ' + inr(x[2]) + '</span>').join('') + '</div>';
}
function party() {
  const ph = String(P.phone || '').replace(/\D/g, '').slice(-10), ok = ph.length === 10, a = (h, i, t) => '<a href="' + h + '"' + (h.startsWith('tel') ? '' : ' target="_blank" rel="noopener"') + '>' + I[i] + t + '</a>';
  put(title(esc(P.name), true) + (can('dues') ? '<div class="owe num">' + inr(P.due) + '</div>' + (P.due > 0 ? ageing() : '<div class="key" style="margin-top:10px">Nothing due</div>') : '') +
    (ok || P.pay ? '<div class="reach">' + (ok ? a('tel:+91' + ph, 'call', 'Call') + a('https://wa.me/91' + ph, 'wa', 'WhatsApp') : '') +
      (P.pay ? a('https://wa.me/' + (ok ? '91' + ph : '') + '?text=' + encodeURIComponent(inr(P.due) + ' is due to ' + D.shop + '. Pay here by UPI: ' + P.pay), 'link', 'Pay link') : '') + '</div>' : ''),
    (D.on ? (can('collect') && can('bills') ? '<div class="two">' : '<div>') + (can('collect') ? '<button class="btn go" onclick="logV(\'collect\')">' + I.cash + 'Got payment</button>' : '') + (can('bills') ? '<button class="btn gold" onclick="newBill()">' + I.plus + 'New bill</button>' : '') + '</div><button class="btn" style="margin-top:10px" onclick="logV(\'visit\')">' + I.visit + 'Visited, no payment</button>'
      : needDuty('You are off duty. You can look, but not record anything.')) + (P.fix && D.on ? hd(ok ? 'This number is not working' : 'No WhatsApp number') +
      '<div class="panel" style="padding:16px"><label for="wn" style="margin-top:0">Ask them for their WhatsApp number</label><input class="in1" id="wn" inputmode="numeric" maxlength="14" autocomplete="off" placeholder="10 digits"><button class="btn go" style="margin-top:12px" onclick="saveNum(this)">Save number</button></div>' : '') + (!can('dues') ? '' : hd('Open bills', P.bills && P.bills.length ? '<span class="tag n">' + P.bills.length + '</span>' : '') +
    (P.bills ? P.bills.length ? '<div class="panel">' + P.bills.map(b => { const l = lateBy(b); return '<div class="row"><div class="l"><b>' + esc(b.invoice_number || 'Bill') + '</b><small>' + (b.invoice_date ? day(b.invoice_date) : '') + '</small></div><div class="r num">' + inr(b.outstanding) + '<br><span class="tag ' + (l > 30 ? 'late' : l > 0 ? 'due' : 'paid') + '" style="margin-top:4px">' + (l > 0 ? l + ' days late' : 'Not due') + '</span></div></div>'; }).join('') + '</div>'
      : none('bills', 'No open bills') : '<div class="panel"><div class="none">Loading bills</div></div>')), true);
}
/* ---- payment or visit ---- */
function setMode(btn, k) { LOG.mode = k; for (const b of $('seg').children) { b.classList.toggle('on', b === btn); b.setAttribute('aria-pressed', b === btn); } }
function setDay(n) { const d = new Date(D.day + 'T00:00:00'); d.setDate(d.getDate() + n); const v = d.toLocaleDateString('en-CA'); $('pd').value = $('pd').value === v ? '' : v; days(); }
function days() { for (const b of $('days').children) { const d = new Date(D.day + 'T00:00:00'); d.setDate(d.getDate() + Number(b.dataset.n)); b.classList.toggle('on', d.toLocaleDateString('en-CA') === $('pd').value); } }
function presets() {
  if (!$('fill')) return; const old = (P.bills || [])[0], set = [];
  if (P.due > 0) set.push([P.due, 'All ' + inr(P.due)]); if (old && P.bills.length > 1) set.push([Number(old.outstanding), 'Oldest bill ' + inr(old.outstanding)]);
  $('fill').innerHTML = set.map(x => '<button onclick="$(\'amt\').value=\'' + x[0] + '\'">' + x[1] + '</button>').join('');
}
function logV(kind) {
  LOG = {kind, mode: 'cash'}; VIEW = 'log'; push('log'); scrollTo(0, 0); const pay = kind === 'collect';
  put(title(esc(P.name), true) + (pay ? '<label class="amt num"><span>₹</span><input id="amt" aria-label="Amount in rupees" inputmode="decimal" placeholder="0" autocomplete="off"></label><div class="fill num" id="fill"></div>' : '<div class="key" style="margin-top:14px">You met them, but no payment today</div>'),
    (pay ? '<div class="lab" style="margin-top:2px">How they paid</div><div class="seg" id="seg">' + [['cash', 'Cash'], ['upi', 'UPI'], ['cheque', 'Cheque']].map(([k, t]) => '<button class="' + (k === 'cash' ? 'on' : '') + '" aria-pressed="' + (k === 'cash') + '" onclick="setMode(this,\'' + k + '\')">' + I[k] + t + '</button>').join('') + '</div>' : '') +
    '<label for="pd"' + (pay ? '' : ' style="margin-top:2px"') + '>' + (pay ? 'Will pay the rest on' : 'Will pay on') + ' (optional)</label><div class="chips" id="days" style="margin-bottom:10px">' + [[1, 'Tomorrow'], [3, 'In 3 days'], [7, 'Next week'], [15, 'In 15 days']].map(([n, t]) => '<button data-n="' + n + '" onclick="setDay(' + n + ')">' + t + '</button>').join('') + '</div><input class="in1" id="pd" type="date" min="' + D.day + '" onchange="days()">' +
    '<label for="nt">Note (optional)</label><input class="in1" id="nt" maxlength="300" placeholder="Owner not in, come Monday"><button class="btn gold" style="margin-top:26px" id="go" onclick="saveV()">' + (pay ? 'Save payment' : 'Save visit') + '</button>', true);
  if (pay) { presets(); $('amt').focus(); }
}
async function saveV() {
  const pay = LOG.kind === 'collect', amt = pay ? num($('amt').value) : null;
  if (pay && !(amt > 0)) { toast('Type the amount.'); return $('amt').focus(); }
  const go = $('go'), was = go.textContent, b = {client_id: P.id, amount: amt, mode: LOG.mode, promised_on: $('pd').value || null, note: $('nt').value};
  go.disabled = true; go.textContent = 'Saving';
  try {
    const at = await spot(); await call('/log', {...b, lat: at.lat, lng: at.lng});
    toast(amt ? inr(amt) + ' saved. The shop will confirm it.' : 'Visit saved'); TAB = 'home'; finish(); load().catch(() => {});
  } catch (e) { if (e.message) toast(e.message); go.disabled = false; go.textContent = was; }
}
/* ---- new bill ---- */
async function newBill() {
  if (!B || B.id !== P.id) B = {id: P.id, lines: [], note: '', key: Array.from(crypto.getRandomValues(new Uint8Array(12)), x => x.toString(16).padStart(2, '0')).join('')};
  VIEW = 'bill'; push('bill'); scrollTo(0, 0); bill();
  if (!ITEMS) { try { ITEMS = (await call('/items')).items; } catch (e) { if (e.message) toast(e.message); } if (VIEW === 'bill') find(); }
}
function bill() {
  put(title(esc(P.name), true) + searchBar('iq', 'Add an item', 'find()'),
    '<div id="hits"></div><div class="panel" id="lines"></div><label for="bn">Note for the shop (optional)</label><input class="in1" id="bn" maxlength="300" placeholder="Send with the driver" value="' + esc(B.note) + '" oninput="B.note=this.value">' +
    '<div class="pay"><div><small>Before GST</small><b class="num" id="tot"></b></div><button class="btn gold" id="go" onclick="sendBill()">Send to approve</button></div>', true);
  lines();
}
function find() {
  const q = $('iq').value.trim(), w = q.toLowerCase().split(/\s+/);
  if (!q) { $('hits').innerHTML = ''; return; }
  const h = (ITEMS || []).filter(i => w.every(x => i.name.toLowerCase().includes(x))).slice(0, 8), rates = P.rates || {};
  $('hits').innerHTML = '<div class="panel" style="margin-bottom:16px">' + (h.map(i => '<button class="row" data-n="' + esc(i.name) + '" onclick="add(this.dataset.n)"><span class="av paid">' + I.plus + '</span><span class="l"><b>' + esc(i.name) + '</b>' + (rates[i.name] ? '<small>Their last rate</small>' : '') +
    '</span><span class="r num">' + (rates[i.name] || i.rate ? inr(rates[i.name] || i.rate) : '') + '</span></button>').join('') ||
    (ITEMS ? '<button class="row" onclick="add($(\'iq\').value.trim())"><span class="av due">' + I.plus + '</span><span class="l"><b>Add &quot;' + esc(q) + '&quot;</b><small>Not in the shop\'s item list. The shop will have to correct it.</small></span></button>' : '<div class="none">Loading items</div>')) + '</div>';
}
function add(n) {
  if (!n) return;
  const i = (ITEMS || []).find(x => x.name === n) || {}, had = B.lines.find(l => l.item === n);
  if (had) had.qty = (had.qty || 0) + 1; else B.lines.push({item: n, qty: 1, rate: (P.rates || {})[n] || i.rate || null, unit: i.unit || ''});
  $('iq').value = ''; find(); lines();
  const f = $('q' + B.lines.findIndex(l => l.item === n)); if (f) { f.focus(); f.select(); }
}
function drop(i) { B.lines.splice(i, 1); lines(); }
function edit(i, k, v) { B.lines[i][k] = num(v); sums(); }
function bump(i, n) { B.lines[i].qty = Math.max(1, (B.lines[i].qty || 0) + n); $('q' + i).value = B.lines[i].qty; sums(); }
function lines() {
  $('lines').innerHTML = B.lines.map((l, i) => '<div class="ln"><div class="h"><b>' + esc(l.item) + '</b><button class="x" aria-label="Remove ' + esc(l.item) + '" onclick="drop(' + i + ')">' + I.x + '</button></div><div class="q num"><div><label for="q' + i + '">Quantity' + (l.unit ? ', ' + esc(l.unit) : '') +
    '</label><div class="step"><button aria-label="One less" onclick="bump(' + i + ',-1)">−</button><input id="q' + i + '" inputmode="decimal" value="' + (l.qty ?? '') + '" oninput="edit(' + i + ',\'qty\',this.value)"><button aria-label="One more" onclick="bump(' + i + ',1)">+</button></div></div><div><label for="r' + i +
    '"' + (can('rates') ? '' : ' hidden') + '>Rate</label><input class="rate" id="r' + i + '" inputmode="decimal" placeholder="Shop" value="' + (l.rate ?? '') + '" oninput="edit(' + i + ',\'rate\',this.value)"' + (can('rates') ? '' : ' hidden') + '></div><strong id="s' + i + '"></strong></div></div>').join('')
    || '<div class="none">' + I.bills + '<b>Start with the first item</b>Type its name at the top.</div>';
  sums();
}
function sums() {
  let t = 0;
  B.lines.forEach((l, i) => { const a = (l.qty || 0) * (l.rate || 0); t += a; $('s' + i).textContent = a ? inr(a) : ''; });
  $('tot').textContent = can('rates') ? inr(t) : 'Shop adds rates'; $('go').disabled = !B.lines.length;
}
async function sendBill() {
  const bad = B.lines.findIndex(l => !(l.qty > 0)); if (bad >= 0) { $('q' + bad).focus(); return toast('Type the quantity.'); }
  const go = $('go'); go.disabled = true; go.textContent = 'Sending';
  try {
    await call('/bill', {client_id: P.id, lines: B.lines, note: B.note, key: B.key});
    B = null; toast('Sent to the shop'); TAB = 'bills'; BF = 'all'; finish(); load().catch(() => {});
  } catch (e) { if (e.message) toast(e.message); go.disabled = false; go.textContent = 'Send to approve'; }
}
addEventListener('popstate', e => {
  if (!D) return;
  scrollTo(0, 0);
  if (e.state && e.state.v === 'party' && P) { VIEW = 'party'; party(); } else { VIEW = 'home'; home(); }
});
addEventListener('beforeinstallprompt', e => { e.preventDefault(); INSTALL = e; });
history.replaceState(null, '');
load().then(() => { try { localStorage.setItem('asva_sales', '__BASE__'); } catch (e) {} ping(); }).catch(e => { if (e.message) splash('Could not open', esc(e.message), '<button class="btn gold" onclick="location.reload()">Try again</button>'); });
</script></body></html>"""
SALESMAN_HTML = SALESMAN_HTML.replace("__THEMES__", THEMES).replace("__FONT__", FONT)
