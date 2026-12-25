"""The phone app's front end, kept out of the router so it can be read.

One file, no build step, no framework. It is served by app.routers.mobile as a
single HTML document and talks to /m/api/* with the shop's own token.

Layout rules this file keeps to, because a shopkeeper uses it one-handed while
standing in his shop:
  - four screens, never more: Today (the day's list, then its result), Recovery (who
    owes), Bills, Salesmen. Settings sit behind the gear, voice is a button on top;
  - one job per screen, and the first screen answers "what do I do now";
  - money is tabular-nums and Indian-grouped, so lakhs read at a glance;
  - urgency is a stripe down the left of a row, not a rainbow of pills;
  - a party opens as a full page, never a dialog, because a dialog on a 360px
    screen puts its own buttons off the bottom edge;
  - every action says what happened, on the row it happened to.
"""

APP_HTML = r"""<!doctype html><html lang="en"><head>
<meta charset="utf-8"><title>ASVA</title>
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#f3f4ef" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#0a1310" media="(prefers-color-scheme: dark)">
<meta name="referrer" content="no-referrer">
<link rel="manifest" href="/m/manifest.webmanifest">
<link rel="apple-touch-icon" href="/logo.png">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter+Tight:wght@400;500;600;700;800&display=swap" rel="stylesheet">
<style>
 :root{
   --bg:#f3f4ef;--bg2:#eceee7;--card:#ffffff;--ink:#0f1f1a;--ink2:#34463f;--muted:#6b7c74;
   --line:#e4e8e1;--line2:#eef0ea;--accent:#0b5e45;--accent2:#0f7a59;--accent-ink:#0b5e45;
   --accent-wash:#e6f2ec;--hero:#073d2e;--hero2:#0b5e45;--lime:#c9f26d;--hero-ink:#eaf7ef;--hero-mut:#a8cbbb;
   --wa:#25d366;--wa-ink:#06331a;
   --crit:#d2452b;--crit-bg:#fdebe6;--warn:#a26200;--warn-bg:#fbf1dc;--ok:#0b7a4f;
   --shadow:0 1px 1px rgba(10,40,30,.04),0 8px 24px -10px rgba(10,40,30,.16);
   --shadow-sm:0 1px 1px rgba(10,40,30,.04),0 2px 10px -4px rgba(10,40,30,.10);
   --r:22px;--r2:16px;--r3:12px;
   --tabh:64px;
   --ease:cubic-bezier(.2,.8,.2,1);
 }
 @media (prefers-color-scheme:dark){:root{
   --bg:#0a1310;--bg2:#121c18;--card:#141f1b;--ink:#e8f2ec;--ink2:#b8c9c0;--muted:#86998f;
   --line:#22302a;--line2:#1b2722;--accent:#5fd69a;--accent2:#4cc78a;--accent-ink:#8fe6b7;
   --accent-wash:#13271f;--hero:#0e3328;--hero2:#124537;--lime:#c9f26d;--hero-ink:#eaf7ef;--hero-mut:#97bcac;
   --wa:#25d366;--wa-ink:#04240f;
   --crit:#ff8a70;--crit-bg:#33201c;--warn:#e7b96b;--warn-bg:#2e2717;--ok:#5fd69a;
   --shadow:0 1px 1px rgba(0,0,0,.3),0 10px 28px -12px rgba(0,0,0,.7);
   --shadow-sm:0 1px 1px rgba(0,0,0,.3),0 3px 12px -6px rgba(0,0,0,.6);
 }}
 *{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
 html,body{overflow-x:clip}
 body{margin:0;font-family:'Inter Tight',system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;font-size:16px;
   background:var(--bg);color:var(--ink);-webkit-font-smoothing:antialiased;
   text-rendering:optimizeLegibility;padding-bottom:calc(var(--tabh) + 26px + env(safe-area-inset-bottom))}
 body.noTabs{padding-bottom:28px}
 @media (prefers-reduced-motion:no-preference){
   .fade{animation:fade .42s var(--ease) both}
   .d1{animation-delay:.05s}.d2{animation-delay:.1s}
   @keyframes fade{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
 }
 .num{font-variant-numeric:tabular-nums;font-feature-settings:"tnum"}

 /* ── chrome ─────────────────────────────────────────────────────────── */
 header{position:sticky;top:0;z-index:30;display:flex;align-items:center;gap:11px;
   padding:calc(env(safe-area-inset-top) + 11px) 16px 11px;background:color-mix(in srgb,var(--bg) 88%,transparent);
   backdrop-filter:saturate(160%) blur(18px);border-bottom:1px solid transparent}
 header .mark{flex:none;width:32px;height:32px;display:grid;place-items:center;
   line-height:0}
 header .mark img,header .mark svg{display:block;width:32px;height:32px}
 .login .lm img,.login .lm svg{display:block;width:100%;height:100%}
 header .who{flex:1;min-width:0}
 header .n{font-weight:700;font-size:1.02rem;letter-spacing:-.015em;white-space:nowrap;
   overflow:hidden;text-overflow:ellipsis}
 header .s{font-size:.73rem;color:var(--muted);margin-top:1px}
 header .back{flex:none;width:44px;height:44px;border:0;background:var(--card);box-shadow:var(--shadow-sm);
   color:var(--ink);border-radius:999px;font-size:1.15rem;line-height:1;cursor:pointer}
 .wrap{padding:16px 16px 26px;max-width:620px;margin:0 auto}

 /* ── bottom bar ─────────────────────────────────────────────────────── */
 nav.tabs{position:fixed;left:12px;right:12px;bottom:calc(10px + env(safe-area-inset-bottom));z-index:40;
   display:grid;grid-template-columns:repeat(4,1fr);max-width:520px;margin:0 auto;padding:6px;gap:4px;
   background:color-mix(in srgb,var(--card) 86%,transparent);backdrop-filter:saturate(170%) blur(20px);
   border:1px solid color-mix(in srgb,var(--line) 70%,transparent);border-radius:999px;box-shadow:var(--shadow)}
 nav.tabs button{appearance:none;border:0;background:none;padding:7px 2px;cursor:pointer;border-radius:999px;
   display:flex;flex-direction:column;align-items:center;justify-content:center;gap:2px;color:var(--muted);
   font:inherit;font-size:.68rem;font-weight:650;min-height:calc(var(--tabh) - 12px);
   transition:background .25s var(--ease),color .25s var(--ease)}
 nav.tabs button svg{width:22px;height:22px}
 nav.tabs button.on{color:var(--hero-ink);background:var(--hero)}
 @media (prefers-color-scheme:dark){nav.tabs button.on{color:var(--hero);background:var(--lime)}}
 nav.tabs .dot{position:absolute;margin:-2px 0 0 15px;width:7px;height:7px;border-radius:999px;
   background:var(--crit)}

 /* ── blocks ─────────────────────────────────────────────────────────── */
 .lede{font-size:1.9rem;line-height:1.06;letter-spacing:-.035em;font-weight:800;margin:6px 0 6px}
 .leded{color:var(--muted);font-size:.93rem;line-height:1.5}
 .sect{display:flex;align-items:baseline;gap:8px;margin:28px 4px 10px;
   font-size:1.06rem;font-weight:750;letter-spacing:-.015em;color:var(--ink)}
 .sect .cnt{margin-left:auto;font-weight:600;font-size:.8rem;color:var(--muted);letter-spacing:0}
 .card{background:var(--card);border:0;border-radius:var(--r);
   padding:18px;box-shadow:var(--shadow-sm)}
 .card+.card{margin-top:10px}

 .big{background:var(--card);border:0;border-radius:var(--r);
   padding:18px;box-shadow:var(--shadow-sm)}
 .big .l{font-size:.8rem;font-weight:650;color:var(--muted)}
 .big .v{font-size:2.05rem;font-weight:700;letter-spacing:-.03em;margin-top:6px;line-height:1}
 .big .s{color:var(--muted);font-size:.84rem;margin-top:7px}
 .duo{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:10px}
 .hero{margin-top:14px;border-radius:28px;padding:22px 20px 18px;color:var(--hero-ink);
   background:radial-gradient(120% 90% at 100% 0%,var(--hero2) 0%,var(--hero) 62%);box-shadow:var(--shadow);
   position:relative;overflow:hidden}
 .hero .hl{font-size:.86rem;color:var(--hero-mut);font-weight:600}
 .hero .hv{font-size:clamp(2.4rem,11vw,3.2rem);font-weight:800;letter-spacing:-.045em;line-height:1;margin:8px 0 4px}
 .hero .hv small{font-size:.55em;font-weight:700;margin-right:2px;color:var(--hero-mut)}
 .hero .hs{font-size:.88rem;color:var(--hero-mut)}
 .hero .hs b{color:var(--hero-ink);font-weight:650}
 .age{display:flex;height:10px;border-radius:999px;overflow:hidden;margin:18px 0 8px;gap:2px;
   background:rgba(255,255,255,.08)}
 .age i{display:block;height:100%;min-width:3px}
 .agek{display:flex;flex-wrap:wrap;gap:4px 12px;font-size:.74rem;color:var(--hero-mut)}
 .agek span::before{content:'';display:inline-block;width:8px;height:8px;border-radius:2px;margin-right:5px;
   background:var(--c);vertical-align:0}
 .hin{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-top:16px;padding-top:14px;
   border-top:1px solid rgba(255,255,255,.12)}
 .hin .v{font-size:1.25rem;font-weight:750;letter-spacing:-.02em;color:var(--lime)}
 .hin .l{font-size:.8rem;color:var(--hero-mut)}
 .duo .big{padding:14px}
 .duo .big .v{font-size:1.32rem;margin-top:4px}

 /* act card: the one thing to do, in the accent wash. Used at most once. */
 .act{background:var(--accent-wash);border:0;border-radius:var(--r);padding:18px}
 .act h3{margin:0 0 6px;font-size:1.02rem;letter-spacing:-.015em}
 .act p{margin:0;color:var(--ink2);font-size:.88rem;line-height:1.52}

 /* ── rows ───────────────────────────────────────────────────────────── */
 .rows{background:var(--card);border:0;border-radius:var(--r);overflow:hidden;
   box-shadow:var(--shadow-sm)}
 .row{display:flex;align-items:center;gap:12px;padding:15px 16px;cursor:pointer;
   border-top:1px solid var(--line2);position:relative;background:none;border-left:0;
   border-right:0;border-bottom:0;width:100%;text-align:left;font:inherit;color:inherit}
 .row:first-child{border-top:0}
 .row:active{background:var(--bg2)}
 .row .stripe,.trow .stripe{position:absolute;left:0;top:14px;bottom:14px;width:4px;border-radius:0 4px 4px 0;background:transparent}
 .row.sv2 .stripe{background:var(--crit)}
 .row.sv1 .stripe{background:var(--warn)}
 .row .nm{flex:1;min-width:0}
 .row .nm b{display:block;font-weight:650;font-size:.95rem;letter-spacing:-.01em;
   overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
 .row .nm span{display:block;font-size:.76rem;color:var(--muted);margin-top:2px}
 .row .nm span .pill{display:inline-block;margin:0 4px 0 0;padding:2px 8px;font-size:.68rem;vertical-align:1px}
 .row .amt{flex:none;font-weight:700;font-size:.95rem;letter-spacing:-.01em}
 .row .chev{flex:none;color:var(--muted);font-size:1.15rem;line-height:1;opacity:.6}
 .row .mini{flex:none;width:34px;height:34px;border-radius:999px;display:grid;place-items:center;
   background:var(--bg2);color:var(--ink2);border:1px solid var(--line)}
 .row .mini svg{width:17px;height:17px}
 .rk{flex:none;width:22px;text-align:center;font-weight:700;font-size:.8rem;color:var(--muted)}
 .trow{display:block;padding:15px 16px 14px;border-top:1px solid var(--line2);position:relative;
   cursor:pointer}
 .trow:first-child{border-top:0}
 .trow:active{background:var(--bg2)}
 .trow.sv2 .stripe{background:var(--crit)}
 .trow.sv1 .stripe{background:var(--warn)}
 .thead{display:flex;align-items:center;gap:12px}
 /* .row .nm rules do not reach here, and without these the party name and the
    "312 days late" line render as one run-on string. */
 .trow .nm{flex:1;min-width:0}
 .trow .nm b{display:block;font-weight:650;font-size:.95rem;letter-spacing:-.01em;
   overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
 /* direct child only: the reliability dot is a span INSIDE <b>, and a blanket
    span{display:block} here knocked it onto its own line above the name. */
 .trow .nm > span{display:block;font-size:.76rem;color:var(--muted);margin-top:2px}
 .trow .amt{flex:none;font-weight:700;font-size:.95rem;letter-spacing:-.01em}
 .gd{display:inline-block;width:7px;height:7px;border-radius:999px;margin-right:7px;
   vertical-align:middle}
 .ract{display:flex;gap:7px;margin:10px 0 0 34px;flex-wrap:wrap}
 .qa{appearance:none;display:inline-flex;align-items:center;justify-content:center;gap:6px;
   font:inherit;font-size:.84rem;font-weight:650;padding:9px 14px;border-radius:999px;
   border:0;background:var(--bg2);color:var(--ink2);cursor:pointer;
   text-decoration:none;min-height:40px;white-space:nowrap;transition:transform .15s var(--ease)}
 .qa svg{width:15px;height:15px}
 .qa:active{transform:scale(.97)}
 .qa[disabled]{opacity:.55;pointer-events:none}
 .qa-pri{background:var(--hero);color:var(--hero-ink)}
 @media (prefers-color-scheme:dark){.qa-pri{background:var(--accent);color:#04241a}}
 /* 320px phones are still common in this trade. Shrink the action strip
    rather than let it wrap, so Check never drops onto its own line. */
 @media(max-width:379px){
   .ract{margin-left:0;gap:6px}
   .qa{font-size:.78rem;padding:7px 9px}
   .qa svg{width:14px;height:14px}
   .big .l{letter-spacing:.06em}
 }

 /* ── order cards (Order Desk) ───────────────────────────────────────── */
 .ocard{margin-bottom:12px}
 .ohead{display:flex;justify-content:space-between;align-items:baseline;gap:10px}
 .ohead b{font-weight:700;font-size:.98rem;min-width:0;overflow-wrap:anywhere}
 .ohead span{font-size:.75rem;color:var(--muted);white-space:nowrap}
 .owes{color:var(--crit);font-weight:600;font-size:.8rem;margin-top:3px}
 .said{font-size:.8rem;color:var(--muted);margin-top:6px;overflow-wrap:anywhere;white-space:pre-line}
 .oline{display:flex;align-items:flex-start;gap:12px;padding:10px 0 0;margin-top:10px;
   border-top:1px solid var(--line2)}
 .oline .nm{flex:1;min-width:0}
 .oline .nm b{display:block;font-weight:600;font-size:.9rem;overflow-wrap:anywhere}
 .oline .nm span{display:block;font-size:.77rem;color:var(--muted);margin-top:2px}
 .otot{display:flex;justify-content:space-between;align-items:baseline;margin-top:10px;
   padding-top:10px;border-top:1px solid var(--line)}
 .otot b{font-weight:700}
 .oerr{margin-top:10px;font-size:.8rem;color:var(--crit)}
 .ohint{margin-top:10px;font-size:.8rem;color:var(--warn)}
 .fitem{margin-top:6px;font-size:.92rem}

 /* ── settings rows ──────────────────────────────────────────────────── */
 .srow{display:flex;align-items:center;gap:12px;padding:14px;border-top:1px solid var(--line2)}
 .srow:first-child{border-top:0}
 .srow .sl{flex:1;min-width:0}
 .srow .sl b{display:block;font-weight:600;font-size:.92rem}
 .srow .sl span{display:block;font-size:.77rem;color:var(--muted);margin-top:2px;line-height:1.45}
 .sw{flex:none;width:50px;height:30px;border-radius:999px;border:1px solid var(--line);
   background:var(--bg2);position:relative;cursor:pointer;transition:background .18s}
 .sw::after{content:'';position:absolute;top:3px;left:3px;width:22px;height:22px;border-radius:999px;
   background:#fff;box-shadow:0 1px 3px rgba(0,0,0,.22);transition:transform .18s}
 .sw::before{content:'';position:absolute;inset:-9px -6px}  /* a thumb-sized target */
 .sw.on{background:var(--accent);border-color:var(--accent)}
 .sent{margin-top:8px;text-align:left}
 .sent summary{cursor:pointer;color:var(--ink2);font-weight:600;padding:8px 0;list-style:none}
 .sent summary::-webkit-details-marker{display:none}
 .sent ol{margin:4px 0 0;padding-left:22px;color:var(--ink2);line-height:1.7}
 .sw.on::after{transform:translateX(20px)}

 /* ── controls ───────────────────────────────────────────────────────── */
 .btn{appearance:none;display:inline-flex;align-items:center;justify-content:center;gap:8px;
   font:inherit;font-weight:700;font-size:.95rem;padding:13px 18px;border-radius:999px;
   border:1px solid var(--line);background:var(--card);color:var(--ink);cursor:pointer;
   text-decoration:none;min-height:48px;transition:transform .15s var(--ease)}
 .btn:active{transform:scale(.985)}
 .btn[disabled]{opacity:.55;pointer-events:none}
 .btn svg{width:18px;height:18px}
 .btn-pri{background:var(--hero);border-color:var(--hero);color:var(--hero-ink)}
 @media (prefers-color-scheme:dark){.btn-pri{background:var(--accent);border-color:var(--accent);color:#04241a}}
 .btn-wa{background:var(--wa);border-color:var(--wa);color:var(--wa-ink)}
 .btn-dang{color:var(--crit);border-color:color-mix(in srgb,var(--crit) 35%,transparent)}
 .btn-full{width:100%}
 .acts{display:flex;gap:9px;flex-wrap:wrap}
 .acts .btn{flex:1 1 0;min-width:132px}
 input,select,textarea{font:inherit;font-size:16px;width:100%;padding:13px 15px;border:1.5px solid var(--line);
   border-radius:var(--r2);background:var(--card);color:var(--ink);min-height:50px;transition:border-color .2s}
 input:focus,select:focus,textarea:focus{border-color:var(--accent);outline:none}
 textarea{min-height:150px;resize:vertical;line-height:1.5}
 input:focus-visible,select:focus-visible,textarea:focus-visible,.btn:focus-visible,.row:focus-visible,
 nav.tabs button:focus-visible,.sw:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
 label.fl{display:block;font-size:.78rem;font-weight:600;color:var(--muted);margin:0 0 6px 2px}
 .fgrid{display:grid;gap:12px}
 .f2{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:12px}
 .fnet{font-size:.82rem;color:var(--muted);margin:8px 0 0 2px}

 .find{display:flex;gap:9px;margin-bottom:11px}
 .find input{flex:1}
 .find select{flex:none;width:auto;min-width:118px}
 .chips{display:flex;gap:7px;overflow-x:auto;padding:0 0 4px;margin:0 0 11px;
   scrollbar-width:none;-ms-overflow-style:none}
 .chips::-webkit-scrollbar{display:none}
 .chips::after{content:'';flex:none;width:4px}
 .chip{flex:none;appearance:none;font:inherit;font-size:.82rem;font-weight:600;padding:8px 13px;
   border-radius:999px;border:1px solid var(--line);background:var(--card);color:var(--ink2);
   cursor:pointer;white-space:nowrap;min-height:38px}
 .chip.on{background:var(--hero);border-color:var(--hero);color:var(--hero-ink)}

 .pill{display:inline-block;font-size:.72rem;font-weight:700;padding:4px 9px;border-radius:999px;
   letter-spacing:.02em}
 .pill-on{background:var(--accent-wash);color:var(--accent-ink)}
 .pill-off{background:var(--bg2);color:var(--muted)}
 .pill-crit{background:var(--crit-bg);color:var(--crit)}
 .pill-warn{background:var(--warn-bg);color:var(--warn)}

 .bill{display:flex;align-items:center;gap:10px;padding:11px 0;border-top:1px solid var(--line2);
   font-size:.9rem}
 .bill:first-child{border-top:0}
 .bill .inv{flex:1;min-width:0;color:var(--ink2);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
 .bill .od{margin-left:7px;font-size:.72rem;font-weight:700;color:var(--crit)}
 .bill .amt{font-weight:650}
 .letter{white-space:pre-wrap;font-size:.9rem;line-height:1.62;color:var(--ink2);overflow-wrap:anywhere}
 .msg{padding:11px 0;border-top:1px solid var(--line2);font-size:.9rem;color:var(--ink2);line-height:1.5}
 .msg:first-child{border-top:0}
 .msg span{display:block;font-size:.73rem;color:var(--muted);margin-top:3px}

 .empty{text-align:center;padding:40px 18px;color:var(--muted)}
 .empty .em{width:34px;height:34px;margin:0 auto 12px;border:1.5px solid var(--line);
   border-radius:999px;display:grid;place-items:center}
 .empty .em svg{width:17px;height:17px}
 .empty b{display:block;color:var(--ink);font-size:1rem;margin-bottom:5px}
 .err{background:var(--crit-bg);color:var(--crit);border-radius:var(--r);padding:16px;
   text-align:center;line-height:1.55}
 .shim{background:linear-gradient(100deg,var(--bg2) 20%,var(--line2) 42%,var(--bg2) 64%);
   background-size:220% 100%;border-radius:var(--r3);animation:sh 1.3s linear infinite}
 @keyframes sh{to{background-position:-120% 0}}
 .pager{display:flex;align-items:center;gap:10px;justify-content:center;margin-top:14px}
 .pinfo{color:var(--muted);font-size:.82rem;text-align:center;margin-top:12px}
 .foot{color:var(--muted);font-size:.76rem;text-align:center;line-height:1.6;margin:24px 0 4px}
 .steps{margin:0;padding-left:20px;line-height:1.55}.steps li+li{margin-top:10px}
 .cmd{margin-top:8px;padding:10px 12px;border-radius:var(--r3);background:var(--bg2);border:1px solid var(--line);
   font-family:ui-monospace,Consolas,monospace;font-size:.74rem;word-break:break-all;user-select:all}
 .foot a{color:var(--accent-ink)}

 #tst{position:fixed;left:50%;transform:translateX(-50%);bottom:calc(var(--tabh) + 30px + env(safe-area-inset-bottom));
   z-index:90;background:var(--ink);color:var(--bg);padding:11px 17px;border-radius:999px;
   font-size:.88rem;font-weight:600;box-shadow:var(--shadow);max-width:88vw;text-align:center}
 .install{display:flex;align-items:center;gap:11px;background:var(--card);border:0;
   border-radius:var(--r);padding:13px 14px;margin-bottom:14px;box-shadow:var(--shadow-sm)}
 .install .it{flex:1;font-size:.86rem;line-height:1.45;color:var(--ink2)}
 .install .x{appearance:none;border:0;background:none;color:var(--muted);font-size:1.25rem;
   cursor:pointer;padding:0 2px;min-height:40px;min-width:32px}

 .login{min-height:76vh;display:flex;flex-direction:column;justify-content:center;
   padding:28px 20px;max-width:420px;margin:0 auto}
 .login .lm{width:50px;height:50px;margin-bottom:20px}
 .login h1{font-size:2rem;line-height:1.05;letter-spacing:-.035em;font-weight:800;margin:0 0 10px}
 .login p{color:var(--muted);margin:0 0 20px;line-height:1.55;font-size:.92rem}
</style></head><body>
<div id="app"></div>
<script>
// ── token ────────────────────────────────────────────────────────────────
// A token in the address bar ends up in history and in any Referer header, so
// it is stored once and scrubbed out of the URL immediately.
var TOKEN = '', LOGIN = '';
try {
  var qs = new URLSearchParams(location.search);
  var qt = (qs.get('token') || '').trim();
  LOGIN = (qs.get('login') || '').trim();          // one-time code from the WhatsApp link: traded in boot()
  if (qt) localStorage.setItem('asva_m_token', qt);
  if (qt || LOGIN) history.replaceState(null, '', location.pathname);
  TOKEN = localStorage.getItem('asva_m_token') || '';
} catch (e) { TOKEN = ''; }

var app = document.getElementById('app');
var S = {sum:null, today:null, money:null, picks:null, inbox:null, cp:null, orders:null};
var TAB = 'today';
var INSTALL_EVT = null;
window.addEventListener('beforeinstallprompt', function(e){ e.preventDefault(); INSTALL_EVT = e; });

// ── helpers ──────────────────────────────────────────────────────────────
function esc(s){return String(s==null?'':s).replace(/[&<>"]/g,function(m){
  return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[m];});}
function jq(v){return JSON.stringify(String(v==null?'':v)).replace(/"/g,'&quot;');}
function digits(w){return String(w||'').replace(/[^0-9]/g,'');}
function waNum(w){var t=digits(w);if(t.length===10)t='91'+t;return t.length>=11?t:'';}
function telNum(w){var t=digits(w);return t.length>=10?('+'+(t.length===10?'91':'')+t):'';}
function rupee(v){return '&#8377;'+esc(v);}
var MON = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
function dmy(iso){
  var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso||''));
  if (!m) return String(iso||'');
  return String(+m[3]) + ' ' + MON[+m[2]-1] + (+m[1] < new Date().getFullYear() ? ' ' + m[1] : '');
}
// Why a party is paused. Someone who wrote "bill galat hai" has not promised
// anything, and calling it a promise sends the owner chasing the wrong thing.
function holdWords(kind, promiseDate, holdUntil){
  var until = holdUntil ? dmy(holdUntil) : '';
  if (kind === 'dispute') return {head: 'Questioned a bill' + (until ? ', paused until ' + until : ''),
    tag: 'questioned a bill', btn: 'Sorted out, chase again', list: 'questioned a bill'};
  if (kind === 'paid_claim') return {head: 'Says they have paid' + (until ? ', paused until ' + until : ''),
    tag: 'says paid', btn: 'Not paid yet, chase again', list: 'says paid'};
  var by = dmy(promiseDate || holdUntil || '');
  return {head: 'Promised to pay' + (by ? ' by ' + by : ''), tag: 'promised' + (by ? ' ' + by : ''),
    btn: 'Not paid yet, chase again', list: 'promised to pay' + (by ? ' by ' + by : '')};
}
function prettyPhone(w){
  var t = digits(w);
  if (t.length === 12 && t.slice(0,2) === '91') t = t.slice(2);
  return t.length === 10 ? '+91 ' + t.slice(0,5) + ' ' + t.slice(5) : String(w || '');
}

var I = {
  today:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12h4l2.5 6 5-13L17 12h4"/></svg>',
  bag:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3.5" y="8" width="17" height="11.5" rx="2.5"/><path d="M9 8V6.500A2 2 0 0 1 11 4.500h2a2 2 0 0 1 2 2V8M3.500 13h17"/></svg>',
  people:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="9" cy="8" r="3.2"/><path d="M3 20c0-3.3 2.7-5.5 6-5.5s6 2.2 6 5.5"/><path d="M16 5.5a3.2 3.2 0 0 1 0 5"/><path d="M18 14.8c2 .7 3 2.6 3 5.2"/></svg>',
  money:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M7 6h8M7 10h8M13 6c2.8 0 2.8 4 0 4H8l6 8"/></svg>',
  gear:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M12 3v2.2M12 18.8V21M4.2 7.5l1.9 1.1M17.9 15.4l1.9 1.1M4.2 16.5l1.9-1.1M17.9 8.6l1.9-1.1"/></svg>',
  wa:'<svg viewBox="0 0 24 24" fill="currentColor"><path d="M12.04 2C6.6 2 2.2 6.4 2.2 11.84c0 1.74.46 3.42 1.32 4.9L2 22l5.4-1.42a9.8 9.8 0 0 0 4.64 1.18c5.44 0 9.84-4.4 9.84-9.84S17.48 2 12.04 2m5.72 13.9c-.24.68-1.4 1.3-1.94 1.34-.54.06-1.02.24-3.48-.72s-4-3.52-4.16-3.68c-.16-.18-1-1.32-1-2.52s.62-1.78.84-2.02c.22-.26.48-.3.64-.3h.46c.16 0 .36-.04.56.42.2.5.7 1.7.76 1.82.06.12.1.26.02.42-.08.16-.16.26-.3.42l-.26.3c-.1.1-.2.2-.1.4.1.18.5.84 1.08 1.36.74.66 1.26.86 1.44.96.18.1.3.08.4-.04.12-.14.5-.58.64-.78.12-.2.26-.16.42-.1.18.06 1.1.52 1.3.62.2.1.32.14.36.22.04.1.04.56-.18 1.22"/></svg>',
  call:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 3.5h3l1.6 4-2 1.4a11.5 11.5 0 0 0 5.5 5.5l1.4-2 4 1.6v3c0 .8-.7 1.5-1.5 1.5A15.5 15.5 0 0 1 3.5 5C3.5 4.2 4.2 3.5 5 3.5"/></svg>',
  bell:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M18 15.5V10a6 6 0 1 0-12 0v5.5L4.5 18h15z"/><path d="M9.5 21h5"/></svg>',
  tick:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M4.5 12.5l5 5 10-11"/></svg>',
  find:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="11" cy="11" r="6.2"/><path d="M15.6 15.6 21 21"/></svg>',
  bill:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M6 3h12v18l-3-2-3 2-3-2-3 2zM9.500 8h5M9.500 12h5"/></svg>',
  mic:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.500 11.500a6.500 6.500 0 0 0 13 0M12 18v3"/></svg>',
  plus:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>',
  cam:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 8.5h3.2l1.4-2h8.8l1.4 2H21v10H3z"/><circle cx="12" cy="13" r="3.2"/></svg>'
};
// The real ASVA mark, served by the site router on this same host. What was
// here before was a hand-drawn green chevron that resembled nothing.
var MARK = '<img src="/logo.png" alt="ASVA" width="64" height="64"'
 + ' style="width:100%;height:100%;object-fit:contain;display:block">';

// ── net ──────────────────────────────────────────────────────────────────
async function api(path){
  var r = await fetch('/m/api/' + path + (path.indexOf('?')<0?'?':'&')
                      + 'token=' + encodeURIComponent(TOKEN), {cache:'no-store'});
  if (r.status === 401) { logout(); throw new Error('unauthorised'); }
  if (r.status === 402) throw new Error('locked');
  if (!r.ok) throw new Error('http ' + r.status);
  return r.json();
}
async function post(path, body){
  body = body || {}; body.token = TOKEN;
  var r = await fetch('/m/api/' + path, {method:'POST',
    headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
  if (r.status === 401) { logout(); throw new Error('unauthorised'); }
  var j = null; try { j = await r.json(); } catch(e){}
  if (!r.ok) throw new Error((j && (j.detail || j.error)) || ('http ' + r.status));
  return j || {};
}
function toast(m){
  var t = document.getElementById('tst');
  if (!t) { t = document.createElement('div'); t.id = 'tst'; document.body.appendChild(t); }
  t.innerHTML = esc(m);
  clearTimeout(t._h); t._h = setTimeout(function(){ if(t) t.remove(); }, 2600);
}
function busy(btn, label){
  if (!btn) return function(){};
  var old = btn.innerHTML; btn.disabled = true; btn.innerHTML = esc(label || 'Working...');
  return function(){ btn.disabled = false; btn.innerHTML = old; };
}

// ── chrome ───────────────────────────────────────────────────────────────
function header(title, sub, back){
  return '<header>'
   + (back ? '<button class="back" onclick="' + esc(back) + '" aria-label="Back">&#8592;</button>'
           : '<div class="mark">' + MARK + '</div>')
   + '<div class="who"><div class="n">' + esc(title) + '</div>'
   + '<div class="s">' + esc(sub || '') + '</div></div>'
   + (back || !TOKEN ? '' : '<button class="gear" aria-label="Settings" onclick="go(\'setup\')">' + I.gear + (S.sum && S.sum.stage === 'pick' ? '<span class="dot"></span>' : '') + '</button>') + '</header>';
}
function tabs(){
  var items = [['today','Today',I.today], ['parties','Recovery',I.money], ['bills','Bills',I.bill], ['team','Salesmen',I.people]];
  return '<nav class="tabs" aria-label="Screens">' + items.map(function(it){
    var n = it[0] === 'team' ? (S.team || {}).waiting : 0;
    return '<button class="' + (TAB === it[0] ? 'on' : '') + '"' + (TAB === it[0] ? ' aria-current="page"' : '') + ' onclick="go(' + jq(it[0]) + ')">'
      + it[2] + (n ? '<i>' + n + '</i>' : '') + '<span>' + it[1] + '</span></button>';
  }).join('') + '</nav><button class="mic" aria-label="Speak to ASVA" onclick="voiceOpen()">' + I.mic + '</button>';
}
function shell(title, sub, inner){
  document.body.classList.remove('noTabs');
  app.innerHTML = header(title, sub, '') + '<div class="wrap">' + inner + '</div>' + tabs();
}
function skeleton(){
  var b = function(w,h){ return '<div class="shim" style="height:'+h+'px;width:'+w+'"></div>'; };
  var rows = '';
  for (var i=0;i<5;i++) rows += '<div style="display:flex;gap:12px;align-items:center;padding:13px 2px">'
    + b('58%',13) + '<div style="flex:1"></div>' + b('62px',13) + '</div>';
  return b('100%',96) + '<div style="height:14px"></div>' + rows;
}
function errBox(retry){
  return '<div class="err">Could not reach ASVA.<br>Check your internet.'
   + '<div style="margin-top:12px"><button class="btn" onclick="' + esc(retry)
   + '">Try again</button></div></div>';
}
function emptyBox(icon, head, sub){
  return '<div class="empty"><div class="em">' + icon + '</div><b>' + esc(head) + '</b>'
   + esc(sub || '') + '</div>';
}

// ── router ───────────────────────────────────────────────────────────────
function go(tab){
  TAB = tab; window.scrollTo(0,0);
  if (tab === 'today')   return renderToday();
  if (tab === 'parties') return renderParties();
  if (tab === 'bills')   return renderBills();
  if (tab === 'team')    return renderTeam();
  return renderSetup();
}
function shopName(){
  return (S.today && S.today.business) || (S.sum && S.sum.business_name) || 'ASVA';
}
function shopSub(){
  var d = S.today || S.sum;
  if (!d) return '';
  var t = d.tally_synced;
  var on = (d.reminders_on_count !== undefined) ? d.reminders_on_count : d.reminders_on;
  if (on === undefined) return '';
  return 'Tally ' + (t === 'never' ? 'not synced yet' : t)
       + ', reminders on for ' + on;
}

async function redeemLogin(code){
  var r = await fetch('/m/api/login', {method:'POST', headers:{'Content-Type':'application/json'},
                                       body: JSON.stringify({code: code})});
  var j = {}; try { j = await r.json(); } catch (e) {}
  if (!r.ok || !j.token) throw new Error(j.detail || 'That code did not work.');
  try { localStorage.setItem('asva_m_token', j.token); } catch (e) {}
  TOKEN = j.token; S.sum = null; S.today = null;
}
async function boot(){
  if (LOGIN) {
    var code = LOGIN; LOGIN = '';
    try { await redeemLogin(code); }
    catch (e) { if (!TOKEN) { loginView(); toast(e.message + ' Send APP to the ASVA number for a new link.'); return; } }
  }
  if (!TOKEN) return loginView();
  shell('ASVA', '', skeleton());
  try { S.sum = await api('summary'); }
  catch (e) { if (String(e.message) === 'locked') return lockedView();
              if (String(e.message) !== 'unauthorised')
                shell('ASVA','', errBox('boot()')); return; }
  go(TAB);
}
function lockedView(){
  document.body.classList.add('noTabs');
  app.innerHTML = '<div class="login fade"><div class="lm">' + MARK + '</div>'
   + '<h1>The ASVA app is an add-on</h1>'
   + '<p>Your plan is Tally Voice. Add the ASVA app for Rs 199 a month + GST to see dues, insights and reports '
   + 'on your phone, and to add salesmen.</p>'
   + '<p>Tally Voice and your reminders keep working.</p>'
   + '<div class="acts"><a class="btn btn-pri" href="https://tryasva.com/pricing" target="_blank" rel="noopener">See the add-on</a>'
   + '<a class="btn btn-wa" href="https://wa.me/919344110272?text=' + encodeURIComponent('Please add the ASVA app to my shop')
   + '" target="_blank" rel="noopener">Ask on WhatsApp</a></div>'
   + '<p><a href="#" onclick="logout();return false">Use another shop</a></p></div>';
}

// ── 1. TODAY ─────────────────────────────────────────────────────────────
function severity(days, paused){
  if (paused) return ['', 'on promise'];
  if (days >= 60) return ['sv2', days + ' days late'];
  if (days >= 15) return ['sv1', days + ' days late'];
  if (days > 0)   return ['', days + ' day' + (days>1?'s':'') + ' late'];
  return ['', 'not due yet'];
}
// Salesmen: their bills wait here for the owner's yes (the page is /admin/team).
async function loadTeam(){
  try { var r = await fetch('/team/api/waiting?token=' + encodeURIComponent(TOKEN));
        S.team = r.ok ? await r.json() : {}; } catch (e) { S.team = {}; }
}
function actCard(){
  var d = S.today || S.sum;
  if (!d) return '';
  if (d.stage === 'pick') {
    return '<div class="act fade"><h3>ASVA is not reminding anybody yet</h3>'
     + '<p>It never chases a customer you have not picked. Start with the ten who '
     + 'owe you the most, for the longest.</p>'
     + '<div style="margin-top:13px"><button class="btn btn-pri" onclick="pickView(10)">'
     + 'Pick my ten</button></div></div>';
  }
  if (d.stage === 'review') {
    return '<div class="act fade"><h3>Your ' + d.stage_on + ' picked customers have had two weeks</h3>'
     + '<p>Open Recovery to see what they paid. If you are happy with it, point ASVA at '
     + 'the next fifty.</p>'
     + '<div style="margin-top:13px;display:flex;gap:9px;flex-wrap:wrap">'
     + '<button class="btn btn-pri" onclick="pickView(50)">Add the next 50</button>'
     + '<button class="btn" onclick="go(\'parties\')">See what they paid</button>'
     + '</div></div>';
  }
  return '';
}
// A unit RATE keeps its paise: a lug at 3.90 less 25% is 2.93, and rounding it
// to "Rs 4 less 25% = Rs 3" makes a correct price look wrong. Totals use inr().
function inrRate(n){
  var v = Math.round((Number(n) || 0) * 100) / 100;
  if (v === Math.round(v)) return inr(v);
  var neg = v < 0, a = Math.abs(v), whole = Math.floor(a);
  var paise = String(Math.round((a - whole) * 100)).padStart(2, '0');
  return (neg ? '-' : '') + inr(whole) + '.' + paise;
}
function inr(n){
  // Indian grouping, done here because the morning brief hands over raw floats.
  var x = Math.round(Number(n) || 0), s = String(Math.abs(x)), out;
  if (s.length <= 3) out = s;
  else { var last3 = s.slice(-3), rest = s.slice(0, -3);
         out = rest.replace(/\B(?=(\d{2})+(?!\d))/g, ',') + ',' + last3; }
  return (x < 0 ? '-' : '') + out;
}
// The day has three faces, chosen by the clock: before the reminder hour, the list to look over; after it, who was
// reminded; from 8 pm, how the day went.
function hourWord(h){ return (h % 12 || 12) + (h < 12 ? ' am' : ' pm'); }
function lateWord(n){ return n > 0 ? n + ' day' + (n > 1 ? 's' : '') + ' late' : 'not late yet'; }
function plural(n, one, many){ return n + ' ' + (n === 1 ? one : many); }
function okToday(){ try { return localStorage.getItem('asva_ok_day') === new Date().toDateString(); } catch (e) { return false; } }
// The time reminders go by themselves; changing it here is all it takes.
function timePick(h){
  var o = ''; for (var i = 9; i <= 19; i++) o += '<option value="' + i + '"' + (i === h ? ' selected' : '') + '>' + hourWord(i) + '</option>';
  return '<select class="tm" aria-label="Time reminders go" onchange="remindTime(this)">' + (h < 9 || h > 19 ? '<option selected>' + hourWord(h) + '</option>' : '') + o + '</select>';
}
async function remindTime(el){
  el.disabled = true;
  try { var r = await post('remind-time', {hour: Number(el.value)}); toast('Reminders will go at ' + hourWord(Number(el.value)) + ' from now on'); if (S.today) S.today.remind_hour = r.hour; }
  catch (e) { toast('Could not save: ' + e.message); }
  if (TAB === 'today' || TAB === 'setup') go(TAB);
}
function planCard(cp){
  var due = cp.items.filter(function(i){ return i.hour > cp.now; }), on = due.filter(function(i){ return !i.held; }), sum = on.reduce(function(t, i){ return t + i.amt; }, 0), at = hourWord(cp.hour), mixed = on.some(function(i){ return i.hour !== cp.hour; });
  return '<div class="plan"><h2>' + (on.length ? 'Remind ' + plural(on.length, 'party', 'parties') + ' for <span class="num">' + rupee(inr(sum)) + '</span>'
      : 'Nobody will be reminded today') + '</h2>'
    + '<p>' + (on.length ? 'Goes by itself at ' + timePick(cp.hour) + ', even if you do nothing. Untick anyone you do not want to remind.' : 'You unticked everyone. Tick a party to remind them.') + '</p></div>'
    + '<div class="rows">' + cp.items.map(function(it, n){
        if (it.hour <= cp.now) return '';
        return '<div class="tk' + (it.held ? ' off' : '') + '"><label><input type="checkbox" aria-label="Remind ' + esc(it.name) + '"' + (it.held ? '' : ' checked')
          + ' onchange="tickParty(' + n + ',this)"></label><button class="tkp" onclick="partyView(' + jq(it.client_id) + ')"><span class="nm"><b>' + esc(it.name) + '</b><small>'
          + (it.held ? 'Not today' + (it.why ? ': ' + esc(it.why) : '') : it.missed ? 'Did not pay by ' + esc(dmy(it.missed)) : lateWord(it.late)) + (it.bills ? ', ' + plural(it.bills, 'bill', 'bills') : '') + (it.hour !== cp.hour ? ', goes at ' + hourWord(it.hour) : '') + '</small></span><span class="amt num">' + rupee(it.amount) + '</span></button>'
          + (it.held && !it.why ? '<button class="qa" onclick="noteView(' + jq(it.client_id) + ',' + jq(it.name) + ',' + jq('skip') + ')">Reason</button>' : '') + '</div>'; }).join('') + '</div>'
    + (on.length ? '<div class="okbar">' + (okToday()
        ? '<div class="okd">' + I.tick + ' Checked. ' + (mixed ? 'They go by themselves' : 'Reminders go at ' + at) + '.</div>'
        : '<button class="btn btn-pri btn-full" onclick="okPlan()">OK, remind ' + (on.length === 1 ? 'this party' : 'these ' + on.length) + (mixed ? '' : ' at ' + at) + '</button>') + '</div>' : '');
}
var HOLDS = Promise.resolve();      // one at a time, in the order tapped
async function tickParty(n, box){
  var it = S.cp.items[n], y = window.scrollY;
  box.disabled = true;
  try { await (HOLDS = HOLDS.catch(function(){}).then(function(){ return post('hold', {client_id: it.client_id, on: !box.checked}); })); it.held = !box.checked;
        toast(it.held ? it.name + ' will not be reminded today' : it.name + ' is back on the list'); }
  catch (e) { toast('Could not save: ' + e.message); }
  if (TAB === 'today') { await renderToday(); window.scrollTo(0, y); }
}
function okPlan(){
  try { localStorage.setItem('asva_ok_day', new Date().toDateString()); } catch (e) {}
  window.scrollTo(0, 0); renderToday();
}
function goneCard(d, cp){
  var n = d.sent_today || 0, held = cp.items.filter(function(i){ return i.held; }).length;
  return '<div class="plan fade"><h2>' + (n ? plural(n, 'reminder', 'reminders') + ' sent today' : 'No reminder has gone out yet today') + '</h2><p>'
    + (n ? '' : cp.items.length - held > 0 ? 'They go one by one through the day from ' + hourWord(cp.hour) + '. ' : 'Nobody was due for one. ')
    + (held ? 'You held back ' + held + '.' : '') + '</p>'
    + ((d.sent_names || []).length ? '<details class="sent"><summary>See who was reminded</summary><ol>' + d.sent_names.map(function(x){
        return '<li>' + esc(x) + '</li>'; }).join('') + '</ol></details>' : '') + '</div>';
}
function dayRows(head, total, rows, none){
  return '<div class="sect">' + head + (total ? '<span class="cnt num">' + total + '</span>' : '') + '</div>'
    + (rows.length ? '<div class="rows">' + rows.map(function(r){
        return '<button class="row"' + (r.client_id ? ' onclick="partyView(' + jq(r.client_id) + ')"' : ' disabled') + '><span class="nm"><b>' + esc(r.name) + '</b>' + (r.after || r.after === 0 ? '<span>' + (r.after ? plural(r.after, 'day', 'days') + ' after a reminder' : 'Same day as a reminder') + '</span>' : '') + '</span>'
          + '<span class="amt num">' + (r.by !== undefined ? (r.by ? 'by ' + esc(dmy(r.by)) : 'no date') : rupee(r.amount)) + '</span></button>'; }).join('') + '</div>'
      : '<div class="none">' + none + '</div>');
}
function eveningCard(d, day){
  return '<div class="plan fade"><h2><span class="num">' + rupee(day.received_total) + '</span> received today</h2><p>'
    + plural(d.sent_today || 0, 'reminder', 'reminders') + ' sent, ' + plural(day.promised.length, 'promise', 'promises') + ' to pay.</p></div>'
    + dayRows('Received', '', day.received, 'No payment entered in Tally today.')
    + (day.promised.length ? dayRows('Promised to pay', '', day.promised, '') : '')
    + ((day.skipped || []).length ? '<div class="sect">Not reminded today<span class="cnt">' + day.skipped.length + '</span></div><div class="rows">' + day.skipped.map(function(x){
        return '<button class="row" onclick="noteView(' + jq(x.client_id) + ',' + jq(x.name) + ',' + jq('skip') + ')"><span class="nm"><b>' + esc(x.name) + '</b><span>'
          + (x.why ? esc(x.why) : 'Add a reason') + '</span></span><span class="chev">\u203a</span></button>'; }).join('') + '</div>' : '')
    + dayRows('Bills made', day.bills_n ? plural(day.bills_n, 'bill', 'bills') + ', ' + rupee(day.bills_total) : '', day.bills, 'No bill made in Tally today.');
}
// Messages are not working on these customers: a call is the next step, one tap away.
function callCard(d){
  var tried = calledList(), all = ((d.calls || {}).items || []).filter(function(x){ return !tried[x.client_id]; }), l = all.slice(0, 5);
  if (!l.length) return '';
  return '<div class="sect">Call these customers<span class="cnt">' + all.length + '</span></div><div class="rows calls">' + l.map(function(x){
    return '<div class="row"><button class="cw" onclick="partyView(' + jq(x.client_id) + ')"><b>' + esc(x.display) + '</b><span>' + rupee(inr(x.amount)) + '. ' + esc(x.text) + '</span></button>'
      + (x.phone ? '<a class="qa qa-pri" href="tel:+91' + esc(x.phone) + '" onclick="callView(' + jq(x.client_id) + ',' + jq(x.display) + ')" aria-label="Call ' + esc(x.display) + '">Call</a>' : '<span class="amt">No number</span>') + '</div>'; }).join('') + '</div>'
    + (all.length > l.length ? '<div class="none">' + (all.length - l.length) + ' more after these.</div>' : '');
}
// Phoned and nothing agreed: off this phone's call list for three days. shortcut: kept on this phone only.
function calledList(){
  var m = {}, out = {}; try { m = JSON.parse(localStorage.getItem('asva_called') || '{}'); } catch (e) {}
  for (var k in m) if (Date.now() - m[k] < 3 * 864e5) out[k] = m[k];
  return out;
}
// What a customer said on a call (the phone's dialler opens over this page), or why they are not reminded today. One tap
// for a day, or any words: ASVA finds the day in them, and keeps everything else as a note.
function noteView(id, name, why){
  if (!CUR || CUR.id !== id) CUR = {id: id, name: name};
  var call = why === 'call', day = function(n){ var d = new Date(); d.setDate(d.getDate() + n); return d.toLocaleDateString('en-CA'); };
  var pick = function(n, t){ return '<button class="btn" onclick="calledDate(' + jq(day(n)) + ',this)">' + t + '</button>'; };
  app.innerHTML = header(call ? 'What did they say?' : 'Why not today?', esc(name), call ? 'partyView(' + jq(id) + ')' : 'go(TAB)') + '<div class="wrap">'
    + '<div class="sect" style="margin-top:0">They will pay</div><div class="acts">' + pick(0, 'Today') + pick(1, 'Tomorrow') + pick(3, 'In 3 days') + pick(7, 'In a week') + '</div>'
    + '<label class="fl" for="why" style="margin-top:20px">Or write it in your own words</label><textarea id="why" rows="3" maxlength="300" placeholder="'
    + (call ? 'He will pay on the 5th after his own payment comes' : 'Wedding in the family, leave him this week') + '"></textarea>'
    + '<button class="btn btn-pri btn-full" style="margin-top:10px" onclick="noteSave(' + jq(why) + ',this)">Save</button>'
    + '<div class="none" style="margin-top:8px">If there is a day in it, reminders wait until that day. Anything else is kept as a note.</div>'
    + '<div class="sect">Or</div><button class="btn btn-full" onclick="paidView(' + jq(id) + ')">' + I.tick + ' They have paid</button>'
    + (call ? '<button class="btn btn-full" style="margin-top:9px" onclick="calledNo()">No answer</button>' : '') + '</div>' + tabs();
  window.scrollTo(0, 0);
}
function callView(id, name){ noteView(id, name, 'call'); }
async function paidView(id){ await partyView(id); payView(); }
async function noteSave(why, btn){
  var t = fval('why'), id = CUR.id, name = CUR.name;
  if (!t) return toast('Write a few words first.');
  var done = busy(btn, 'Saving...');
  try {
    var r = await post('note', {client_id: id, text: t, why: why});
    if (r.kind === 'paid') { toast('Noted. Enter what they paid.'); return paidView(id); }
    toast(r.kind === 'promise' ? name + ' will pay by ' + dmy(r.by) + '. Reminders wait until then.' : 'Note saved');
    await refresh(); if (why === 'call') partyView(id); else go(TAB);
  } catch (e) { toast('Could not save: ' + e.message); done(); }
}
async function calledDate(by, btn){
  if (!by) return toast('Pick a date.');
  var done = busy(btn, 'Saving...'), id = CUR.id, name = CUR.name;
  try { await post('called', {client_id: id, by: by}); toast(name + ' will pay by ' + dmy(by)); await refresh(); go(TAB); }
  catch (e) { toast('Could not save: ' + e.message); done(); }
}
function calledNo(){
  var m = calledList(); m[CUR.id] = Date.now();
  try { localStorage.setItem('asva_called', JSON.stringify(m)); } catch (e) {}
  toast('Reminders carry on. ' + CUR.name + ' is back on the call list in 3 days.'); go(TAB);
}
/*ALERTS*/
function alertsAsk(){
  if (!('PushManager' in window) || !('Notification' in window) || localStorage.getItem('asva_alerts')) return '';
  return '<div class="act fade" style="margin-bottom:16px"><h3>Know without opening the app</h3><p>One alert in the morning with who will be reminded, one at 8 pm with what came in.</p>'
    + '<div style="margin-top:12px;display:flex;gap:9px"><button class="btn btn-pri" onclick="alertsOn(this)">Turn on alerts</button><button class="btn" onclick="alertsNo()">Not now</button></div></div>';
}
async function alertsOn(btn){
  var done = busy(btn, 'Turning on...'), why;
  try { why = await asvaAlerts('/m/sw.js', function(e){ return post('push/on', {endpoint: e}); }); } catch (e) { why = 'Could not turn on: ' + e.message; }
  if (why) { toast(why); return done(); }
  localStorage.setItem('asva_alerts', 'on'); toast('Alerts are on for this phone'); go(TAB);
}
function alertsNo(){ localStorage.setItem('asva_alerts', 'no'); go(TAB); }
async function alertsOff(btn){
  var done = busy(btn, 'Turning off...');
  try { var r = await navigator.serviceWorker.getRegistration('/m/'), s = r && await r.pushManager.getSubscription();
        if (s) { await post('push/off', {endpoint: s.endpoint}); await s.unsubscribe(); }
        localStorage.setItem('asva_alerts', 'no'); toast('Alerts are off for this phone'); go(TAB); }
  catch (e) { toast('Could not turn off: ' + e.message); done(); }
}
async function repliesToggle(on, btn){
  var done = busy(btn, 'Saving...');
  try { await post('payment-replies', {on: on}); S.today.payment_replies = on; toast(on ? 'ASVA will answer payment replies' : 'ASVA will stay silent'); go('setup'); }
  catch (e) { toast('Could not save: ' + e.message); done(); }
}
// What only the owner can settle. One list, each line opens the place to settle it.
function needsYou(d){
  var od = S.orders || {}, team = (S.team || {}).waiting || 0, claims = ((S.inbox || {}).pending || []).length;
  var orders = od.enabled ? (od.orders || []).filter(function(o){ return o.status === 'drafted' || o.status === 'failed'; }).length + (od.questions || []).length : 0;
  var rows = [];
  if (team) rows.push(["go('team')", plural(team, 'thing', 'things') + ' from your salesmen', 'Bills and money waiting for your yes']);
  if (orders) rows.push(["go('bills')", plural(orders, 'order', 'orders') + ' to check', 'From your customers']);
  if (claims) rows.push(["go('parties')", plural(claims, 'party says', 'parties say') + ' they paid', 'Check and save the payment']);
  (d.decisions || []).forEach(function(x){
    rows.push([x.action === 'numbers' ? "setPF('nonum');go('parties')" : (x.client_id ? 'partyView(' + jq(x.client_id).replace(/&quot;/g, '"') + ')' : "go('parties')"), x.display, x.text]); });
  if (!rows.length) return '';
  return '<div class="sect">Needs you<span class="cnt">' + rows.length + '</span></div><div class="rows wrapn">' + rows.map(function(r){
    return '<button class="row" onclick="' + esc(r[0]) + '"><span class="nm"><b>' + esc(r[1]) + '</b><span>' + esc(r[2])
      + '</span></span><span class="chev">&#8250;</span></button>'; }).join('') + '</div>';
}
async function renderToday(){
  if (!S.today || !S.cp) {
    shell(shopName(), shopSub(), skeleton());
    var soft = function(p, empty){ return api(p).catch(function(){ return empty; }); };
    try {
      var got = await Promise.all([api('today'), api('checkpoint'), soft('orders', {}), soft('inbox', {}), loadTeam()]);
      S.today = got[0]; S.cp = got[1]; S.orders = got[2]; S.inbox = got[3];
    } catch (e) { if (String(e.message) !== 'unauthorised' && TAB === 'today') shell(shopName(), shopSub(), errBox('renderToday()')); return; }
  }
  if (S.cp.evening && !S.day) { try { S.day = await api('day'); } catch (e) { S.day = null; } }
  if (TAB !== 'today') return;                 // the owner moved on while it loaded
  var d = S.today, cp = S.cp, act = actCard(), mi = (d.money_in || {}).today || {amount: 0, count: 0};
  var main = cp.evening && S.day ? eveningCard(d, S.day)
    : cp.gone ? goneCard(d, cp)
    : (cp.items || []).length ? planCard(cp)
    : '<div class="plan fade"><h2>' + (!cp.reminders_on ? 'Reminders are off' : cp.open ? 'Nobody to remind today' : 'Today\u2019s list comes at ' + hourWord(cp.list_hour)) + '</h2><p>'
      + (!cp.reminders_on ? 'Turn them on from ASVA on your computer.' : cp.open ? 'No party is due for a reminder.' : 'You can look it over before anything goes out at ' + hourWord(cp.hour) + '.') + '</p></div>';
  var wst = wa().state;
  var link = wst !== 'new' && wst !== 'down' ? '' : '<div class="act fade" style="margin-bottom:16px"><h3>'
    + (wst === 'new' ? 'Link your WhatsApp to start' : 'Your WhatsApp is not connected') + '</h3><p>'
    + (wst === 'new' ? 'Bills and reminders go from your own number. It takes a minute, right here on this phone.'
       : 'Nothing is going out to any customer right now. Link it again from this phone. What is waiting goes out after that.')
    + '</p><div style="margin-top:12px"><button class="btn btn-pri" onclick="waLinkView()">Link WhatsApp</button></div></div>';
  shell(shopName(), shopSub(), installBar() + link + (link || act ? '' : alertsAsk()) + (act ? act + '<div style="height:16px"></div>' : '') + main
    + (cp.evening ? '' : '<button class="line" onclick="go(\'parties\')"><span>Received today</span><b class="num">' + rupee(inr(mi.amount)) + '</b></button>')
    + callCard(d) + needsYou(d));
}
// ── orders (Order Desk) ─────────────────────────────────────────────────
// A customer's typed order becomes one card: their own words, the matched
// items with stock and price, and what they owe. Nothing reaches the customer
// until Confirm. A shop without Order Desk switched on never sees any of this.
function clock(iso){
  var d = new Date(iso); if (isNaN(d)) return '';
  var hm = d.toLocaleTimeString('en-IN', {hour:'numeric', minute:'2-digit'});
  return d.toDateString() === new Date().toDateString() ? hm + ' today'
                                                       : dmy(String(iso).slice(0, 10));
}
function has(v){ return v !== null && v !== undefined && v !== ''; }
// A price is two facts, as on the shop's own invoices: the list rate (same for
// every customer) and this customer's discount (agreed per brand). Tally often
// has no selling price at all, so both usually come from the shop's own past
// bills, and the owner must see where each came from before he says yes.
function onDay(d){ return d ? ' ' + esc(dmy(String(d).slice(0, 10))) : ''; }
function pct(v){ return (+v) + '%'; }
function priceText(l){
  if (!has(l.rate)) return '';
  if (has(l.list_rate) && +l.discount)
    return ' × ' + rupee(inrRate(l.list_rate)) + ' less ' + pct(l.discount) + ' = ' + rupee(inrRate(l.rate));
  return ' × ' + rupee(inrRate(l.rate));
}
function rateWhy(l){
  if (!l.item_name) return '';
  if (!has(l.rate) && l.rate_hint && has(l.rate_hint.rate))
    return '<span style="color:var(--crit)">today\'s rate needed · last billed '
      + rupee(inrRate(l.rate_hint.rate)) + onDay(l.rate_hint.on) + '</span>';
  if (!has(l.rate)) return '<span style="color:var(--crit)">no rate yet · Fix to add one</span>';
  var warn = function(t){ return '<span style="color:var(--warn)">' + t + '</span>'; };
  var p = [];
  if (l.rate_source === 'book')
    p.push(l.rate_stale ? warn('rate last billed' + onDay(l.rate_on) + ' · check it')
                        : '<span>rate as billed' + onDay(l.rate_on) + '</span>');
  else if (l.rate_source === 'list') p.push('<span>your price list</span>');
  else if (l.rate_source === 'owner') p.push('<span>rate you set</span>');
  if (l.their_last && has(l.their_last.rate) && l.rate_source !== 'owner')
    p.push(warn('they paid ' + rupee(inrRate(l.their_last.rate))
                + (l.their_last.on ? ' on' + onDay(l.their_last.on) : '') + ' · rate has changed'));
  if (l.discount_source === 'item')
    p.push('<span>' + (+l.discount ? 'their ' + pct(l.discount) + ' on this item'
                                   : 'no discount for them on this') + '</span>');
  else if (l.discount_source === 'brand')
    p.push('<span>their ' + pct(l.discount) + ' on ' + esc(l.group || 'this brand') + '</span>');
  else if (l.discount_source === 'owner') p.push('<span>discount you set</span>');
  else if (has(l.others_discount) && +l.others_discount)
    p.push(warn('new for them · others get ' + pct(l.others_discount)));
  if (l.scheme)
    p.push('<span>last time ' + (+l.scheme.shipped) + ' sent for ' + (+l.scheme.billed) + ' billed</span>');
  return p.join('');
}
function orderLine(l){
  var unit = l.item_unit || l.unit || '';
  var qty = has(l.qty) ? (+l.qty) + (unit ? ' ' + esc(unit) : '') : 'quantity not given';
  var name = l.item_name ? esc(l.item_name)
    : '<span style="color:var(--crit)">Not matched: ' + esc(l.words || 'no item named') + '</span>';
  // Out of stock is the one thing the owner must not miss before he says yes.
  var asOf = l.stock_as_of ? ' · as of ' + esc(clock(l.stock_as_of)) : '';
  var stock = !has(l.stock) ? ''
    : (+l.stock <= 0 ? '<span style="color:var(--crit);font-weight:600">out of stock' + asOf + '</span>'
                     : '<span>stock ' + esc(+l.stock) + asOf + '</span>');
  // A guess from this customer's own past orders is labelled, never silent.
  var why = l.match === 'usual' ? '<span>what they usually take · Fix to change</span>'
          : l.match === 'repeat' ? '<span>same as their last ' + (l.repeat_of === 'bill' ? 'bill' : 'order') + '</span>'
          : l.match === 'customer' ? '<span>the customer chose this</span>'
          : l.match === 'ai' ? '<span style="color:var(--warn)">ASVA read it this way · check it</span>'
          : l.asked ? '<span>ASVA asked the customer which one</span>' : '';
  return '<div class="oline"><span class="nm"><b>' + name + '</b><span>' + qty
   + priceText(l) + '</span>' + why + rateWhy(l) + stock + '</span>'
   + (l.amount ? '<span class="amt num">' + rupee(l.amount) + '</span>' : '') + '</div>';
}
function orderCard(o){
  var miss = (o.lines || []).filter(function(l){ return !l.item_name; }).length;
  return '<div class="card ocard fade">'
   + '<div class="ohead"><b>' + esc(o.party || 'A customer') + '</b><span>'
   + (o.taken_by ? 'by ' + esc(o.taken_by) + ' · ' : '') + esc(clock(o.at)) + '</span></div>'
   + (o.owes ? '<div class="owes">owes ' + rupee(o.owes)
       + (o.days_late ? ' · ' + o.days_late + ' days late' : '') + '</div>' : '')
   + '<div class="said">said: “' + esc(o.said) + '”</div>'
   + (o.lines || []).map(orderLine).join('')
   + (o.total ? '<div class="otot"><span>Total</span><b class="num">' + rupee(o.total)
       + '</b></div>' : '')
   + (o.status === 'failed' ? '<div class="oerr">Tally did not take it: '
       + esc(o.error || 'no reason given') + '</div>' : '')
   + (o.party === 'Practice order' ? '<div class="ohint">Practice. Nothing is sent to anyone'
       + ' and nothing goes into Tally. What you fix here, ASVA remembers.</div>' : '')
   + (miss ? '<div class="ohint">' + miss + (miss > 1 ? ' items are' : ' item is')
       + ' not matched. Tap Fix to pick ' + (miss > 1 ? 'them' : 'it') + '.</div>' : '')
   + '<div class="ract" style="margin-left:0;margin-top:12px">'
   + '<button class="qa qa-pri" onclick="orderOk(' + jq(o.id) + ',this)">' + I.tick
   + ' Confirm</button>'
   + '<button class="qa" onclick="orderFix(' + jq(o.id) + ')">Fix</button>'
   + (canBill(o) ? '<button class="qa" onclick="orderFix(' + jq(o.id) + ',true)">Make bill</button>' : '')
   + '<button class="qa" onclick="orderNo(' + jq(o.id) + ',this)">Not an order</button>'
   + '</div></div>';
}
// Tally Voice at the counter (the PC's voice agent; ASVA is its connector).
// What was said and what it did, today, newest first. Read-only: the bills are
// in Tally, made and accepted at the counter.
function voiceCard(){
  var v = S.voice || {};
  if (!v.enabled || !(v.turns || []).length) return '';
  var c = v.counts || {};
  var bits = [c.bills ? c.bills + ' bill' + (c.bills > 1 ? 's' : '') + ' saved' : '',
              c.reminders ? c.reminders + ' reminder' + (c.reminders > 1 ? 's' : '') + ' sent' : '',
              c.problems ? c.problems + ' problem' + (c.problems > 1 ? 's' : '') : ''].filter(Boolean);
  var tag = {bill: 'Bill', reminder: 'Reminder', problem: 'Problem', ask: 'Asked', info: ''};
  var rows = v.turns.slice(0, 6).map(function(t){
    var when = t.at ? new Date(t.at).toLocaleTimeString('en-IN', {hour: 'numeric', minute: '2-digit'}) : '';
    var lab = tag[t.what] || '';
    return '<div class="row" style="cursor:default">'
     + '<span class="nm"><b>' + esc(t.heard || '(typed)') + '</b><span>'
     + (lab ? '<span class="pill' + (t.what === 'problem' ? ' pill-crit' : '') + '">' + lab + '</span> ' : '')
     + esc(t.said || '') + '</span></span>'
     + '<span class="amt num" style="font-size:12px;color:var(--muted)">' + esc(when) + '</span></div>'; }).join('');
  return '<div class="sect">At the counter (voice)<span class="cnt">' + (c.turns || v.turns.length)
   + ' today' + (bits.length ? ' \u00b7 ' + bits.join(' \u00b7 ') : '') + '</span></div>'
   + '<div class="rows fade d1">' + rows + '</div>';
}
function orderCards(){
  var od = S.orders || {};
  var all = od.orders || [], unb = od.unbilled || [];
  if (!od.enabled) return '';
  var open = all.filter(function(o){ return o.status === 'drafted' || o.status === 'failed'; });
  var going = all.filter(function(o){ return o.status === 'confirmed' || o.status === 'posting'; });
  return (open.length ? '<div class="sect">New orders<span class="cnt">' + open.length
          + '</span></div>' + open.map(orderCard).join('') : '')
   + (going.length ? '<div class="sect">Going into Tally<span class="cnt">' + going.length
       + '</span></div><div class="rows fade">' + going.map(function(o){
         return '<div class="row" style="cursor:default"><span class="nm"><b>'
          + esc(o.party || 'A customer') + '</b><span>posts when the shop computer is on'
          + '</span></span>' + (o.total ? '<span class="amt num">' + rupee(o.total)
          + '</span>' : '') + '</div>'; }).join('') + '</div>' : '')
   + questionCards(od.questions || []) + unbilledRows(unb)
   + '<div class="rows fade" style="margin-top:14px"><div class="row" onclick="followView()">'
   + '<span class="nm"><b>Who is due to reorder</b><span>Customers who usually order by now'
   + ' and have not</span></span></div></div>';
}
// A customer asked something ASVA has no saved answer for. The owner answers
// once; ticking the box lets ASVA give the same answer next time.
function questionCards(qs){
  if (!qs.length) return '';
  return '<div class="sect">Customers asked<span class="cnt">' + qs.length + '</span></div>'
   + qs.map(function(q, i){
     return '<div class="card ocard fade"><div class="ohead"><b>' + esc(q.party || 'A customer')
      + '</b><span>' + esc(clock(q.at)) + '</span></div>'
      + '<div class="said">asked: “' + esc(q.question) + '”</div>'
      + '<textarea id="qa' + i + '" maxlength="700" aria-label="Your answer"'
      + ' placeholder="Type your answer" style="min-height:72px;margin-top:10px"></textarea>'
      + '<label style="display:flex;gap:8px;align-items:center;margin-top:10px;font-size:.84rem">'
      + '<input type="checkbox" id="qr' + i + '" checked style="width:auto;min-height:0">'
      + 'Use this answer when someone asks the same thing</label>'
      + '<div class="ract" style="margin-left:0;margin-top:12px">'
      + '<button class="qa qa-pri" onclick="qSend(' + jq(q.id) + ',' + i + ',this)">Send</button>'
      + '<button class="qa" onclick="qSkip(' + jq(q.id) + ',this)">No reply needed</button>'
      + '</div></div>'; }).join('');
}
async function qSend(id, i, btn){
  var t = fval('qa' + i), box = document.getElementById('qr' + i);
  if (!t) return toast('Type your answer first.');
  var keep = !!(box && box.checked);
  var done = busy(btn, 'Sending...');
  try { var r = await post('question/answer', {id: id, answer: t, remember: keep});
        if (r.result !== 'sent') { toast('Could not send: '
              + String(r.result).replace('not sent: ', '')); done(); return; }
        toast('Sent to the customer.' + (keep ? ' ASVA will answer this itself next time.' : ''));
        S.orders = null; S.today = null; S.day = null; go('bills'); }
  catch (e) { toast('Could not send: ' + e.message); done(); }
}
async function qSkip(id, btn){
  var done = busy(btn, '...');
  try { await post('question/answer', {id: id, answer: ''});
        toast('Removed. Nothing was sent.'); S.orders = null; S.today = null; S.day = null; go('bills'); }
  catch (e) { toast('Could not save: ' + e.message); done(); }
}
// Sales follow-ups. ASVA sends nothing here: the owner opens his own WhatsApp.
async function followView(){
  document.body.classList.add('noTabs');
  app.innerHTML = header('Due to reorder', 'From your own bills', "go('bills')")
   + '<div class="wrap">' + skeleton() + '</div>';
  var d;
  try { d = await api('followups'); }
  catch (e) { toast('Could not load: ' + e.message); return; }
  var due = d.due || [];
  var rows = due.map(function(p){
    var w = waNum(p.phone);
    return '<div class="row" style="cursor:default"><span class="nm"><b>' + esc(p.name || '')
     + '</b><span>orders about every ' + p.every_days + ' days · last bill ' + p.quiet_days
     + ' days ago</span><span>usual bill ' + rupee(p.usual) + '</span></span>'
     + (w ? '<a class="qa" target="_blank" rel="noopener" aria-label="Message on WhatsApp"'
            + ' href="https://wa.me/' + esc(w) + '">' + I.wa + '</a>' : '') + '</div>'; }).join('');
  app.innerHTML = header('Due to reorder', 'From your own bills', "go('bills')")
   + '<div class="wrap">' + (rows ? '<div class="rows fade">' + rows + '</div>'
       : '<div class="lede">Nobody is overdue</div><div class="leded">Every regular customer'
         + ' has been billed within their usual gap.</div>')
   + '<div class="foot">A customer shows here when the gap since their last bill is well past'
   + ' how often they usually buy. ASVA does not message them. Tap the WhatsApp button to'
   + ' ask them yourself.</div></div>';
}
// Sales to collections: a confirmed order whose bill never came from Tally is
// money nobody will chase. Once the bill arrives it leaves this list by itself.
function unbilledRows(unb){
  if (!unb.length) return '';
  return '<div class="sect">Not billed yet<span class="cnt">' + unb.length + '</span></div>'
   + '<div class="rows fade">' + unb.map(function(u){
     return '<div class="row" style="cursor:default;flex-wrap:wrap"><span class="nm"><b>'
      + esc(u.party || 'A customer') + '</b><span>confirmed ' + esc(dmy(u.confirmed))
      + ', no bill in Tally since</span></span>'
      + (u.total ? '<span class="amt num">' + rupee(u.total) + '</span>' : '')
      + '<div class="ract" style="margin-left:0;margin-top:8px;width:100%">'
      + '<button class="qa" onclick="orderDone(' + jq(u.id) + ',true,this)">Billed</button>'
      + '<button class="qa" onclick="orderDone(' + jq(u.id) + ',false,this)">Cancelled</button>'
      + '</div></div>'; }).join('') + '</div>';
}
async function orderDone(id, billed, btn){
  var done = busy(btn, '...');
  try { await post('order/done', {id: id, billed: billed});
        toast(billed ? 'Marked billed.' : 'Marked cancelled.');
        S.orders = null; S.today = null; S.day = null; go('bills'); }
  catch (e) { toast('Could not save: ' + e.message); done(); }
}
function orderToast(r){
  if (r.practice) return 'Saved. ASVA will match these items on its own next time.';
  var where = r.status === 'confirmed' ? 'It goes into Tally when the shop computer is on.'
                                       : 'Kept as an order slip.';
  var told = r.reply === 'sent' ? ' The customer has been told.'
    : r.reply === 'no number' ? ' They have no WhatsApp number, so they were not told.'
    : r.reply ? ' Could not tell the customer: ' + String(r.reply).replace(/^not sent: /, '') + '.'
    : '';
  return 'Confirmed. ' + where + told;
}
async function orderOk(id, btn){
  var done = busy(btn, 'Confirming...');
  try { var r = await post('order/confirm', {id: id});
        toast(orderToast(r)); S.orders = null; S.today = null; S.day = null; go('bills'); }
  catch (e) { toast('Could not confirm: ' + e.message); done(); }
}
async function orderNo(id, btn){
  var done = busy(btn, '...');
  try { await post('order/reject', {id: id}); toast('Removed. Nothing was sent to them.');
        S.orders = null; S.today = null; S.day = null; go('bills'); }
  catch (e) { toast('Could not remove: ' + e.message); done(); }
}

// The Fix page: pick the right item, change a quantity or a rate. Every item
// picked here is remembered as this shop's word for it.
var FIX = null, FIXT = null;
// A bill from the phone needs a real customer and the shop computer writing
// to Tally; a practice order never becomes a bill.
function canBill(o){
  return !!((S.orders || {}).tally_write && o.client_id && o.party !== 'Practice order');
}
function orderFix(id, asBill){
  var o = ((S.orders || {}).orders || []).filter(function(x){ return x.id === id; })[0];
  if (!o) return;
  FIX = {id: id, order: o, bill: !!asBill, charges: null, lines: (o.lines || []).map(function(l){
    // The rate box holds the LIST rate; the discount box this customer's %.
    var lr = has(l.list_rate) ? Number(l.list_rate) : (has(l.rate) ? Number(l.rate) : null);
    var d = has(l.discount) ? Number(l.discount) : null;
    return {words: l.words, item_id: l.item_id || null, item_name: l.item_name || '',
            qty: l.qty, rate: lr, rate0: lr, disc: d, disc0: d, hint: l.rate_hint || null,
            gst: has(l.gst_rate) ? Number(l.gst_rate) : null, candidates: l.candidates || []}; })};
  document.body.classList.add('noTabs');
  app.innerHTML = header(FIX.bill ? 'Make bill' : 'Fix this order', esc(o.party || ''), "go('bills')")
   + '<div class="wrap"><div class="said" style="margin:0 0 12px">They said: “'
   + esc(o.said) + '”</div>' + FIX.lines.map(fixLine).join('')
   + (FIX.bill
      ? '<div class="card fade" id="billbox" style="margin-bottom:12px"><div class="fl">Working out the bill...</div></div>'
        + '<button class="btn btn-pri btn-full" id="billgo" disabled onclick="billSend(this)">Send bill to Tally</button>'
        + '<div class="foot">It goes into Tally from the shop computer, and the customer gets the bill '
        + 'from there like any other. Nothing is sent from here.</div>'
      : '<button class="btn btn-pri btn-full" onclick="fixSave(this)">Confirm this order</button>'
        + '<div class="foot">Every item you pick here is remembered. The next time a customer '
        + 'writes it the same way, ASVA matches it on its own.</div>')
   + '</div>';
  if (FIX.bill) billPreview();
}
// GST rates a line can carry: 3 for gold and silver, 0.25 rough diamonds.
var GST = [0, 0.25, 3, 5, 12, 18, 28, 40];
function gstPick(i){
  var g = FIX.lines[i].gst;
  return '<label class="fl" for="fg' + i + '" style="margin-top:12px">GST</label>'
   + '<select id="fg' + i + '" onchange="FIX.lines[' + i + '].gstOwner=true;billSoon()">'
   + '<option value="">Pick the rate</option>'
   + GST.map(function(r){ return '<option value="' + r + '"' + (g === r ? ' selected' : '') + '>' + r + '%</option>'; }).join('')
   + '</select>';
}
function fixLine(l, i){
  var picks = (l.candidates || []).map(function(c){ return pickBtn(i, c); }).join('');
  return '<div class="card fade" style="margin-bottom:12px">'
   + '<div class="fl">Line ' + (i + 1) + ': “' + esc(l.words || '') + '”</div>'
   + '<div class="fitem" id="fx' + i + '">' + (l.item_name ? '<b>' + esc(l.item_name) + '</b>'
       : '<span style="color:var(--crit)">No item picked yet</span>') + '</div>'
   + (picks ? '<div class="fl" style="margin-top:12px">Did they mean</div>'
       + '<div class="ract" style="margin:6px 0 0;flex-wrap:wrap">' + picks + '</div>' : '')
   + '<label class="fl" for="fs' + i + '" style="margin-top:12px">Find another item</label>'
   + '<input id="fs' + i + '" placeholder="Type part of the name" autocomplete="off"'
   + ' oninput="fixFind(' + i + ',this.value)">'
   + '<div id="fr' + i + '" class="ract" style="margin:8px 0 0;flex-wrap:wrap"></div>'
   + '<div class="fgrid" style="margin-top:12px">'
   + '<div><label class="fl" for="fq' + i + '">Quantity</label><input id="fq' + i
   + '" type="number" inputmode="decimal" min="0" step="any" value="' + esc(has(l.qty) ? l.qty : '') + '"></div>'
   + '<div class="f2"><div><label class="fl" for="fp' + i + '">Rate, &#8377;</label><input id="fp' + i
   + '" type="number" inputmode="decimal" min="0" step="any" value="' + esc(has(l.rate) ? l.rate : '')
   + (l.hint && has(l.hint.rate) ? '" placeholder="today\'s rate (last ' + esc(inrRate(l.hint.rate)) + ')' : '')
   + '" oninput="fixNet(' + i + ')"></div>'
   + '<div><label class="fl" for="fd' + i + '">Discount, %</label><input id="fd' + i
   + '" type="number" inputmode="decimal" min="0" max="100" step="any" value="' + esc(has(l.disc) ? l.disc : '')
   + '" oninput="fixNet(' + i + ')"></div></div>'
   + '</div><div class="fnet" id="fn' + i + '">' + netText(l.rate, l.disc) + '</div>'
   + (FIX && FIX.bill ? gstPick(i) : '') + '</div>';
}
function netText(rate, disc){
  if (!has(rate) || rate === '') return '';
  var n = Number(rate) * (100 - Number(disc || 0)) / 100;
  return (+disc ? 'Price after discount: ' : 'Price: ') + rupee(inrRate(n));
}
function fixNet(i){
  var el = document.getElementById('fn' + i);
  if (el) el.innerHTML = netText(fval('fp' + i), fval('fd' + i));
  billSoon();
}
function pickBtn(i, c){
  return '<button class="qa" onclick="fixPick(' + i + ',' + jq(c.id) + ',' + jq(c.name) + ','
   + (has(c.list_rate) ? Number(c.list_rate) : (has(c.rate) ? Number(c.rate) : 'null')) + ','
   + (has(c.discount) ? Number(c.discount) : 'null') + ')">' + esc(c.name) + '</button>';
}
function fixPick(i, id, name, rate, disc){
  var swapped = FIX.lines[i].item_id !== id;
  FIX.lines[i].item_id = id; FIX.lines[i].item_name = name;
  var el = document.getElementById('fx' + i); if (el) el.innerHTML = '<b>' + esc(name) + '</b>';
  var rp = document.getElementById('fp' + i), dp = document.getElementById('fd' + i);
  // A different item never keeps the old item's rate or discount: show the new
  // item's own (blank if none) and treat them as untouched, so the server
  // prices it from this customer's history if the boxes are left alone.
  if (swapped) {
    if (rp) rp.value = rate !== null && rate !== undefined ? rate : '';
    if (dp) dp.value = disc !== null && disc !== undefined ? disc : '';
    FIX.lines[i].rate0 = rp && rp.value !== '' ? Number(rp.value) : null;
    FIX.lines[i].disc0 = dp && dp.value !== '' ? Number(dp.value) : null;
    fixNet(i);
  }
  var res = document.getElementById('fr' + i); if (res) res.innerHTML = '';
}
function fixFind(i, q){
  clearTimeout(FIXT);
  FIXT = setTimeout(async function(){
    var box = document.getElementById('fr' + i); if (!box) return;
    if (String(q).trim().length < 2) { box.innerHTML = ''; return; }
    try { var r = await api('items?q=' + encodeURIComponent(q)
                            + (FIX.order.client_id ? '&party=' + encodeURIComponent(FIX.order.client_id) : ''));
          box.innerHTML = (r.items || []).slice(0, 8).map(function(c){ return pickBtn(i, c); }).join('')
            || '<span style="font-size:.8rem;color:var(--muted)">No item has that in its name.</span>'; }
    catch (e) { box.innerHTML = ''; }
  }, 250);
}
// The Fix page as edits for the server: {edits}, or {err} for the owner.
function fixEdits(){
  var edits = [];
  for (var i = 0; i < FIX.lines.length; i++) {
    var q = fval('fq' + i), p = fval('fp' + i), dv = fval('fd' + i), g = fval('fg' + i);
    if (q !== '' && !(parseFloat(q) > 0)) return {err: 'Line ' + (i + 1) + ': the quantity must be more than 0.'};
    if (p !== '' && !(parseFloat(p) >= 0)) return {err: 'Line ' + (i + 1) + ': the rate cannot be negative.'};
    if (dv !== '' && !(parseFloat(dv) >= 0 && parseFloat(dv) <= 100))
      return {err: 'Line ' + (i + 1) + ': the discount must be between 0 and 100.'};
    // Only what the owner actually changed is sent as his: an untouched box
    // keeps where its number came from (their last bill, their brand discount).
    var same = function(v, v0){ return v !== null && v0 !== null && Math.abs(v - v0) < 0.005; };
    var r0 = FIX.lines[i].rate0, rate = p === '' ? null : parseFloat(p);
    var d0 = FIX.lines[i].disc0, disc = dv === '' ? null : parseFloat(dv);
    edits.push({item_id: FIX.lines[i].item_id, qty: q === '' ? null : parseFloat(q),
                rate: same(rate, r0) ? null : rate,
                discount: (same(disc, d0) || (disc === null)) ? null : disc,
                gst_rate: (FIX.lines[i].gstOwner && g !== '') ? parseFloat(g) : null});
  }
  return {edits: edits};
}
async function fixSave(btn){
  var fe = fixEdits(); if (fe.err) return toast(fe.err);
  var edits = fe.edits;
  var done = busy(btn, 'Confirming...');
  try { var r = await post('order/confirm', {id: FIX.id, lines: edits});
        toast(orderToast(r)); FIX = null; S.orders = null; S.today = null; S.day = null; go('bills'); }
  catch (e) { toast('Could not confirm: ' + e.message); done(); }
}

// The bill box under a Make bill page: what Tally will get, worked out on the
// server from the shop's own invoices, refreshed as the owner edits.
var BILLT = null;
function billSoon(){ if (!FIX || !FIX.bill) return; clearTimeout(BILLT); BILLT = setTimeout(billPreview, 400); }
function billCharges(){
  if (!FIX.charges) return null;
  var out = {};
  FIX.charges.forEach(function(c, j){
    var el = document.getElementById('fc' + j);
    out[c.ledger] = el ? (el.value === '' ? 0 : parseFloat(el.value)) : c.amount; });
  return out;
}
async function billPreview(){
  var box = document.getElementById('billbox'), go = document.getElementById('billgo');
  if (!box || !FIX) return;
  var fe = fixEdits();
  if (fe.err) { box.innerHTML = '<div class="oerr">' + esc(fe.err) + '</div>'; if (go) go.disabled = true; return; }
  var b, sent = billCharges();
  try { b = await post('bill/preview', {id: FIX.id, lines: fe.edits, charges: sent}); }
  catch (e) { box.innerHTML = '<div class="oerr">Could not work out the bill: ' + esc(e.message) + '</div>';
              if (go) go.disabled = true; return; }
  FIX.lastBill = b;
  // The charges the server suggested the first time become the owner's boxes;
  // after that his boxes are what is sent, including any he cleared to 0.
  if (!FIX.charges) FIX.charges = (b.charges || []).map(function(c){ return {ledger: c.ledger, amount: c.amount}; });
  else FIX.charges.forEach(function(c){ if (sent && sent[c.ledger] !== undefined) c.amount = sent[c.ledger]; });
  (b.lines || []).forEach(function(l, i){
    var sel = document.getElementById('fg' + i);
    if (sel && !FIX.lines[i].gstOwner) { FIX.lines[i].gst = has(l.gst_rate) ? Number(l.gst_rate) : null;
                                          sel.value = has(l.gst_rate) ? String(l.gst_rate) : ''; }
  });
  var row = function(k, v){ return '<div class="otot" style="margin-top:6px"><span>' + k
    + '</span><b class="num">' + v + '</b></div>'; };
  box.innerHTML = '<div class="fl">The bill</div>'
   + row('Items', rupee(inrRate(b.taxable)))
   + (b.taxes || []).map(function(t){ return row(esc(t.ledger), rupee(inrRate(t.amount))); }).join('')
   + FIX.charges.map(function(c, j){
       return '<label class="fl" for="fc' + j + '" style="margin-top:10px">' + esc(c.ledger) + ', &#8377;</label>'
         + '<input id="fc' + j + '" type="number" inputmode="decimal" min="0" step="any" value="'
         + esc(c.amount) + '" oninput="billSoon()">'; }).join('')
   + (b.round ? row(esc(b.round.ledger), rupee(inrRate(b.round.amount))) : '')
   + '<div class="otot" style="margin-top:10px"><span>Total</span><b class="num">' + rupee(inrRate(b.total)) + '</b></div>'
   + '<div class="fnet">' + (b.mode === 'igst' ? 'IGST: they are out of state on your past bills.'
                                               : 'CGST and SGST, as on your past bills to them.') + '</div>'
   + (b.problem ? '<div class="oerr">' + esc(b.problem) + '</div>' : '');
  if (go) go.disabled = !b.ok;
}
async function billSend(btn){
  var fe = fixEdits(); if (fe.err) return toast(fe.err);
  var b = FIX.lastBill; if (!b || !b.ok) return toast((b && b.problem) || 'The bill is not ready yet.');
  var ch = {}; (b.charges || []).forEach(function(c){ ch[c.ledger] = c.amount; });
  var done = busy(btn, 'Sending...');
  try { await post('order/confirm', {id: FIX.id, lines: fe.edits, as_bill: true, charges: ch});
        toast('Bill of ' + rupee(inrRate(b.total)) + ' is going into Tally.');
        FIX = null; S.orders = null; S.today = null; S.day = null; go('bills'); }
  catch (e) { toast('Could not send the bill: ' + e.message); done(); }
}
function quickBillView(){
  document.body.classList.add('noTabs');
  app.innerHTML = header('New bill', esc(CUR.name || ''), 'partyView(' + jq(CUR.id) + ')')
   + '<div class="wrap"><label class="fl" for="qbt">What are they buying? One item a line.</label>'
   + '<textarea id="qbt" rows="6" placeholder="20 box finolex 2.5&#10;16 ptks 400 mm tie closure"></textarea>'
   + '<button class="btn btn-pri btn-full" style="margin-top:12px" onclick="quickBill(this)">Price it</button>'
   + '<div class="foot">Priced the way you bill them: your rate and their discount, from your own '
   + 'bills. You check everything before it goes to Tally.</div></div>';
}
async function quickBill(btn){
  var t = fval('qbt'); if (!t.trim()) return toast('Type the items first.');
  var done = busy(btn, 'Pricing...');
  try { var r = await post('quickbill', {party: CUR.id, text: t});
        S.orders = await api('orders'); orderFix(r.id, true); }
  catch (e) { toast(e.message); done(); }
}

// ── 2. RECOVERY: who owes, how late, and what they said ──────────────────
var PQ = '', PF = 'all', PSORT = 'overdue', PPAGE = 0, PER = 25;
var LATE = [['Not late yet', 0, 0, 'b0'], ['Up to 30 days late', 1, 30, 'b1'], ['1 to 3 months late', 31, 90, 'b2'], ['Over 3 months late', 91, 1e9, 'b3']];
async function renderParties(){
  if (!S.today || !S.money || !S.inbox || !S.sum) {
    shell(shopName(), shopSub(), skeleton());
    try {
      var got = await Promise.all([S.today || api('today'), S.money || api('money'), S.inbox || api('inbox').catch(function(){ return {}; }), S.sum || api('summary')]);
      S.today = got[0]; S.money = got[1]; S.inbox = got[2]; S.sum = got[3];
    } catch (e) { if (String(e.message) !== 'unauthorised' && TAB === 'parties') shell(shopName(), shopSub(), errBox('renderParties()')); return; }
  }
  if (TAB !== 'parties') return;
  var d = S.today, m = S.money, k = {}, out = d.outstanding || {}, total = +out.total || 0;
  ((d.dso || {}).buckets || []).forEach(function(b){ k[b.key] = +b.amount || 0; });
  var part = [k.current || 0, k.d1_30 || 0, (k.d31_60 || 0) + (k.d61_90 || 0), k.d90p || 0];
  var bar = total > 0 ? '<div class="mbar" aria-hidden="true">' + LATE.map(function(l, i){
      return part[i] > 0 ? '<i class="' + l[3] + '" style="flex-grow:' + (part[i] / total).toFixed(4) + '"></i>' : ''; }).join('') + '</div>'
    + '<div class="mkey">' + LATE.map(function(l, i){
      return '<button aria-pressed="' + (PF === 'late' + i) + '" onclick="setPF(' + jq(PF === 'late' + i ? 'all' : 'late' + i) + ')"><i class="' + l[3] + '"></i><span>'
        + l[0] + '</span><b class="num">' + rupee(inr(part[i])) + '</b></button>'; }).join('') + '</div>' : '';
  var claims = (S.inbox || {}).pending || [], sigs = (S.inbox || {}).signals || [];
  var said = claims.length ? '<div class="sect">Says they paid<span class="cnt">' + claims.length + '</span></div><div class="rows">' + claims.map(function(c){
      return '<div class="row" style="cursor:default;display:block"><div style="display:flex;align-items:center;gap:12px"><span class="nm"><b>'
       + esc(c.party_display || c.name || 'A customer') + '</b><span>' + esc(c.note || c.raw_text || 'said they have paid') + '</span></span><span class="amt num">'
       + (c.amount ? rupee(inr(c.amount)) : 'no amount') + '</span></div><div class="ract" style="margin-left:0">'
       + '<button class="qa qa-pri" onclick="claimOk(' + jq(c.id) + ',this)">Yes, save in Tally</button>'
       + '<button class="qa" onclick="claimNo(' + jq(c.id) + ',this)">Not a payment</button></div></div>'; }).join('') + '</div>' : '';
  var tapped = sigs.length ? '<div class="sect">Opened your pay page, no payment yet<span class="cnt">' + sigs.length + '</span></div><div class="rows">' + sigs.map(function(g){
      return '<div class="row" style="cursor:default"><span class="nm"><b>' + esc(g.party_display || g.name || 'A customer') + '</b>'
       + (g.amount ? '<span>for ' + rupee(inr(g.amount)) + '</span>' : '') + '</span><button class="qa" onclick="sigGone(' + jq(g.id) + ',this)">Clear</button></div>'; }).join('') + '</div>' : '';
  var chip = [['all', 'All'], ['promise', 'Promised or on hold'], ['off', 'Reminders off'], ['nonum', 'Number not working']];
  shell(shopName(), shopSub(),
    '<div class="owe fade"><div class="ot num">' + rupee(inr(total)) + '</div><div class="os">to collect from ' + plural(out.party_count || 0, 'party', 'parties') + '</div>' + bar
    + '<div class="duo2"><div><span>Received in ' + esc(m.recovered_month || 'this month') + '</span><b class="num">' + rupee(m.recovered_this_month) + '</b></div>'
    + '<div><span>Expected in ' + m.coming_days + ' days</span><b class="num">' + rupee(m.coming_total) + '</b></div></div></div>'
    + (m.after_reminder_n ? '<div class="won fade"><b class="num">' + rupee(m.after_reminder) + '</b><span>came within a week of a reminder in ' + esc(m.recovered_month || 'this month') + ', from '
        + plural(m.after_reminder_n, 'customer', 'customers') + '.' + (m.after_followup && m.after_followup !== '0' ? ' <b class="num">' + rupee(m.after_followup) + '</b> of it only after a second reminder.' : '')
        + (m.after_days || m.after_days === 0 ? ' They usually pay ' + (m.after_days ? 'about ' + plural(m.after_days, 'day', 'days') + ' after it.' : 'the same day.') : '') + '</span></div>' : '')
    + said + tapped
    + '<div class="sect" id="plh">' + (PF.slice(0, 4) === 'late' ? LATE[+PF.slice(4)][0] : 'Parties') + '</div>'
    + '<div class="find"><input id="q" placeholder="Search a party" aria-label="Search a party" autocomplete="off" value="' + esc(PQ) + '">'
    + '<select id="srt" aria-label="Order"><option value="overdue">Most late</option><option value="amount">Biggest</option><option value="name">A to Z</option></select></div>'
    + '<div class="chips" id="pchips">' + chip.map(function(c){
        return '<button class="chip' + (PF === c[0] ? ' on' : '') + '" aria-pressed="' + (PF === c[0]) + '" onclick="setPF(' + jq(c[0]) + ')">' + c[1] + '</button>'; }).join('') + '</div>'
    + '<div id="plist"></div><div id="ppage"></div>'
    + '<button class="btn btn-full" style="margin-top:14px" onclick="newPartyView()">' + I.plus + ' Add a party</button>');
  var q = document.getElementById('q');
  q.oninput = function(){ PQ = q.value; PPAGE = 0; paintParties(); };
  var sr = document.getElementById('srt'); sr.value = PSORT;
  sr.onchange = function(){ PSORT = sr.value; PPAGE = 0; paintParties(); };
  paintParties();
}
async function setPF(f){
  PF = f; PPAGE = 0;
  if (TAB !== 'parties') return;
  await renderParties();
  var h = document.getElementById('plh'); if (h) h.scrollIntoView({block: 'start'});
}

// A party who is not in Tally yet: a cash customer, a new buyer, somebody the
// owner just agreed terms with standing in the shop. It was desktop-only, and
// the owner is never at the desktop when it happens.
function newPartyView(){
  document.body.classList.add('noTabs');
  app.innerHTML = header('Add a party', '', "go('parties')")
   + '<div class="wrap"><div class="card fade"><div class="fgrid">'
   + '<div><label class="fl" for="npname">Party name</label>'
   + '<input id="npname" placeholder="As you would write it in Tally"></div>'
   + '<div><label class="fl" for="npnum">Their WhatsApp number</label>'
   + '<input id="npnum" type="tel" inputmode="numeric" placeholder="9876543210"></div>'
   + '<div><label class="fl" for="npcd">Days to pay</label>'
   + '<input id="npcd" type="number" inputmode="numeric" value="30" min="0" max="365">'
   + '</div></div>'
   + '<div style="margin-top:16px"><button class="btn btn-pri btn-full" id="npsave"'
   + ' onclick="newPartySave(this)">Add this party</button></div></div>'
   + '<div class="foot">ASVA will not chase them until you switch their reminders '
   + 'on. Bills you add to them work straight away.</div></div>';
  var f = document.getElementById('npname'); if (f) f.focus();
}
async function newPartySave(btn){
  var nm = fval('npname');
  if (!nm) return toast('Enter the party name.');
  var num = digits(fval('npnum'));
  if (num && num.length < 10) return toast('That number is too short.');
  var cd = parseInt(fval('npcd'), 10);
  var done = busy(btn, 'Adding...');
  try {
    var r = await post('party', {name: nm, whatsapp_number: num,
                                 credit_days: (cd >= 0 && cd <= 365) ? cd : 30});
    toast('Added ' + nm);
    await refresh();
    if (r && r.client_id) { TAB = 'parties'; partyView(r.client_id); }
    else go('parties');
  } catch (e) { toast('Could not add: ' + e.message); done(); }
}
function partyPool(){
  var all = S.sum.chase || [];
  if (PF.slice(0, 4) === 'late') { var l = LATE[+PF.slice(4)];
    return all.filter(function(p){ return p.overdue_days >= l[1] && p.overdue_days <= l[2]; }); }
  if (PF === 'promise') return all.filter(function(p){ return p.paused; });
  if (PF === 'off')     return all.filter(function(p){ return !p.reminders_on; });
  if (PF === 'nonum')   return all.filter(function(p){ return !p.whatsapp || p.number_bad; });
  return all;
}
function paintParties(){
  var term = PQ.trim().toLowerCase();
  var rows = partyPool().filter(function(p){
    return !term || String(p.name).toLowerCase().indexOf(term) >= 0; });
  if (PSORT === 'amount')    rows = rows.slice().sort(function(a,b){ return b.amt - a.amt; });
  else if (PSORT === 'name') rows = rows.slice().sort(function(a,b){
    return String(a.name).localeCompare(String(b.name)); });
  var total = rows.length, start = PPAGE * PER;
  if (start >= total) { PPAGE = 0; start = 0; }
  var page = rows.slice(start, start + PER);
  var el = document.getElementById('plist');
  if (!total) {
    el.innerHTML = emptyBox(term ? I.find : I.tick,
      term ? 'No party matches that' : 'Nothing here',
      term ? 'Try part of the name.' : 'This list is empty right now.');
    document.getElementById('ppage').innerHTML = ''; return;
  }
  el.innerHTML = '<div class="rows">' + page.map(function(p){
    var sv = severity(p.overdue_days, p.paused);
    // severity() already answers "on promise" when paused, so ask it for the
    // lateness instead and add the state once, not twice.
    var late = severity(p.overdue_days, false)[1];
    var tag = p.paused ? holdWords(p.hold).tag + ', ' + late
            : (p.reminders_on === false ? late + ', reminders off' : late);
    if (p.number_bad) tag += ', number not working';
    return '<button class="row ' + (p.paused ? '' : sv[0]) + '" onclick="partyView(' + jq(p.id) + ')">'
     + '<span class="stripe"></span>'
     + '<span class="nm"><b>' + esc(p.name) + '</b><span>' + esc(tag) + '</span></span>'
     + '<span class="amt num">' + rupee(p.outstanding) + '</span>'
     + '<span class="chev">&#8250;</span></button>'; }).join('') + '</div>';
  var pg = document.getElementById('ppage');
  pg.innerHTML = total > PER
    ? '<div class="pager"><button class="btn" ' + (PPAGE===0?'disabled':'')
      + ' onclick="pstep(-1)">Back</button><span class="pinfo num" style="margin:0">'
      + (start+1) + '-' + (start+page.length) + ' of ' + total + '</span>'
      + '<button class="btn" ' + (start+PER>=total?'disabled':'') + ' onclick="pstep(1)">Next</button></div>'
    : '<div class="pinfo num">' + total + ' part' + (total===1?'y':'ies') + '</div>';
}
function pstep(n){ PPAGE += n; paintParties(); window.scrollTo(0,0); }

// ── 3. PARTY (full page) ─────────────────────────────────────────────────
var CUR = null;
async function partyView(id){
  document.body.classList.remove('noTabs');
  app.innerHTML = header('Loading', '', 'go(\'' + TAB + '\')')
   + '<div class="wrap">' + skeleton() + '</div>' + tabs();
  var d;
  try { d = await api('party?id=' + encodeURIComponent(id)); }
  catch (e) { if (String(e.message) !== 'unauthorised')
      app.innerHTML = header('ASVA','', 'go(\''+TAB+'\')')
        + '<div class="wrap">' + errBox('partyView(' + jq(id) + ')') + '</div>' + tabs();
    return; }
  CUR = d; CUR.id = CUR.id || id;
  if (!S.orders) { try { S.orders = await api('orders'); } catch (e) { S.orders = {}; } }
  paintParty();
}
// One bill of a party: number, date and amount. Tapping it opens what was on it.
function billRow(b, word){
  return '<details class="bd" ontoggle="billItems(this,' + jq(b.id) + ')"><summary><span class="nm"><b>' + esc(b.invoice) + '</b><small>'
    + (b.date ? esc(dmy(b.date)) + ', ' : '') + word + '</small></span><span class="amt num">' + rupee(b.amount) + '</span></summary><div class="bi">Loading items</div></details>';
}
async function billItems(el, id){
  var box = el.querySelector('.bi');
  if (!el.open || el.dataset.got) return;
  el.dataset.got = '1';
  try {
    var d = await api('bill-items?id=' + encodeURIComponent(id));
    var li = function(a, small, amt){ return '<li><span>' + esc(a) + (small ? '<small>' + esc(small) + '</small>' : '') + '</span>' + (amt ? '<b class="num">' + rupee(amt) + '</b>' : '') + '</li>'; };
    box.innerHTML = d.items.length ? '<ul class="bl">' + d.items.map(function(x){ return li(x.item, x.how, x.amount); }).join('')
        + d.charges.map(function(x){ return li(x.name, '', x.amount); }).join('') + '<li class="tot"><span>Bill total</span><b class="num">' + rupee(d.total) + '</b></li>'
        + (d.paid ? li('Already paid', '', d.paid) : '') + '</ul>'
      : 'The items of this bill have not come from Tally.' + (d.paid ? ' ' + rupee(d.paid) + ' of ' + rupee(d.total) + ' is already paid.' : '');
  } catch (e) { delete el.dataset.got; box.textContent = 'Could not load the items. Close and open the bill to try again.'; }
}
function paintParty(){
  var d = CUR;
  var w = waNum(d.whatsapp), t = telNum(d.whatsapp);
  var head = '<div class="big fade"><div class="l">To collect</div>'
   + '<div class="v num">' + rupee(d.outstanding) + '</div><div class="s">'
   + (d.open_bills.length ? d.open_bills.length + ' unpaid bill'
        + (d.open_bills.length>1?'s':'') : 'no unpaid bills')
   + ' · <span class="pill ' + (d.reminders_on && !d.promise ? 'pill-on' : 'pill-off') + '">'
   + (d.promise ? 'on hold' : (d.reminders_on ? 'reminders on' : 'reminders off'))
   + '</span></div></div>';

  var reach = w
    ? '<a class="btn btn-wa" href="https://wa.me/' + esc(w) + '" target="_blank" rel="noopener">'
      + I.wa + ' WhatsApp</a>' + (t ? '<a class="btn" href="tel:'+esc(t)+'">'+I.call+' Call</a>' : '')
    : (t ? '<a class="btn btn-wa" href="tel:'+esc(t)+'">' + I.call + ' Call</a>'
         : '<button class="btn btn-pri btn-full" onclick="numberView()">Add a WhatsApp number</button>');
  // No "Remind now" while they are on hold: a reminder to someone who has just
  // promised, paid or questioned a bill is the nagging ASVA exists to prevent.
  // The hold card's own button is the way back to chasing.
  var actions = '<div class="acts fade d1" style="margin-top:12px">' + reach
   + (w && !d.promise ? '<button class="btn" onclick="doRemind(this)">' + I.bell
       + ' Remind now</button>' : '')
   + ((S.orders || {}).tally_write ? '<button class="btn" onclick="quickBillView()">' + I.plus
       + ' New bill</button>' : '')
   + '</div>';

  var promise = '';
  if (d.promise) {
    var hw = holdWords(d.promise.kind, d.promise.promise_date, d.promise.hold_until);
    promise = '<div class="card fade d1" style="margin-top:12px;border-color:'
     + 'color-mix(in srgb,var(--warn) 32%,transparent)">'
     + '<b>' + esc(hw.head) + '</b>'
     + (d.promise.said ? '<div class="msg" style="border:0;padding:8px 0 0">&ldquo;'
         + esc(d.promise.said) + '&rdquo;</div>' : '')
     + (d.promise.kind === 'dispute'
         ? '<div style="color:var(--muted);font-size:.84rem;margin-top:8px;line-height:1.5">'
           + 'Sort the bill out with them. ASVA sends them nothing until then.</div>' : '')
     + '<div style="margin-top:11px"><button class="btn btn-full" onclick="doRelease(this)">'
     + esc(hw.btn) + '</button></div></div>';
  }

  // How this party pays: the chat's SCORE, plus their pay day from Tally.
  var rc = d.record || {};
  var record = (rc.label || rc.pays)
    ? '<div class="sect">How they pay</div><div class="card fade d1">'
      + (rc.label ? '<b style="display:block;padding-bottom:10px"><span class="gd" style="background:' + esc(rc.color || 'var(--muted)')
          + '"></span>' + esc(rc.label) + '</b>' : '')
      + (rc.pays ? '<div class="msg"' + (rc.label ? '' : ' style="border-top:0"')
          + '>Usually pays: <b>' + esc(rc.pays) + '</b><span>' + esc(rc.pays_basis)
          + ', from Tally</span></div>' : '')
      + (rc.reasons || []).map(function(r){
          return '<div class="msg">' + esc(r) + '</div>'; }).join('')
      + '</div>'
    : '';

  // Nobody answers messages for three weeks: say so first, with the one button that helps.
  var st = d.story || {facts: [], events: []};
  var alarm = st.alert ? '<div class="alarm fade" role="alert"><b>Not responding</b><p>' + esc(st.alert) + '</p>'
    + (t ? '<a class="btn btn-full" href="tel:' + esc(t) + '" onclick="callView(' + jq(d.id) + ',' + jq(d.name) + ')">' + I.call + ' Call ' + esc(d.name) + '</a>'
         : '<button class="btn btn-full" onclick="numberView()">Add their number</button>') + '</div>' : '';
  var ev = function(e){ return '<li' + (e.tone ? ' class="' + e.tone + '"' : '') + '><span>' + esc(e.what) + '<small>' + esc(dmy(e.day)) + '</small></span>' + (e.note ? '<b>' + esc(e.note) + '</b>' : '') + '</li>'; };
  var story = st.facts.length || st.events.length ? '<div class="sect">Follow-ups and promises</div><div class="card story fade d1">'
    + st.facts.map(function(f){ return '<p>' + esc(f) + '</p>'; }).join('')
    + '<ul class="bl">' + st.events.slice(0, 4).map(ev).join('') + '</ul>'
    + (st.events.length > 4 ? '<details class="bd"><summary><span class="nm"><b>' + plural(st.events.length - 4, 'earlier step', 'earlier steps') + '</b></span></summary><ul class="bl">'
        + st.events.slice(4).map(ev).join('') + '</ul></details>' : '') + '</div>' : '';

  var sched = (d.schedule && d.schedule.label)
    ? '<div class="card fade d1" style="margin-top:12px;display:flex;'
      + 'align-items:center;gap:12px"><div style="flex:1;min-width:0">'
      + '<div style="font-size:.88rem;color:var(--muted)">Next reminder</div>'
      + '<div style="font-weight:650;margin-top:3px">' + esc(String(d.schedule.label).replace(' (overdue)', ''))
      + '</div></div>'
      + (d.reminders_on ? '' : '<span class="pill pill-off">paused</span>')
      + '</div>'
    : '';
  var settled = (d.settled_bills && d.settled_bills.length)
    ? '<div class="sect">Settled bills<span class="cnt">' + d.settled_count
      + '</span></div><div class="card fade d2">' + d.settled_bills.map(function(b){
          return billRow(b, 'Paid'); }).join('') + '</div>'
    : '';
  var bills = d.open_bills.length
    ? '<div class="card fade d2">' + d.open_bills.map(function(b){
        return billRow(b, lateWord(b.overdue_days)); }).join('')
      + '</div>'
    : '';
  var replies = (d.recent && d.recent.length)
    ? '<div class="sect">What they said</div><div class="card fade d2">'
      + d.recent.map(function(m){
          return '<div class="msg">&ldquo;' + esc(m.text) + '&rdquo;'
           + (m.when ? '<span>' + esc(dmy(m.when)) + '</span>' : '') + '</div>'; }).join('')
      + '</div>'
    : '';

  var settings = '<div class="sect">This party</div><div class="rows fade d2">'
   + srow('Reminders', d.reminders_on ? 'Sent by themselves on their days'
                                      : 'Nothing is sent to this party',
          '<button class="sw ' + (d.reminders_on ? 'on' : '') + '" role="switch"'
          + ' aria-checked="' + (d.reminders_on ? 'true' : 'false')
          + '" aria-label="Reminders" onclick="toggleRem(this)"></button>')
   + srow('Days to pay', (d.credit_days || 30) + ' days to pay after a bill',
          '<button class="btn" style="min-height:40px;padding:9px 13px" onclick="termsView()">Change</button>')
   + srow('WhatsApp number', d.whatsapp ? esc(prettyPhone(d.whatsapp)) : 'none saved, so ASVA cannot reach them',
          '<button class="btn" style="min-height:40px;padding:9px 13px" onclick="numberView()">'
          + (d.whatsapp ? 'Change' : 'Add') + '</button>')
   + srow('E-mail', d.email ? esc(d.email) : 'none saved, so no e-mail reminders',
          '<button class="btn" style="min-height:40px;padding:9px 13px" onclick="emailView()">'
          + (d.email ? 'Change' : 'Add') + '</button>')
   + srow('Your list', d.excluded ? 'Removed. No reminders, not counted in what you are owed.' : 'Remove a party you never want to chase',
          '<button class="btn" style="min-height:40px;padding:9px 13px" onclick="toggleExcl(this)">' + (d.excluded ? 'Put back' : 'Remove') + '</button>')
   + '</div>';

  var book = '<div class="sect">Add to this party</div>'
   + '<button class="btn btn-pri btn-full fade d2" onclick="payView()">' + I.tick
   + ' Payment received</button>'
   + '<button class="btn btn-full fade d2" style="margin-top:9px" onclick="billView()">'
   + I.plus + ' Add a bill</button>'
   + (d.whatsapp
       ? '<button class="btn btn-full fade d2" style="margin-top:9px"'
         + ' onclick="letterView()">Send formal reminder</button>' : '');

  app.innerHTML = header(d.name, d.whatsapp ? prettyPhone(d.whatsapp) : 'no number saved',
                         'go(\'' + TAB + '\')')
   + '<div class="wrap">' + alarm + head + actions + promise
   + (bills ? '<div class="sect">Unpaid bills</div>' + bills : '')
   + story + sched + replies + record + settled + book + settings + '</div>' + tabs();
}
function srow(title, sub, control){
  return '<div class="srow"><div class="sl"><b>' + esc(title) + '</b><span>' + sub
   + '</span></div>' + control + '</div>';
}

// ── party actions ────────────────────────────────────────────────────────
async function doRemind(btn){
  var done = busy(btn, 'Sending...');
  try { await post('remind', {party: CUR.name}); toast('Reminder queued for ' + CUR.name); }
  catch (e) { toast('Could not send: ' + e.message); }
  done();
}
async function doRelease(btn){
  var done = busy(btn, 'Working...');
  try { await post('release', {client_id: CUR.id}); toast('Back in the chase list');
        await refresh(); partyView(CUR.id); }
  catch (e) { toast('Could not do that: ' + e.message); done(); }
}
async function toggleRem(el){
  var next = !el.classList.contains('on');
  el.classList.toggle('on', next); el.setAttribute('aria-checked', next ? 'true' : 'false');
  try { await post('reminders', {client_id: CUR.id, on: next});
        CUR.reminders_on = next;
        toast(next ? 'ASVA will chase ' + CUR.name : CUR.name + ' will not be chased');
        refresh(); }
  catch (e) { el.classList.toggle('on', !next); toast('Could not save: ' + e.message); }
}
async function toggleExcl(btn){
  var next = !CUR.excluded, done = busy(btn, '...');
  try { await post('exclude', {client_id: CUR.id, on: next});
        CUR.excluded = next; toast(next ? 'Removed from your list' : 'Back on your list');
        await refresh(); paintParty(); }
  catch (e) { toast('Could not save: ' + e.message); done(); }
}

// ── small forms, as their own page (never a dialog) ──────────────────────
function formPage(title, sub, fields, submitLabel, onsubmit){
  document.body.classList.add('noTabs');
  app.innerHTML = header(title, sub, 'paintParty()')
   + '<div class="wrap"><div class="card fade"><div class="fgrid">' + fields + '</div>'
   + '<div style="margin-top:16px"><button class="btn btn-pri btn-full" id="fsub">'
   + esc(submitLabel) + '</button></div></div>'
   + '<div class="foot">This changes only ' + esc(CUR ? CUR.name : 'this party') + '.</div></div>';
  document.getElementById('fsub').onclick = function(){ onsubmit(this); };
  var first = app.querySelector('input'); if (first) first.focus();
}
function fval(id){ var e = document.getElementById(id); return e ? e.value.trim() : ''; }

async function payView(){
  var acc = []; try { acc = (await api('deposit-to')).accounts || []; } catch (e) {}
  formPage('Payment received', CUR.name,
    '<div><label class="fl" for="amt">How much came in</label>'
    + '<input id="amt" type="number" inputmode="decimal" min="1" placeholder="25000"></div>'
    + (acc.length > 1 ? '<div><label class="fl" for="pacc">Where it came</label><select id="pacc">' + acc.map(function(a){ return '<option>' + esc(a) + '</option>'; }).join('') + '</select></div>' : '')
    + '<div><label class="fl" for="pdate">When</label>'
    + '<input id="pdate" type="date" value="' + today() + '"></div>',
    'Save this payment', async function(btn){
      var amt = parseFloat(fval('amt'));
      if (!(amt > 0)) return toast('Enter the amount that came in.');
      var done = busy(btn, 'Saving...');
      try { var r = await post('record-payment',
              {client_id: CUR.id, amount: amt, payment_date: fval('pdate') || null, account: fval('pacc') || acc[0] || null});
            toast(r.applied ? 'Payment saved' : r.confirmed ? 'Saved. Your shop computer will enter it in Tally.' : 'Saved in Bills. Confirm it there to send it to Tally.');
            await refresh(); partyView(CUR.id); }
      catch (e) { toast('Could not save: ' + e.message); done(); }
    });
}
function billView(){
  formPage('Add a bill', CUR.name,
    '<div><label class="fl" for="bamt">Bill amount</label>'
    + '<input id="bamt" type="number" inputmode="decimal" min="1" placeholder="e.g. 18500"></div>'
    + '<div><label class="fl" for="binv">Bill number (optional)</label>'
    + '<input id="binv" placeholder="e.g. 1042"></div>'
    + '<div><label class="fl" for="bdate">Bill date</label>'
    + '<input id="bdate" type="date" value="' + today() + '"></div>',
    'Add this bill', async function(btn){
      var amt = parseFloat(fval('bamt'));
      if (!(amt > 0)) return toast('Enter the bill amount.');
      var done = busy(btn, 'Adding...');
      try { await post('bill', {client_id: CUR.id, amount: amt,
              invoice_number: fval('binv'), invoice_date: fval('bdate') || null});
            toast('Bill added'); await refresh(); partyView(CUR.id); }
      catch (e) { toast('Could not add: ' + e.message); done(); }
    });
}
function termsView(){
  formPage('Days to pay', CUR.name,
    '<div><label class="fl" for="cd">Days this party gets to pay</label>'
    + '<input id="cd" type="number" inputmode="numeric" min="0" max="365" value="'
    + esc(CUR.credit_days || 30) + '"></div>',
    'Save', async function(btn){
      var dys = parseInt(fval('cd'), 10);
      if (!(dys >= 0 && dys <= 365)) return toast('Enter a number between 0 and 365.');
      var done = busy(btn, 'Saving...');
      try { await post('terms', {client_id: CUR.id, days: dys});
            toast('Days to pay saved'); await refresh(); partyView(CUR.id); }
      catch (e) { toast('Could not save: ' + e.message); done(); }
    });
}
function numberView(){
  formPage('WhatsApp number', CUR.name,
    '<div><label class="fl" for="num">Their 10 digit mobile</label>'
    + '<input id="num" type="tel" inputmode="numeric" placeholder="9876543210" value="'
    + esc(String(CUR.whatsapp || '').slice(-10)) + '"></div>',
    'Save number', async function(btn){
      var n = digits(fval('num'));
      if (n.length < 10) return toast('Enter the 10 digit mobile number.');
      var done = busy(btn, 'Saving...');
      try { await post('number', {client_id: CUR.id, number: n});
            toast('Number saved'); await refresh(); partyView(CUR.id); }
      catch (e) { toast('Could not save: ' + e.message); done(); }
    });
}
function emailView(){
  formPage('E-mail', CUR.name,
    '<div><label class="fl" for="em">Their e-mail address</label>'
    + '<input id="em" type="email" inputmode="email" autocapitalize="off" placeholder="name@example.com" value="'
    + esc(CUR.email || '') + '"></div>',
    'Save e-mail', async function(btn){
      var done = busy(btn, 'Saving...');
      try { await post('email', {client_id: CUR.id, email: fval('em').trim()});
            toast('E-mail saved'); await refresh(); partyView(CUR.id); }
      catch (e) { toast('Could not save: ' + e.message); done(); }
    });
}
function today(){
  var d = new Date(Date.now() + 5.5*3600*1000);
  return d.toISOString().slice(0,10);
}

// The formal reminder. Two screens on purpose: the owner reads the exact words
// first and sends on a second, separate tap. Escalation is never one gesture.
async function letterView(){
  document.body.classList.add('noTabs');
  app.innerHTML = header('Formal reminder', CUR.name, 'paintParty()')
   + '<div class="wrap">' + skeleton() + '</div>';
  var r;
  try { r = await post('letter', {client_id: CUR.id}); }
  catch (e) { toast('Could not build it: ' + e.message); return paintParty(); }
  var body = r.text || r.message || r.body || '';
  if (r.ok === false || !body) {
    app.innerHTML = header('Formal reminder', CUR.name, 'paintParty()')
     + '<div class="wrap">' + emptyBox(I.find, 'Nothing to send',
        r.detail || 'This party has no overdue bill that needs a formal letter.')
     + '</div>';
    return;
  }
  app.innerHTML = header('Formal reminder', CUR.name, 'paintParty()')
   + '<div class="wrap">'
   + '<div class="leded" style="margin-bottom:12px">This is exactly what '
   + esc(CUR.name) + ' will receive. Read it before you send it.</div>'
   + '<div class="card fade"><div class="letter">' + esc(body) + '</div></div>'
   + '<div style="margin-top:14px"><button class="btn btn-pri btn-full" id="lsend"'
   // Not "Send this to <party name>": a long trade name wraps the button to
   // two lines, and a two-line button is the clearest sign of a page nobody
   // opened on a phone.
   + ' onclick="letterSend(this)">Send this letter</button></div>'
   + '<div class="foot">ASVA will not send a letter on its own. This one goes '
   + 'only because you tapped send.</div></div>';
}
async function letterSend(btn){
  var done = busy(btn, 'Sending...');
  try { await post('letter/send', {client_id: CUR.id});
        toast('Letter sent to ' + CUR.name); partyView(CUR.id); }
  catch (e) { toast('Could not send: ' + e.message); done(); }
}

// ── 4. MONEY ─────────────────────────────────────────────────────────────
// ── 4. BILLS: a new bill, by hand, by photo or by a salesman, and today's ─
async function renderBills(){
  if (!S.orders || !S.day || !S.team) {
    shell(shopName(), shopSub(), skeleton());
    var soft = function(p, empty){ return api(p).catch(function(){ return empty; }); };
    var got = await Promise.all([S.today || soft('today', null), soft('orders', {}), soft('day', {bills: [], bills_n: 0, received: [], promised: []}), soft('voice', {}), loadTeam()]);
    S.today = got[0]; S.orders = got[1]; S.day = got[2]; S.voice = got[3];
  }
  if (TAB !== 'bills') return;
  var team = (S.team || {}).waiting || 0, day = S.day;
  shell(shopName(), shopSub(),
    '<div class="two fade"><button onclick="newBillView()">' + I.plus + '<b>New bill</b><span>Pick a party, type the items</span></button>'
    + '<button onclick="photoPick()">' + I.cam + '<b>Photo of a bill</b><span>ASVA reads it, you check it</span></button></div>'
    + '<input type="file" id="pbfile" accept="image/*" style="display:none" onchange="photoRead(this)">'
    + (team ? '<div class="sect">From your salesmen</div><div class="rows"><button class="row" onclick="go(\'team\')"><span class="nm"><b>' + team
        + ' waiting for your yes</b><span>Nothing goes into Tally before that</span></span><span class="chev">&#8250;</span></button></div>' : '')
    + orderCards()
    + dayRows('Bills made today', day.bills_n ? plural(day.bills_n, 'bill', 'bills') + ', ' + rupee(day.bills_total) : '', day.bills, 'No bill made in Tally today.')
    + voiceCard());
}
async function allNames(){
  if (!S.names) S.names = (await api('names')).parties || [];
  return S.names;
}
async function newBillView(){
  document.body.classList.add('noTabs');
  app.innerHTML = header('New bill', 'Who is it for?', "go('bills')") + '<div class="wrap"><div class="find"><input id="nbq" placeholder="Search a party" aria-label="Search a party" autocomplete="off"></div><div id="nbl">'
    + skeleton() + '</div></div>';
  try { await allNames(); } catch (e) { var l = document.getElementById('nbl'); if (l) l.innerHTML = errBox('newBillView()'); return; }
  var q = document.getElementById('nbq'); if (!q) return;
  var draw = function(){
    var t = q.value.trim().toLowerCase(), hit = S.names.filter(function(p){ return !t || p.name.toLowerCase().indexOf(t) >= 0; });
    document.getElementById('nbl').innerHTML = hit.length ? '<div class="rows">' + hit.slice(0, 60).map(function(p){
        return '<button class="row" onclick="billFor(' + jq(p.id) + ',' + jq(p.name) + ')"><span class="nm"><b>' + esc(p.name) + '</b></span><span class="chev">&#8250;</span></button>'; }).join('')
      + '</div>' + (hit.length > 60 ? '<div class="pinfo">Type a few letters to see the rest.</div>' : '') : emptyBox(I.find, 'No party by that name', 'Try part of the name.');
  };
  q.oninput = draw; draw(); q.focus();
}
// Items need the shop's item list and Tally writing; without them it is a bill amount.
async function billFor(id, name, items){
  CUR = {id: id, name: name};
  if (!S.orders) { try { S.orders = await api('orders'); } catch (e) { S.orders = {}; } }
  if (!S.orders.tally_write) return billView();
  quickBillView();
  if (items) document.getElementById('qbt').value = items;
}

// ── 3. SALESMEN: the team page, inside the app ───────────────────────────
function renderTeam(){
  shell(shopName(), shopSub(), '');
  document.querySelector('.wrap').outerHTML = '<iframe class="teamf" title="Your salesmen" src="/admin/team?app=1&tab=1&token=' + encodeURIComponent(TOKEN) + '"></iframe>';
}

// ── the voice button ─────────────────────────────────────────────────────
// It opens things and fills them in. It never sends, saves or deletes: the button on the screen it opens does that.
var REC = null;
var NOTNAME = /^(ka|ke|ki|ko|se|the|a|an|of|for|to|me|mera|mere|meri|please|batao|bata|dikhao|dikha|kholo|khol|open|show|go|jao|banao|bana|bnao|karo|kar|do|dena|make|create|new|naya|nayi|and|aur|hai|is|what|whats|how|much|kitna|kitni|kitne|bhejo|bhej|send|remind|reminder|yaad|dilao|call|screen|page|party|parties|wala|wale)$/;
var DUEWORD = /^(baki|baaki|balance|bal|hisab|hisaab|khata|account|due|dues|owe|owes|outstanding|udhaar|udhar|paisa|paise|money|payment|ledger)$/;
var BILLWORD = /^(bill|bills|bil|invoice|voucher|parchi)$/;
var COMMON = /^(traders?|trading|electricals?|electronics|hardware|stores?|store|enterprises?|agency|agencies|company|co|brothers|bros|sons|and|house|lights?|lighting|sanitary|paints?|tiles?|mart|center|centre|shop|industries|corporation|pvt|ltd)$/;
function sound(w){
  return w.replace(/ph/g, 'f').replace(/w/g, 'v').replace(/z/g, 'j').replace(/x/g, 'ks').replace(/q|ck|c(?!h)/g, 'k').replace(/([bcdgjkpstr])h/g, '$1').replace(/ee|y/g, 'i').replace(/oo/g, 'u')
    .replace(/(.)\1+/g, '$1').replace(/(.)a$/, '$1');
}
function near(a, b){                                       // the same word as it sounds, or one letter out in a long one
  a = sound(a); b = sound(b);
  if (a === b) return 1;
  if (Math.min(a.length, b.length) < 5 || Math.abs(a.length - b.length) > 1) return 0;
  var i = 0, j = 0, miss = 0;
  while (i < a.length && j < b.length) {
    if (a[i] === b[j]) { i++; j++; continue; }
    if (++miss > 1) return 0;
    if (a.length > b.length) i++; else if (b.length > a.length) j++; else { i++; j++; }
  }
  return miss + (a.length - i) + (b.length - j) > 1 ? 0 : .8;
}
function findParty(words, names){
  var best = 0, hits = [];
  names.forEach(function(p){
    var own = false, score = 0;
    String(p.name).toLowerCase().split(/[^a-z0-9]+/).filter(Boolean).forEach(function(t){
      var s = 0; words.forEach(function(w){ s = Math.max(s, near(w, t)); });
      if (!s) return;
      if (COMMON.test(t)) score += .3 * s; else { score += s; own = true; }
    });
    if (!own) return;
    if (score > best + .01) { best = score; hits = [p]; } else if (score > best - .01) hits.push(p);
  });
  return hits;
}
function voicePlan(text, names){
  var words = String(text).toLowerCase().replace(/[^a-z0-9.\s]/g, ' ').split(/\s+/).filter(Boolean);
  var at = -1; words.forEach(function(w, i){ if (at < 0 && BILLWORD.test(w)) at = i; });
  var before = at >= 0 && words.slice(0, at).some(function(w){ return !NOTNAME.test(w) && !DUEWORD.test(w); });
  var after = at >= 0 ? words.slice(at + 1).filter(function(w, i, all){ return !(NOTNAME.test(w) && all.slice(0, i).every(function(x){ return NOTNAME.test(x); })); }) : [];
  var said = (at >= 0 ? (before ? words.slice(0, at) : after) : words).filter(function(w){ return !NOTNAME.test(w) && !DUEWORD.test(w) && !BILLWORD.test(w) && !/^[\d.]+$/.test(w); });
  var hits = findParty(said, names);
  if (at >= 0) return hits.length ? {open: 'bill', hits: hits, items: before ? after.join(' ') : ''} : said.length && before ? {open: 'none'} : {open: 'bills'};
  if (hits.length) return {open: 'party', hits: hits};
  var has = function(re){ return words.some(function(w){ return re.test(w); }); };
  if (has(/^(salesman|salesmen|salesperson|salesmans|team|staff)$/)) return {open: 'team'};
  if (has(/^(setting|settings|setup)$/)) return {open: 'setup'};
  if (has(/^(photo|foto)$/)) return {open: 'bills'};
  if (has(/^(recovery|recover|vasooli|vasuli|collection|late|overdue|parties|party|promised?)$/) || (!said.length && has(DUEWORD))) return {open: 'parties'};
  if (has(/^(today|aaj|aj|list|subah|morning|summary|home|reminders?)$/)) return {open: 'today'};
  return {open: 'none'};
}
function voiceOpen(){
  var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  var dl = document.getElementById('vdl');
  if (!dl) { dl = document.createElement('dialog'); dl.id = 'vdl'; dl.setAttribute('aria-label', 'Speak to ASVA'); document.body.appendChild(dl);
             dl.addEventListener('close', function(){ if (REC) { REC.onresult = REC.onend = REC.onerror = null; REC.abort(); REC = null; } }); }
  dl.innerHTML = '<form onsubmit="voiceSay(document.getElementById(\'vtx\').value);return false"><div class="vst" id="vst" role="status">' + (SR ? 'Listening' : 'Type what you want') + '</div>'
    + '<input id="vtx" autocomplete="off" aria-label="What you want" placeholder="Gupta ka bill 2 ceiling fan">'
    + '<div id="vhit"></div><div class="vex">' + ['Sharma ka balance', 'Gupta ka bill 2 ceiling fan', 'Aaj ki list'].map(function(x){ return '<span>' + x + '</span>'; }).join('') + '</div>'
    + '<div class="acts"><button type="button" class="btn" onclick="document.getElementById(\'vdl\').close()">Close</button><button class="btn btn-pri">Open</button></div></form>';
  dl.showModal();
  allNames().catch(function(){});
  if (!SR) return;
  REC = new SR(); REC.lang = 'en-IN'; REC.interimResults = true;
  var vs = document.getElementById('vst'), heard = '';
  vs.classList.add('on');
  REC.onresult = function(e){
    heard = Array.prototype.map.call(e.results, function(r){ return r[0].transcript; }).join(' ');
    var t = document.getElementById('vtx'); if (t) t.value = heard; };
  REC.onerror = function(e){ vs.textContent = e.error === 'not-allowed' ? 'Allow the microphone for ASVA, or type here' : 'I did not hear that. Type it here'; };
  REC.onend = function(){ REC = null; vs.classList.remove('on'); if (heard) voiceSay(heard); else if (vs.textContent === 'Listening') vs.textContent = 'I did not hear that. Type it here'; };
  try { REC.start(); } catch (e) { REC = null; vs.classList.remove('on'); vs.textContent = 'Type what you want'; }
}
async function voiceSay(text){
  var vs = document.getElementById('vst'), box = document.getElementById('vhit');
  if (!text.trim()) return;
  try { await allNames(); } catch (e) { vs.textContent = 'Could not reach ASVA. Check your internet.'; return; }
  var p = voicePlan(text, S.names);
  if (p.open === 'none') { vs.textContent = 'I did not find that party or screen. Change the words and press Open'; box.innerHTML = ''; return; }
  if (!p.hits) { document.getElementById('vdl').close(); return go(p.open); }
  if (p.hits.length === 1) return voiceGo(p.open, p.hits[0].id, p.hits[0].name, p.items);
  vs.textContent = 'Which one?';
  box.innerHTML = '<div class="rows">' + p.hits.slice(0, 6).map(function(h){
    return '<button type="button" class="row" onclick="voiceGo(' + [p.open, h.id, h.name, p.items || ''].map(jq).join(',') + ')"><span class="nm"><b>' + esc(h.name) + '</b></span></button>'; }).join('') + '</div>';
}
function voiceGo(open, id, name, items){
  document.getElementById('vdl').close();
  if (open === 'bill') { TAB = 'bills'; return billFor(id, name, items); }
  TAB = 'parties'; partyView(id);
}

async function claimOk(id, btn){
  var done = busy(btn, 'Booking...');
  try { await post('pending/confirm', {id: id});
        toast('Approved. It posts when the shop computer is on.');
        S.inbox = null; await refresh(); go('parties'); }
  catch (e) { toast('Could not book: ' + e.message); done(); }
}
async function sigGone(id, btn){
  var done = busy(btn, '...');
  try { await post('signal/dismiss', {id: id}); toast('Cleared');
        S.inbox = null; go('parties'); }
  catch (e) { toast('Could not clear: ' + e.message); done(); }
}
async function claimNo(id, btn){
  var done = busy(btn, '...');
  try { await post('pending/cancel', {id: id});
        toast('Cleared'); S.inbox = null; go('parties'); }
  catch (e) { toast('Could not clear: ' + e.message); done(); }
}

// ── a bill from a photo ─────────────────────────────────────────────────
// The camera is on the phone, so this is the one thing the chat did that the
// phone has the better claim to.
function photoPick(){ document.getElementById('pbfile').click(); }
function photoRead(inp){
  var f = inp.files && inp.files[0];
  inp.value = '';
  if (!f) return;
  if (f.size > 6 * 1024 * 1024) return toast('That photo is too large. Try again.');
  toast('Reading the photo...');
  var fr = new FileReader();
  fr.onload = async function(){
    var b64 = String(fr.result).split(',')[1] || '';
    try {
      var r = await post('photo-bill', {image_b64: b64, image_type: f.type || 'image/jpeg'});
      if (!r.ok) return toast(r.detail || 'Could not read that photo.');
      photoForm(r.read || {});
    } catch (e) { toast('Could not read it: ' + e.message); }
  };
  fr.onerror = function(){ toast('Could not open that photo.'); };
  fr.readAsDataURL(f);
}
function photoForm(rd){
  document.body.classList.add('noTabs');
  app.innerHTML = header('Bill from a photo', 'check it before saving',
                         "go('bills')")
   + '<div class="wrap"><div class="leded" style="margin-bottom:12px">'
   + 'ASVA read this from the photo. Fix anything it got wrong.</div>'
   + '<div class="card fade"><div class="fgrid">'
   + '<div><label class="fl" for="pbname">Party</label><input id="pbname" value="'
   + esc(rd.party_name || '') + '" placeholder="Party name"></div>'
   + '<div><label class="fl" for="pbamt">Amount</label><input id="pbamt" type="number"'
   + ' inputmode="decimal" value="' + esc(rd.amount == null ? '' : rd.amount) + '"></div>'
   // The bill goes to this number for a new party, so the owner sees it.
   + '<div><label class="fl" for="pbph">Their WhatsApp number</label><input id="pbph" type="tel"'
   + ' inputmode="numeric" placeholder="leave empty to not send it" value="'
   + esc(String(rd.phone || '').slice(-10)) + '"></div>'
   + '<div><label class="fl" for="pbno">Bill number</label><input id="pbno" value="'
   + esc(rd.bill_number || '') + '"></div>'
   + '<div><label class="fl" for="pbdate">Bill date</label><input id="pbdate" type="date"'
   + ' value="' + esc(rd.bill_date || today()) + '"></div></div>'
   + '<div style="margin-top:16px"><button class="btn btn-pri btn-full" id="pbsave"'
   + ' onclick="photoSave(this)">Save this bill</button></div></div>'
   + '<div class="foot">Saving creates the bill and sends it: to the number already saved '
   + 'for this party, or else to the number above.</div></div>';
}
async function photoSave(btn){
  var nm = fval('pbname'), amt = parseFloat(fval('pbamt')), ph = digits(fval('pbph'));
  if (!nm) return toast('Enter the party name.');
  if (!(amt > 0)) return toast('Enter the bill amount.');
  if (ph && ph.length < 10) return toast('Enter the 10 digit mobile number.');
  var done = busy(btn, 'Saving...');
  try { await post('photo-bill/save', {party_name: nm, amount: amt, phone: ph,
          bill_number: fval('pbno'), bill_date: fval('pbdate') || null});
        toast('Bill saved'); await refresh(); go('bills'); }
  catch (e) { toast('Could not save: ' + e.message); done(); }
}

async function releaseFrom(cid, btn){
  var done = busy(btn, '...');
  try { await post('release', {client_id: cid}); toast('Back in the chase list');
        await refresh(); go('parties'); }
  catch (e) { toast('Could not do that: ' + e.message); done(); }
}

// ── 5. SETUP ─────────────────────────────────────────────────────────────
function wa(){ return (S.today && S.today.wa) || {state:'unknown'}; }
function waTag(){
  var st = wa().state;
  return st === 'up' ? 'connected' : (st === 'down' ? 'not connected' : st === 'new' ? 'not linked' : 'unknown');
}
function waPill(){
  var st = wa().state;
  return st === 'up' ? 'pill-on' : (st === 'down' ? 'pill-crit' : 'pill-off');
}
function waWord(){
  var st = wa().state;
  if (st === 'up') return 'reminders can go out right now';
  if (st === 'down') return 'not linked, so nothing can go out. Link it from this phone';
  if (st === 'new') return 'link it once, and bills and reminders go from your own number';
  return 'ASVA has not checked recently';
}
async function renderSetup(){
  // Any action clears the brief, and without it the WhatsApp row said
  // "unknown" on a phone that had checked a minute ago.
  if (!S.today) { try { S.today = await api('today'); } catch (e) {} }
  if (!S.orders) { try { S.orders = await api('orders'); } catch (e) { S.orders = {}; } }
  if (TAB !== 'setup') return;              // the owner moved on while it loaded
  var od = S.orders || {};
  var orderRows = od.enabled
    ? '<div class="sect">Orders</div><div class="rows fade d1">'
      + ((od.confirmed || 0) < (od.setup_orders || 20)
         ? srow('Teach ASVA your items', (od.confirmed || 0) + ' of ' + (od.setup_orders || 20)
                + ' orders confirmed. Paste old orders, or a whole chat with a customer,'
                + ' then fix what ASVA got wrong. Nothing is sent to anyone.',
                '<button class="btn" style="min-height:40px;padding:9px 13px"'
                + ' onclick="practiceView()">Add orders</button>')
         : '')
      + srow('Your items', inr(od.items || 0) + ' items ASVA can match orders to. '
             + (od.tally_write ? 'Confirmed orders go into Tally.'
                               : 'Confirmed orders are kept as order slips.'),
             '<button class="btn" style="min-height:40px;padding:9px 13px"'
             + ' onclick="itemsPick()">Upload list</button>')
      + srow('Answer customers', od.auto_reply
             ? 'On. ASVA asks a customer which item they mean, tells them where their order'
               + ' is, and answers from your saved answers. Anything else comes to you.'
             : 'Off. ASVA never replies to your customers on its own.',
             '<button class="btn" style="min-height:40px;padding:9px 13px" onclick="deskToggle('
             + (od.auto_reply ? 'false' : 'true') + ',this)">'
             + (od.auto_reply ? 'Turn off' : 'Turn on') + '</button>')
      + srow('Your saved answers', 'Address, timings, delivery and more. ASVA only ever sends'
             + ' what you wrote here.',
             '<button class="btn" style="min-height:40px;padding:9px 13px"'
             + ' onclick="kbView()">Edit</button>')
      + srow('Order replies this month', inr(od.replies_month || 0) + ' of '
             + inr(od.replies_included || 1000) + ' included. After that, each one uses'
             + ' a message from your plan.', '')
      + '</div><input type="file" id="itfile" accept=".csv,text/csv"'
      + ' style="display:none" onchange="itemsRead(this)">'
      + '<div class="hint" style="margin-top:9px;color:var(--muted);font-size:.8rem;'
      + 'line-height:1.5">Items from Tally arrive on their own. From any other software, '
      + 'save the item report as a CSV file with a column called Item or Name. Rate and '
      + 'Stock columns are used when they are there.</div>'
    : '';
  var d = S.today || S.sum;
  // the brief calls it reminders_on_count, the summary calls it reminders_on
  var onN = (d.reminders_on_count !== undefined) ? d.reminders_on_count
          : (d.reminders_on || 0);
  var pickRow = srow('Who gets reminders',
    onN + ' of your parties are being reminded'
    + (d.stage === 'pick' ? '. Nobody yet, so nothing is going out.' : ''),
    '<button class="btn" style="min-height:40px;padding:9px 13px" onclick="pickView(10)">'
    + (d.stage === 'pick' ? 'Pick' : 'Add more') + '</button>');
  shell(shopName(), shopSub(),
    '<div class="lede">Settings</div>'
    + '<div class="leded">Whether ASVA is working, and everything to set it up. '
    + 'To change batches, UPI or letters, message the ASVA team below.</div>'
    + '<div class="sect">Is it working</div><div class="rows fade">' + pickRow
    + srow('Tally', d.tally_synced === 'never' ? 'has not synced yet'
            : 'last synced ' + d.tally_synced,
           '<span class="pill ' + (d.tally_synced === 'today' ? 'pill-on' : 'pill-warn') + '">'
           + (d.tally_synced === 'today' ? 'fresh' : 'check') + '</span>')
    + srow('Your WhatsApp', waWord(),
           wa().state === 'up' ? '<span class="pill ' + waPill() + '">' + waTag() + '</span>'
           : '<button class="btn btn-pri" style="min-height:40px;padding:9px 13px" onclick="waLinkView()">'
             + 'Link</button>')
    + srow('Your Tally computer', 'Tally Voice: talk to Tally, and it keeps ASVA up to date',
           '<button class="btn" style="min-height:40px;padding:9px 13px" onclick="pcView()">Set up</button>')
    + '</div>'
    + '<div class="sect">Follow-ups</div><div class="rows fade d1">'
    + (d.payment_replies === true || d.payment_replies === false ? srow('Answer payment replies', d.payment_replies
             ? 'On. ASVA thanks them, notes the date, asks for a missing date, and tells them their balance. Fixed words, at most 2 a day, and it never agrees to a discount or more time.'
             : 'Off. ASVA reads every reply and tells you, but says nothing back to the customer.',
           '<button class="btn" style="min-height:40px;padding:9px 13px" onclick="repliesToggle(' + !d.payment_replies + ',this)">' + (d.payment_replies ? 'Turn off' : 'Turn on') + '</button>') : '')
    + srow('Reminder time', 'Reminders go by themselves at this time, also when you do not open the app', timePick(d.remind_hour || 11))
    + srow('Alerts on this phone', 'One in the morning with who will be reminded, one at 8 pm with what came in',
           localStorage.getItem('asva_alerts') === 'on' ? '<button class="btn" style="min-height:40px;padding:9px 13px" onclick="alertsOff(this)">Turn off</button>'
             : '<button class="btn" style="min-height:40px;padding:9px 13px" onclick="alertsOn(this)">Turn on</button>')
    + '</div>'
    + orderRows
    + '<div class="sect">Help</div><div class="rows fade d1">'
    + srow('Quick setup', 'Everything ASVA needs to run, and what is still left',
           '<a class="btn" style="min-height:40px;padding:9px 13px" href="/admin/start?app=1&token='
           + encodeURIComponent(TOKEN) + '">Open</a>')
    + ((S.team || {}).allowed ? srow('Your salesmen', S.team.team
             ? 'Who is on duty, where they are, and the bills they made' : 'Give each one an app with only their parties',
           '<button class="btn" style="min-height:40px;padding:9px 13px" onclick="go(\'team\')">Open</button>') : '')
    + srow('Your plan', 'What is used this month, and refills',
           '<a class="btn" style="min-height:40px;padding:9px 13px" href="/admin/plan?app=1&token='
           + encodeURIComponent(TOKEN) + '">Open</a>')
    + srow('Ask ASVA', 'Message the ASVA number on WhatsApp and someone answers',
           '<a class="btn" style="min-height:40px;padding:9px 13px" target="_blank" rel="noopener"'
           + ' href="https://wa.me/919344110272?text=' + encodeURIComponent('Hi, I need help with ASVA')
           + '">Open chat</a>')
    + '</div>'
    + '<div class="sect">Theme</div><div class="themes">' + ['green','blue','midnight','slate'].map(function(k){
        var on = document.documentElement.dataset.theme === k;
        return '<button class="' + (on ? 'on' : '') + '" aria-pressed="' + on + '" onclick="asvaTheme(' + jq(k) + ');renderSetup()"><i data-theme="' + k + '"></i>'
          + k.charAt(0).toUpperCase() + k.slice(1) + '</button>'; }).join('') + '</div>'
    + '<div class="sect">This phone</div><div class="rows fade d1">'
    + srow('Install ASVA', 'Add it to your home screen so it opens like an app',
           '<button class="btn" style="min-height:40px;padding:9px 13px" onclick="doInstall()">'
           + 'Install</button>')
    + srow('Sign out', 'You will need your ASVA code again',
           '<button class="btn btn-dang" style="min-height:40px;padding:9px 13px"'
           + ' onclick="logout()">Sign out</button>')
    + '</div>'
    + '<div class="foot">ASVA never files anything with anyone.<br>'
    + 'Reminders go from your own WhatsApp number.</div>');
}

// ── Link the shop's WhatsApp, from this phone ─────────────────────────────
// WhatsApp on this same phone takes a code ("Link with phone number instead"),
// so no second device and no computer are needed. The QR is shown too, for when
// this app is open on a computer.
var WAPOLL = null;
function waStop(){ if (WAPOLL) { clearInterval(WAPOLL); WAPOLL = null; } }
async function waLinkView(){
  waStop();
  document.body.classList.add('noTabs');
  app.innerHTML = header('Link your WhatsApp', 'Bills and reminders go from your own number', "waStop();go('setup')")
   + '<div class="wrap" id="walink">' + skeleton() + '</div>';
  try { await post('wa/start'); } catch (e) {}
  waPaint(null);
  WAPOLL = setInterval(function(){
    if (!document.getElementById('walink')) return waStop();
    waPaint(null);
  }, 4000);
}
async function waPaint(code){
  var box = document.getElementById('walink'); if (!box) return waStop();
  var st = {}; try { st = await api('wa'); } catch (e) { st = {phase: 'starting'}; }
  box = document.getElementById('walink'); if (!box) return waStop();
  if (st.phase === 'connected') {
    waStop(); S.today = null;
    box.innerHTML = '<div class="act fade"><h3>Your WhatsApp is linked</h3><p>Bills and reminders now go '
      + 'from your own number, even when the shop computer is off. Your phone and chats stay as they are.</p>'
      + '<div style="margin-top:13px"><button class="btn btn-pri" onclick="go(\'today\')">Done</button></div></div>';
    return;
  }
  if (st.phase === 'banned') {
    waStop();
    box.innerHTML = '<div class="err">WhatsApp has blocked this number from linking. Message the ASVA team.</div>';
    return;
  }
  var shown = document.getElementById('wacode');
  code = code || (shown && shown.dataset.code) || '';
  box.innerHTML = '<div class="card fade"><ol class="steps">'
    + '<li>Tap <b>Get my code</b> below.</li>'
    + '<li>Open <b>WhatsApp</b> on this phone: <b>Settings</b> (or the three dots) &rsaquo; <b>Linked devices</b>'
    + ' &rsaquo; <b>Link a device</b>.</li>'
    + '<li>Tap <b>Link with phone number instead</b> and type the code.</li></ol>'
    + (code ? '<div id="wacode" data-code="' + esc(code) + '" class="num" style="font-size:2.1rem;font-weight:800;'
              + 'letter-spacing:.12em;text-align:center;margin:16px 0 4px">' + esc(code) + '</div>'
              + '<div style="text-align:center;color:var(--muted);font-size:.8rem">Waiting for WhatsApp&hellip;</div>'
            : '<div style="margin-top:14px"><button class="btn btn-pri btn-full" id="wagc" '
              + (st.phase === 'qr' ? '' : 'disabled ') + 'onclick="waCode(this)">'
              + (st.phase === 'qr' ? 'Get my code' : 'Starting WhatsApp&hellip;') + '</button></div>')
    + '</div>'
    + (st.qr ? '<details class="card" style="margin-top:10px"><summary><b>On a computer?</b> Scan this QR'
               + ' with WhatsApp instead</summary><div style="text-align:center;margin-top:12px">'
               + '<img alt="WhatsApp QR" src="' + esc(st.qr) + '" width="240" height="240"></div></details>' : '')
    + '<div class="foot">ASVA appears in Linked devices like WhatsApp Web.<br>'
    + 'You can unlink it from there any time.</div>';
}
async function waCode(btn){
  var done = busy(btn, 'Getting code...');
  try { var r = await post('wa/code'); waPaint(r.code); }
  catch (e) { toast(e.message); done(); }
}

// ── The shop computer: one line to paste, and a setup code ────────────────
// Tally Voice installs in about a minute and also reads Tally for ASVA, so the
// computer needs nothing else. The code links it to this shop.
var INSTALL_LINE = 'powershell -ep bypass -c "irm https://app.tryasva.com/download/TallyVoice-install.ps1 | iex"';
function installLine(code){        // the shop's code inside the line: the installer asks for nothing
  var c = String(code || '').replace(/[^A-Za-z0-9]/g, '').toUpperCase();
  return c.length === 8 ? INSTALL_LINE.replace('-c "', '-c "$env:TV_CODE=\'' + c + '\'; ') : INSTALL_LINE;
}
async function pcView(){
  document.body.classList.add('noTabs');
  app.innerHTML = header('Your Tally computer', 'About two minutes, once', "go('setup')")
   + '<div class="wrap" id="pcbox">' + skeleton() + '</div>';
  var r = {}; try { r = await post('setup-code'); } catch (e) {}
  var box = document.getElementById('pcbox'); if (!box) return;
  PCLINE = installLine(r.code);
  box.innerHTML = '<div class="card fade"><ol class="steps">'
   + '<li>On the computer with TallyPrime, open Tally and your company.</li>'
   + '<li>Press <b>Windows + R</b>, paste this line and press Enter:'
   + '<div class="cmd num" id="pcline">' + esc(PCLINE) + '</div>'
   + '<button class="btn" style="min-height:38px;padding:8px 12px;margin-top:8px" onclick="pcCopy(this)">'
   + 'Copy the line</button> <a class="btn" style="min-height:38px;padding:8px 12px;margin-top:8px" '
   + 'href="https://wa.me/?text=' + encodeURIComponent(PCLINE) + '" target="_blank" rel="noopener">'
   + 'Send it to the computer</a>'
   + (r.code ? '<div style="color:var(--muted);font-size:.8rem;margin-top:8px">Your setup code ' + esc(r.code)
               + ' is inside the line (one use, ' + esc(r.valid || '24 hours') + ').</div>'
             : '<div style="color:var(--muted);font-size:.8rem;margin-top:8px">It will ask for a setup code: message us for one.</div>')
   + '</li>'
   + '<li>Done. Hold <b>Ctrl+Space</b> at the computer and talk to Tally: '
   + '<i>"Sharma ka balance batao"</i>, <i>"aaj ki sale"</i>, <i>"Gupta ko 10 fan ka bill"</i>.</li></ol></div>'
   + '<div class="foot">Tally Voice reads your Tally for ASVA too, so the computer needs nothing else.<br>'
   + 'Its logs go to ASVA so the team can fix problems.</div>';
}
var PCLINE = INSTALL_LINE;
async function pcCopy(btn){
  try { await navigator.clipboard.writeText(PCLINE); toast('Copied'); }
  catch (e) { toast('Press and hold the line to copy it'); }
}

async function deskToggle(on, btn){
  var done = busy(btn, '...');
  try { await post('desk/replies', {on: on});
        toast(on ? 'On. ASVA will answer customers from your saved answers.'
                 : 'Off. ASVA will not reply to customers.');
        S.orders = null; renderSetup(); }
  catch (e) { toast('Could not save: ' + e.message); done(); }
}
// The shop's saved answers: one box per subject, plus what the owner taught
// ASVA by answering a customer.
var KB = null;
async function kbView(){
  document.body.classList.add('noTabs');
  app.innerHTML = header('Saved answers', 'What ASVA may tell customers', "go('setup')")
   + '<div class="wrap">' + skeleton() + '</div>';
  try { KB = await api('desk'); }
  catch (e) { toast('Could not load: ' + e.message); return; }
  var boxes = (KB.topics || []).map(function(t){
    return '<label class="fl" for="kb-' + esc(t.key) + '">' + esc(t.label) + '</label>'
     + '<textarea id="kb-' + esc(t.key) + '" maxlength="700" style="min-height:64px">'
     + esc(t.answer || '') + '</textarea>'; }).join('');
  var taught = (KB.taught || []).map(function(t){
    return '<div class="row" style="cursor:default"><span class="nm"><b>' + esc(t.question || '')
     + '</b><span>' + esc(t.answer || '') + '</span></span>'
     + '<button class="qa" onclick="kbForget(' + jq(t.id) + ',this)">Forget</button></div>';
  }).join('');
  app.innerHTML = header('Saved answers', 'What ASVA may tell customers', "go('setup')")
   + '<div class="wrap">' + boxes
   + '<label class="fl" for="kb-shorthand">Short forms your customers use, one per line</label>'
   + '<textarea id="kb-shorthand" maxlength="700" style="min-height:64px"'
   + ' placeholder="bl = black&#10;rd = red">' + esc(KB.shorthand || '') + '</textarea>'
   + '<button class="btn btn-pri btn-full" style="margin-top:14px" onclick="kbSave(this)">Save</button>'
   + (taught ? '<div class="sect">Answers you taught ASVA</div><div class="rows fade">'
       + taught + '</div>' : '')
   + '<div class="foot">Leave a box empty and ASVA passes that question to you. Answers are'
   + ' sent exactly as written' + (KB.auto_reply ? '.' : ', once Answer customers is turned on.')
   + '</div></div>';
}
async function kbSave(btn){
  var done = busy(btn, 'Saving...');
  try {
    for (var i = 0; i < (KB.topics || []).length; i++) {
      var t = KB.topics[i], v = fval('kb-' + t.key);
      if (v !== String(t.answer || '').trim()) await post('kb/save', {topic: t.key, answer: v});
    }
    var sh = fval('kb-shorthand');
    if (sh !== String(KB.shorthand || '').trim()) await post('kb/save', {topic: 'shorthand', answer: sh});
    toast('Saved.'); go('setup');
  } catch (e) { toast('Could not save: ' + e.message); done(); }
}
async function kbForget(id, btn){
  var done = busy(btn, '...');
  try { await post('kb/save', {id: id}); toast('Forgotten. ASVA will ask you next time.'); kbView(); }
  catch (e) { toast('Could not save: ' + e.message); done(); }
}

// Practice: an order the owner pastes in, so a shop can set itself up
// without a partner. It lands on Today as a card like any other.
function practiceView(){
  document.body.classList.add('noTabs');
  app.innerHTML = header('Teach ASVA', 'Nothing is sent to anyone', "go('setup')")
   + '<div class="wrap"><label class="fl" for="ptext">Paste an order a customer sent you,'
   + ' or a whole WhatsApp chat with a customer</label><textarea id="ptext" maxlength="300000"'
   + ' placeholder="20 box finolex 2.5 sqmm&#10;10 coil havells 1.5"></textarea>'
   + '<button class="btn btn-full" style="margin-top:10px" onclick="chatPick()">'
   + 'Or choose an exported chat</button>'
   + '<input type="file" id="chatfile" accept=".txt,text/plain" style="display:none"'
   + ' onchange="chatRead(this)">'
   + '<button class="btn btn-pri btn-full" style="margin-top:10px"'
   + ' onclick="practiceSave(this)">Read it</button>'
   + '<div class="foot">From a chat, ASVA takes the last 30 messages that look like orders.'
   + ' To export one: open the chat, tap the three dots, More, Export chat, Without media.'
   + ' Fix anything ASVA got wrong and confirm. After about 20, it knows how your'
   + ' customers write your items.</div></div>';
}
function chatPick(){ var f = document.getElementById('chatfile'); if (f) f.click(); }
function chatRead(inp){
  var f = inp.files && inp.files[0]; if (!f) return;
  var r = new FileReader();
  // A long chat keeps its newest part: those are the orders ASVA reads anyway.
  r.onload = function(){ var t = document.getElementById('ptext');
                         if (t) t.value = String(r.result || '').slice(-290000);
                         toast('Chat loaded. Tap Read it.'); };
  r.readAsText(f);
}
async function practiceSave(btn){
  var t = fval('ptext');
  if (!String(t).trim()) return toast('Paste the order first.');
  var done = busy(btn, 'Reading...');
  try { var r = await post('order/practice', {text: t});
        toast((r.count > 1 ? r.count + ' orders found.' : 'Here it is.')
              + ' Fix anything ASVA got wrong, then Confirm.');
        S.orders = null; S.today = null; go('today'); }
  catch (e) { toast('Could not read it: ' + e.message); done(); }
}

function itemsPick(){ var f = document.getElementById('itfile'); if (f) f.click(); }
function itemsRead(inp){
  var f = inp.files && inp.files[0]; if (!f) return;
  if (f.size > 5000000) { inp.value = ''; return toast('That file is too big. Keep it under 5 MB.'); }
  var rd = new FileReader();
  rd.onload = async function(){
    try { var r = await post('items/upload', {csv: String(rd.result || '')});
          toast('Saved ' + r.stored + ' items' + (r.priced < r.stored
                ? ', ' + r.priced + ' with a rate' : '') + '.');
          S.orders = null; renderSetup(); }
    catch (e) { toast('Could not read it: ' + e.message); }
    inp.value = '';
  };
  rd.onerror = function(){ toast('Could not open that file.'); inp.value = ''; };
  rd.readAsText(f);
}

// ── 6. PICK TEN ──────────────────────────────────────────────────────────
var PICKED = {};
async function pickView(n){
  document.body.classList.add('noTabs');
  app.innerHTML = header('Who should ASVA chase?', '', 'go(\'' + TAB + '\')')
   + '<div class="wrap">' + skeleton() + '</div>';
  var d;
  try { d = await api('picks?n=' + encodeURIComponent(n || 10)); }
  catch (e) { if (String(e.message) !== 'unauthorised')
      app.innerHTML = header('Who should ASVA chase?','', 'go(\''+TAB+'\')')
        + '<div class="wrap">' + errBox('pickView(' + (n||10) + ')') + '</div>';
    return; }
  S.picks = d.picks || [];
  PICKED = {}; S.picks.forEach(function(p){ PICKED[p.id] = true; });
  if (!S.picks.length) {
    app.innerHTML = header('Who should ASVA chase?','', 'go(\''+TAB+'\')')
     + '<div class="wrap">' + emptyBox(I.tick, 'Nothing to pick',
        'Either everyone with money out is already being chased, or nobody here has '
        + 'a WhatsApp number yet.') + '</div>';
    return;
  }
  paintPick();
}
function paintPick(){
  var n = Object.keys(PICKED).filter(function(k){ return PICKED[k]; }).length;
  app.innerHTML = header('Who should ASVA chase?', '', 'go(\'' + TAB + '\')')
   + '<div class="wrap">'
   + '<div class="leded" style="margin-bottom:14px">These owe you the most, for the '
   + 'longest. ASVA will remind only the ones you leave ticked and stay completely '
   + 'silent about everybody else.</div>'
   + '<div class="rows fade">' + S.picks.map(function(p){
       var on = !!PICKED[p.id];
       return '<button class="row" onclick="togglePick(' + jq(p.id) + ')">'
        + '<span class="mini" style="' + (on
            ? 'background:var(--accent);border-color:var(--accent);color:#fff'
            : '') + '">' + (on ? I.tick : '') + '</span>'
        + '<span class="nm"><b>' + esc(p.name) + '</b><span>'
        + esc(p.days ? p.days + ' days late' : 'not due yet') + '</span></span>'
        + '<span class="amt num">' + rupee(p.outstanding) + '</span></button>'; }).join('')
   + '</div>'
   + '<div style="margin-top:16px"><button class="btn btn-pri btn-full" id="psave"'
   + (n ? '' : ' disabled') + ' onclick="savePick(this)">Start with these '
   + '<span class="num">' + n + '</span></button></div>'
   + '<div class="foot">You can turn any party on or off later.<br>'
   + 'Bills and replies keep working for everyone either way.</div></div>';
}
function togglePick(id){ PICKED[id] = !PICKED[id]; paintPick(); }
async function savePick(btn){
  var ids = Object.keys(PICKED).filter(function(k){ return PICKED[k]; });
  if (!ids.length) return toast('Tick at least one party.');
  var done = busy(btn, 'Saving...');
  try { await post('pick', {client_ids: ids});
        toast('ASVA will chase these ' + ids.length);
        await refresh(); go('today'); }
  catch (e) { toast('Could not save: ' + e.message); done(); }
}

// ── install / auth ───────────────────────────────────────────────────────
function installBar(){
  var standalone = false;
  try { standalone = window.matchMedia('(display-mode: standalone)').matches
          || window.navigator.standalone === true; } catch (e) {}
  var hidden = false; try { hidden = localStorage.getItem('asva_m_installed') === '1'; } catch(e){}
  if (standalone || hidden) return '';
  var txt = INSTALL_EVT ? 'Install ASVA on this phone so it opens like an app.'
    : 'Add ASVA to your home screen from your browser menu, and it opens like an app.';
  var btn = INSTALL_EVT ? '<button class="btn" style="min-height:40px;padding:9px 13px"'
    + ' onclick="doInstall()">Install</button>' : '';
  return '<div class="install" id="ibar"><div class="it">' + txt + '</div>' + btn
   + '<button class="x" onclick="hideInstall()" aria-label="Dismiss">&times;</button></div>';
}
async function doInstall(){
  if (INSTALL_EVT) { INSTALL_EVT.prompt();
    try { await INSTALL_EVT.userChoice; } catch (e) {} INSTALL_EVT = null; hideInstall(); }
  else toast('Use your browser menu, then Add to Home screen.');
}
function hideInstall(){
  try { localStorage.setItem('asva_m_installed','1'); } catch(e){}
  var b = document.getElementById('ibar'); if (b) b.remove();
}
function logout(){
  try { localStorage.removeItem('asva_m_token'); } catch(e){}
  TOKEN = ''; S = {sum:null, today:null, money:null, picks:null, inbox:null,
                 cp:null}; loginView();
}
function loginView(){
  document.body.classList.add('noTabs');
  app.innerHTML = '<div class="login fade"><div class="lm">' + MARK + '</div>'
   + '<h1>ASVA on your phone</h1>'
   + '<p>Open the link ASVA sent you on WhatsApp, or type the 8-letter code from it. '
   + 'No link? Send <b>APP</b> to the ASVA number and a fresh one comes.</p>'
   + '<div class="fgrid"><input id="tk" placeholder="Your ASVA code" autocomplete="off"'
   + ' autocapitalize="characters" spellcheck="false">'
   + '<button class="btn btn-pri btn-full" onclick="doLogin()">Open my shop</button></div>'
   + '<div class="foot" style="text-align:left">The code links this phone to your shop '
   + 'only. Nothing else can be opened with it.</div></div>';
  var i = document.getElementById('tk');
  i.onkeydown = function(e){ if (e.key === 'Enter') doLogin(); };
}
async function doLogin(){
  var v = (document.getElementById('tk').value || '').trim();
  if (!v) return toast('Enter the code ASVA sent you.');
  if (/^[A-Za-z0-9]{4}[- ]?[A-Za-z0-9]{4}$/.test(v)) {       // a one-time code, as sent on WhatsApp
    try { await redeemLogin(v); } catch (e) { return toast(e.message); }
    return boot();
  }
  try { localStorage.setItem('asva_m_token', v); } catch(e){}   // the computer app's long code (older shops)
  TOKEN = v; boot();
}
async function refresh(){ S.today = null; S.money = null; S.inbox = null; S.cp = null; S.orders = null; S.day = null; S.names = null; S.team = null;
  try { S.sum = await api('summary'); } catch (e) {} }

// The day turns by itself: the list, then its result, then the evening. An app left open or brought back is reloaded
// when the hour has changed, but never under the owner's hands (another page or the voice box open).
var HOUR = new Date().getHours();
function newHour(){
  var h = new Date().getHours(), dl = document.getElementById('vdl');
  if (h === HOUR || document.hidden || TAB !== 'today' || !document.querySelector('.gear') || (dl && dl.open)) return;
  HOUR = h; S.today = null; S.cp = null; S.day = null; renderToday();
}
setInterval(newHour, 60000);
document.addEventListener('visibilitychange', newHour);

// ── go ───────────────────────────────────────────────────────────────────
boot();
if ('serviceWorker' in navigator) {
  window.addEventListener('load', function(){
    navigator.serviceWorker.register('/m/sw.js').catch(function(){});
  });
}
</script></body></html>"""

from app.routers.skin import FONT, OWNER_SKIN, THEME_JS  # noqa: E402

SCREENS = """
 .calls .row{cursor:default;align-items:center;gap:12px}.calls .cw{flex:1;min-width:0;background:none;border:0;padding:0;text-align:left;font:inherit;color:inherit;cursor:pointer}
 .calls .cw b{display:block;font-weight:600}.calls .cw span{display:block;margin-top:2px;color:var(--muted);font-size:.86rem;line-height:1.4;white-space:normal}
 .calls a.qa{flex:none;text-decoration:none;min-height:44px;display:inline-flex;align-items:center}
 .won{margin:12px 2px 0;font-size:.92rem;line-height:1.5;color:var(--muted)}.won>b{display:block;font-size:1.3rem;color:var(--ink)}.won span b{color:var(--ink)}
 /* ── the four screens (25 Dec 2026) ─────────────────────────────────── */
 header .gear{flex:none;width:44px;height:44px;border-radius:14px;border:1px solid var(--hline);background:var(--head2);color:var(--hink);display:grid;place-items:center;cursor:pointer}
 header .gear svg{width:22px;height:22px}
 :root[data-theme]{--b0:#8fb79c;--b1:#e8b93c;--b2:#e08a3c;--b3:#c2453c}
 .plan h2{margin:0;font-size:1.62rem;line-height:1.16;font-weight:700;letter-spacing:-.025em;text-wrap:balance}
 .plan p{margin:8px 0 18px;color:var(--ink2);font-size:1rem;line-height:1.45}.plan .sent{margin:-8px 0 18px}
 .tk{display:flex;align-items:stretch;border-top:1px solid var(--line)}.tk:first-child{border-top:0}
 .tk label{flex:none;display:flex;align-items:center;padding:14px 10px 14px 16px;cursor:pointer}
 .alarm{margin-bottom:18px;padding:16px;border-radius:var(--r2);background:var(--late-bg);color:var(--late)}.alarm b{font-size:1.14rem;font-weight:700}.alarm p{margin:4px 0 14px;color:var(--ink);line-height:1.45}
 .alarm .btn{background:var(--late);border-color:var(--late);color:var(--card);text-decoration:none}
 .story p{margin:0 0 6px;line-height:1.45}.story .bl{margin-top:8px}.story li b{flex:none;color:var(--muted)}.story li.good b,.story li.good>span{color:var(--paid)}.story li.bad b{color:var(--late)}
 .tm{display:inline-block;width:auto;min-height:40px;padding:4px 30px 4px 12px;margin:0 2px;font-weight:650}
 .tk .qa{align-self:center;flex:none;margin-right:12px}.tkp{flex:1;min-width:0;display:flex;align-items:center;gap:12px;padding:14px 16px 14px 4px;background:none;border:0;text-align:left;font:inherit;color:inherit;cursor:pointer}
 .bd{border-top:1px solid var(--line)}.bd:first-child{border-top:0}.bd summary{display:flex;align-items:center;gap:12px;min-height:44px;padding:10px 0;cursor:pointer;list-style:none}
 .bd summary::-webkit-details-marker{display:none}.bd summary::after{content:'';flex:none;width:8px;height:8px;margin:-4px 3px 0 0;border:solid var(--muted);border-width:0 2px 2px 0;transform:rotate(45deg)}.bd[open] summary::after{margin-top:4px;transform:rotate(225deg)}
 .bd .nm{flex:1;min-width:0}.bd .nm b{display:block;font-weight:640;overflow-wrap:anywhere}.bd .nm small{display:block;font-size:.88rem;color:var(--muted);margin-top:2px}.bd .amt{flex:none;font-weight:700}
 .bi{padding:0 0 12px;font-size:.92rem;color:var(--muted)}
 .tk input{flex:none;width:28px;height:28px;min-height:0;margin:0;accent-color:var(--accent)}
 .tk .nm{flex:1;min-width:0}.tk .nm b{display:block;font-size:1.06rem;font-weight:640;line-height:1.25;overflow-wrap:anywhere}
 .tk .nm small,.bl small{display:block;font-size:.88rem;color:var(--muted);margin-top:2px}
 .tk .amt{flex:none;font-weight:700;font-size:1.1rem}
 .tk.off .nm b,.tk.off .amt{color:var(--muted);text-decoration:line-through;text-decoration-thickness:1px}
 .bl{list-style:none;margin:0;padding:0}.bl li{display:flex;justify-content:space-between;gap:12px;padding:7px 0;font-size:.95rem;color:var(--ink2);border-top:1px solid var(--line)}
 .bl li span{min-width:0;overflow-wrap:anywhere}.bl b{font-weight:600}.bl .tot{color:var(--ink)}.bl .tot span{font-weight:600}
 .okbar{position:sticky;bottom:calc(var(--tabh) + 26px + env(safe-area-inset-bottom));margin-top:14px;padding-right:74px;z-index:20}
 .okbar .btn{min-height:58px;border-radius:18px}.okd{display:flex;align-items:center;gap:10px;min-height:58px;padding:0 18px;border-radius:18px;background:var(--paid-bg);color:var(--paid);font-weight:620}.okd svg{width:22px;height:22px;flex:none}
 .line{display:flex;justify-content:space-between;align-items:center;width:100%;margin-top:18px;padding:17px 16px;border:0;border-radius:var(--r2);background:var(--card);color:var(--ink);font:inherit;cursor:pointer}.line b{font-size:1.14rem;font-weight:700}
 #plh{scroll-margin-top:100px}.wrapn .nm b{white-space:normal}.wrap{padding-bottom:96px}body.noTabs .wrap{padding-bottom:26px}
 .none{padding:4px 2px 0;color:var(--muted)}
 .owe .ot{font-size:clamp(2.3rem,11vw,3rem);font-weight:720;letter-spacing:-.035em;line-height:1}.owe .os{margin-top:6px;color:var(--ink2)}
 .mbar{display:flex;gap:3px;height:16px;margin:18px 0 8px}.mbar i{display:block;min-width:4px;flex-basis:0}.mbar i:first-child{border-radius:8px 0 0 8px}.mbar i:last-child{border-radius:0 8px 8px 0}
 .b0{background:var(--b0)}.b1{background:var(--b1)}.b2{background:var(--b2)}.b3{background:var(--b3)}
 .mkey button{display:flex;align-items:center;gap:11px;width:100%;min-height:46px;padding:0 10px;margin:0 -10px;box-sizing:content-box;width:100%;border:0;border-radius:12px;background:none;color:inherit;font:inherit;text-align:left;cursor:pointer}
 .mkey button[aria-pressed=true]{background:var(--wash)}.mkey i{width:13px;height:13px;border-radius:4px;flex:none}.mkey span{flex:1}.mkey b{font-weight:650}
 .duo2{display:grid;grid-template-columns:1fr 1fr;margin-top:12px;background:var(--card);border-radius:var(--r2)}.duo2 div{padding:14px 16px}.duo2 div+div{border-left:1px solid var(--line)}
 .duo2 span{display:block;font-size:.88rem;color:var(--muted)}.duo2 b{display:block;margin-top:3px;font-size:1.2rem;font-weight:700}
 .two{display:grid;grid-template-columns:1fr 1fr;gap:12px}.two button{display:flex;flex-direction:column;align-items:flex-start;gap:4px;padding:18px 16px;border:0;border-radius:var(--r2);background:var(--card);color:var(--ink);font:inherit;text-align:left;cursor:pointer}
 .two svg{width:30px;height:30px;margin-bottom:10px;color:var(--accent)}.two b{font-size:1.1rem;font-weight:680}.two span{font-size:.9rem;color:var(--muted);line-height:1.35}
 .teamf{display:block;width:100%;border:0;height:calc(100dvh - 77px - env(safe-area-inset-top));margin-bottom:calc(-1*(var(--tabh) + 26px + env(safe-area-inset-bottom)));background:var(--page)}
 .mic{position:fixed;right:18px;bottom:calc(var(--tabh) + 26px + env(safe-area-inset-bottom));z-index:41;width:60px;height:60px;border-radius:50%;border:0;background:var(--gold);color:var(--gold-ink);display:grid;place-items:center;cursor:pointer;box-shadow:0 3px 8px rgba(0,0,0,.28)}
 .mic svg{width:27px;height:27px}.mic:active{transform:scale(.95)}
 #vdl{width:min(94vw,520px);max-width:none;margin:auto auto calc(14px + env(safe-area-inset-bottom));padding:22px 18px 18px;border:0;border-radius:24px;background:var(--card);color:var(--ink)}
 #vdl::backdrop{background:rgba(8,14,11,.55)}.vst{font-size:1.25rem;font-weight:680;line-height:1.25;margin-bottom:14px}
 .vst.on::before{content:'';display:inline-block;width:12px;height:12px;border-radius:50%;background:var(--gold);margin-right:10px}
 .vex{display:flex;flex-wrap:wrap;gap:6px 16px;margin:12px 2px 18px;color:var(--muted);font-size:.92rem}#vhit .rows{margin-top:12px;background:var(--fill)}
 @media (prefers-reduced-motion:no-preference){.vst.on::before{animation:vp 1.1s ease-in-out infinite}@keyframes vp{50%{opacity:.25}}}
"""

APP_HTML = APP_HTML.replace("</style></head>", OWNER_SKIN + SCREENS + "</style>" + FONT + THEME_JS + "</head>", 1)
