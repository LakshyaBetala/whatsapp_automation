"""The look every owner page shares: a shop's account book, not a wall of cards.

One ruled page. An ink rule opens a list, hairlines divide it, the red double margin line of a
bahi khata runs down its left side and amounts line up on the right. Rules: asva-website/design/IDENTITY.md
Names start with --k- so they never meet the phone and team skins' own --ink, --line and so on.
"""

TOKENS = """
 @font-face{font-family:"Anek";src:url("/fonts/anek-latin-75-100.woff2") format("woff2");font-weight:400 800;font-stretch:75% 100%;font-display:swap}
 @font-face{font-family:"Plex Mono";src:url("/fonts/plex-mono-400.woff2") format("woff2");font-weight:400;font-display:swap}
 @font-face{font-family:"Plex Mono";src:url("/fonts/plex-mono-500.woff2") format("woff2");font-weight:500 700;font-display:swap}
 html{color-scheme:light;
  --k-paper:#F4F5F0;--k-paper-2:#E8EBE3;--k-sheet:#FFFFFF;--k-ink:#0E1A14;--k-ink-2:#47554D;
  --k-line:#D3D9D0;--k-line-2:#A9B4AB;--k-good:#1E6B43;--k-bad:#A4271F;--k-warn:#7A5200;
  --k-good-bg:#E3ECE2;--k-bad-bg:#F6E4E1;--k-warn-bg:#F3EBD3;--k-haldi:#F2B705;--k-margin:#D9A39D;
  --k-sans:"Anek","Anek Devanagari","Nirmala UI","Segoe UI",system-ui,sans-serif;
  --k-mono:"Plex Mono",ui-monospace,Consolas,"Nirmala UI",monospace}
 /* The desktop app's dark themes set color-scheme:dark on the page; these follow it by themselves. */
 @supports (color:light-dark(#000,#fff)){html{
  --k-paper:light-dark(#F4F5F0,#14201B);--k-paper-2:light-dark(#E8EBE3,#1D2C25);--k-sheet:light-dark(#FFFFFF,#1D2C25);
  --k-ink:light-dark(#0E1A14,#EEF1EA);--k-ink-2:light-dark(#47554D,#A9B6AD);--k-line:light-dark(#D3D9D0,#2E3E36);
  --k-line-2:light-dark(#A9B4AB,#55665C);--k-good:light-dark(#1E6B43,#7FD3A0);--k-bad:light-dark(#A4271F,#FF9E95);
  --k-warn:light-dark(#7A5200,#F0D68A);--k-good-bg:light-dark(#E3ECE2,#1B3527);--k-bad-bg:light-dark(#F6E4E1,#3A221F);
  --k-warn-bg:light-dark(#F3EBD3,#352F1C);--k-margin:light-dark(#D9A39D,#6E3F3A)}}
"""

# The parts the pages have in common. Page styles come after this and may refine it.
BASE = TOKENS + """
 body{font-family:var(--k-sans);font-size:1rem;line-height:1.45;margin:0;background:var(--k-paper);color:var(--k-ink)}
 .wrap{max-width:1240px;margin:0 auto;padding:24px clamp(16px,2.4vw,32px) 64px}
 h1,.hi{font-size:2.1rem;font-weight:700;font-stretch:75%;letter-spacing:-.008em;line-height:1.05;margin:0 0 4px}
 h2{font-size:1.3rem;font-weight:700;font-stretch:75%;margin:32px 0 8px;line-height:1.1}
 h3{font-size:1.15rem;font-weight:650;margin:0 0 6px;line-height:1.2}
 .muted,.sub{color:var(--k-ink-2);font-size:.95rem}
 .hint{color:var(--k-ink-2);font-size:.9rem;line-height:1.5;margin-top:6px;max-width:44rem}
 a{color:inherit;text-underline-offset:3px;text-decoration-color:var(--k-line-2)}
 button{font:inherit;font-weight:600;background:var(--k-ink);color:var(--k-paper);border:1px solid var(--k-ink);border-radius:6px;padding:9px 16px;cursor:pointer;transition:background 140ms,border-color 140ms}
 button:hover{background:var(--k-ink-2);border-color:var(--k-ink-2)}
 button:active{transform:translateY(1px)}
 input,select,textarea{font:inherit;color:var(--k-ink);background:var(--k-sheet);border:1px solid var(--k-line-2);border-radius:6px;padding:9px 11px}
 input[type=checkbox]{accent-color:var(--k-ink);width:18px;height:18px;margin:0}
 label{display:block;font-size:.95rem;color:var(--k-ink);margin:16px 0 5px;font-weight:600}
 :focus-visible{outline:2px solid var(--k-ink);outline-offset:2px}
 table{width:100%;border-collapse:collapse;background:transparent;border-top:2px solid var(--k-ink)}
 th,td{padding:10px 14px 10px 0;text-align:left;border-bottom:1px solid var(--k-line);font-size:.95rem}
 th{color:var(--k-ink-2);font-weight:600;font-size:.86rem}
 td.n,th.n{text-align:right}
 td.n,.amt,.camt,.num{font-family:var(--k-mono);font-weight:500;font-variant-numeric:tabular-nums;white-space:nowrap}
 .modal{position:fixed;inset:0;background:rgba(14,26,20,.5);display:none;align-items:center;justify-content:center;z-index:20;padding:16px}
 .modal.show{display:flex}
 .modalbox,.cfbox{background:var(--k-paper);color:var(--k-ink);max-width:440px;width:100%;border-radius:12px;padding:22px 24px;box-sizing:border-box;max-height:88vh;overflow:auto}
 .cfback{position:fixed;inset:0;background:rgba(14,26,20,.5);z-index:20;align-items:center;justify-content:center;padding:16px}
"""

NAV = """
 nav.topnav{display:flex;align-items:baseline;gap:22px;flex-wrap:wrap;border-bottom:1px solid var(--k-line);margin:0 0 26px}
 .topnav .brand{font-weight:800;font-size:1.25rem;letter-spacing:.02em}
 .topnav a{color:var(--k-ink-2);text-decoration:none;padding:8px 0;font-weight:600;border-bottom:3px solid transparent;margin-bottom:-1px}
 .topnav a:hover{color:var(--k-ink)}
 .topnav a.on{color:var(--k-ink);border-bottom-color:var(--k-ink)}
 .topnav .sp{flex:1}
 .topnav a.lang{font-size:.9rem}
 /* Inside the desktop app the sidebar navigates and the app's own top bar
    carries Tally status + reload + language, so the whole in-page nav is
    hidden - no redundant strip on top of every page. */
 .in-app .topnav{display:none}
 @media(max-width:760px){nav.topnav{flex-wrap:nowrap;overflow-x:auto;gap:18px;scrollbar-width:none} .topnav a,.topnav .brand{flex:none}}
 .upbanner{background:var(--k-paper-2);border-left:3px solid var(--k-ink);padding:10px 14px;margin:0 0 18px;font-size:.95rem}
"""

SHARED = BASE + """
 .grid{display:flex;flex-wrap:wrap;gap:0;margin:22px 0;border-top:2px solid var(--k-ink);border-bottom:1px solid var(--k-line)}
 .card{background:none;border:0;border-top:2px solid var(--k-ink);padding:18px 0}
 .grid .card.kpi{border:0;border-left:1px solid var(--k-line);padding:14px 26px 14px 18px;flex:1 1 140px}
 .grid .card.kpi:first-child{border-left:0;padding-left:0;flex-grow:2}
 .kpi .n{font-size:1.9rem;font-weight:700;font-stretch:75%;line-height:1.1;font-variant-numeric:tabular-nums}
 .kpi:first-child .n{font-size:2.6rem}
 .kpi .l{color:var(--k-ink-2);font-size:.9rem;margin-top:3px}
 .age{display:flex;align-items:center;gap:12px;margin:9px 0}
 .age .lbl{width:80px;font-size:.9rem;color:var(--k-ink-2)}
 .age .amt{width:104px;text-align:right;font-size:.88rem}
 .barwrap{flex:1;height:10px;background:var(--k-paper-2)}
 .barwrap>i{display:block;height:100%;background:var(--k-bad)}
 input:not([type=checkbox]){width:100%;box-sizing:border-box}
 button.ghost,.ntbtn{background:none;color:var(--k-ink);border:1px solid var(--k-line-2)}
 button.ghost:hover,.ntbtn:hover{background:var(--k-paper-2);border-color:var(--k-ink-2)}
 button.danger{background:none;color:var(--k-bad);border-color:var(--k-line-2)}
 button.danger:hover{background:var(--k-bad-bg);border-color:var(--k-bad)}
 .okmsg{color:var(--k-good);font-weight:600;margin-left:10px}
 .empty{color:var(--k-ink-2);padding:18px 0;line-height:1.5}
 .tag,.chip{font-size:.85rem;font-weight:600;color:var(--k-ink-2);white-space:nowrap}
 .tag.ok,.chip.due{color:var(--k-good)}
 .tag.warn,.chip.over,.chip.wait{color:var(--k-warn)}
 .tag.due,.chip.bad,.latechip,.late{color:var(--k-bad)}
 .latechip,.late{font-size:.88rem;font-weight:600;margin-left:8px}
 .flash{max-height:0;overflow:hidden;opacity:0;transition:opacity .2s;border-left:3px solid var(--k-good);font-weight:600;padding:0 14px}
 .flash[style]{max-height:none;opacity:1;padding:12px 16px;margin:0 0 20px;background:var(--k-paper-2);font-weight:400}
 .flash.on{max-height:90px;opacity:1;padding:10px 14px;margin-top:12px}
""" + NAV

PARTIES = BASE + NAV + """
 body{max-width:1320px;margin:0 auto;padding:20px clamp(14px,2vw,28px) 64px}
 button{background:none;color:var(--k-ink);border-color:var(--k-line-2)}
 button:hover{background:var(--k-paper-2);border-color:var(--k-ink-2)}
 button.primary,.cbsend{background:var(--k-ink);color:var(--k-paper);border-color:var(--k-ink)}
 button.primary:hover,.cbsend:hover{background:var(--k-ink-2)}
 .phead{display:flex;align-items:flex-end;justify-content:space-between;gap:12px 32px;flex-wrap:wrap}
 .phead h2{margin:0;font-size:1.05rem;font-stretch:100%;font-weight:600;color:var(--k-ink-2)}
 .phead .big{font-size:3.3rem;font-weight:700;font-stretch:75%;letter-spacing:-.012em;line-height:1;font-variant-numeric:tabular-nums}
 .count{color:var(--k-ink-2);margin-top:4px} .count b{color:var(--k-ink);font-weight:650}
 .phead .sub{max-width:26rem}
 #todaycard{display:none;border-left:3px solid var(--k-bad);background:var(--k-bad-bg);padding:12px 16px;margin:16px 0 0}
 .subtabs{display:flex;gap:24px;flex-wrap:wrap;margin:24px 0 0}
 .subtabs button{border:0;border-bottom:3px solid transparent;border-radius:0;padding:6px 0;color:var(--k-ink-2)}
 .subtabs button:hover{background:none;color:var(--k-ink)}
 .subtabs button.on{color:var(--k-ink);border-bottom-color:var(--k-ink)}
 .bar{position:sticky;top:0;background:inherit!important;padding:12px 0;display:flex;gap:8px;align-items:center;z-index:3;flex-wrap:wrap}
 input[type=search]{flex:1;min-width:180px}
 #msg{color:var(--k-good);font-weight:600} #msg:empty{display:none}
 .more{position:relative}
 .more summary{list-style:none;cursor:pointer;padding:9px 14px;border:1px solid var(--k-line-2);border-radius:6px;font-weight:600}
 .more summary::-webkit-details-marker{display:none}
 .more .menu{position:absolute;right:0;top:calc(100% + 4px);z-index:5;background:var(--k-sheet);border:1px solid var(--k-line-2);border-radius:6px;padding:4px;min-width:260px}
 .more .menu button{display:block;width:100%;text-align:left;border:0}
 .tablewrap{overflow-x:auto}
 .none{padding:22px 0;color:var(--k-ink-2)} .none button{margin-left:8px;padding:5px 11px}
 #ptable td,#ptable th{padding:8px 10px;vertical-align:middle}
 #ptable tr[data-name]:hover td{background:var(--k-paper-2)}
 #ptable .c-rem{width:26px;padding:8px 12px 8px 6px;border-right:4px double var(--k-margin)}
 #ptable th.r,#ptable td.r{text-align:right}
 #ptable .amt{font-size:1.02rem}
 .c-party{min-width:180px}
 .plink{font-weight:650;font-size:1.05rem;text-decoration:none}
 .plink:hover{text-decoration:underline}
 .c-party small{display:block;white-space:nowrap;color:var(--k-ink-2);font-size:.86rem;margin-top:1px}
 .c-party small.hot{color:var(--k-bad)}
 .c-party .noff{display:none}
 tr:has(.cb:not(:checked)) .nx{display:none}
 tr:has(.cb:not(:checked)) .noff{display:block}
 .od{color:var(--k-bad);white-space:nowrap;font-variant-numeric:tabular-nums}
 /* The batch is an index tab: its number on a colour, its name beside it. */
 .bchip{display:inline-flex;align-items:center;gap:8px;border-color:transparent;padding:4px 8px 4px 4px;font-weight:500;max-width:160px;white-space:nowrap}
 .bchip span{overflow:hidden;text-overflow:ellipsis}
 .bno{flex:none;width:22px;height:22px;border-radius:4px;display:inline-grid;place-items:center;color:#fff;font-size:.86rem;font-weight:700}
 .b0{background:#1E6B43}.b1{background:#2A5D8C}.b2{background:#8A5A00}.b3{background:#94304F}.b4{background:#5D4A8C}
 .saving{opacity:.5}
 .bhead{display:block;border:0;padding:0;white-space:nowrap;font-size:.86rem;color:var(--k-ink);text-decoration:underline;text-underline-offset:3px}
 .bhead:hover{background:none}
 .bpop{position:absolute;z-index:12;display:none;background:var(--k-sheet);border:1px solid var(--k-line-2);border-radius:6px;min-width:260px;max-width:330px;padding:4px;box-shadow:0 12px 28px -14px rgba(14,26,20,.5)}
 .bpop.show{display:block}
 .bpophd{padding:8px 10px;font-size:.9rem;color:var(--k-ink-2)}
 .bpopitem{display:flex;gap:10px;align-items:center;width:100%;text-align:left;border:0;padding:8px 10px}
 .bpopitem .bl{display:block;font-size:.86rem;font-weight:400;color:var(--k-ink-2)}
 .bpopitem.cur{background:var(--k-paper-2)}
 .bpop a{display:block;padding:9px 10px;border-top:1px solid var(--k-line);margin-top:4px;font-size:.92rem}
 .cdwrap{white-space:nowrap;color:var(--k-ink-2)}
 .cdays{width:3.4em;text-align:right;padding:5px 7px;font-family:var(--k-mono);background:none;border-color:var(--k-line)}
 .cdays:hover,.cdays:focus{background:var(--k-sheet);border-color:var(--k-ink-2)}
 .cdays.bad{border-color:var(--k-bad)!important}
 .phbtn{border-color:transparent;padding:4px 6px;font-family:var(--k-mono);font-weight:400;font-size:.92rem}
 .phbtn.add{font-family:inherit;font-weight:600;color:var(--k-bad);border-color:var(--k-line-2)}
 .c-act{white-space:nowrap}
 .sendbtn,.paybtn,.nbills{padding:5px 11px;font-size:.92rem}
 .nbills{display:inline-block;border:1px solid var(--k-line-2);border-radius:6px;text-decoration:none;font-weight:600}
 .exclbtn{border-color:transparent;padding:5px 8px;font-size:.92rem;font-weight:500;color:var(--k-ink-2)}
 .msgprev{white-space:pre-wrap;border-top:1px solid var(--k-line);padding:12px 0;line-height:1.5;max-height:50vh;overflow:auto}
 .modalbox input,.modalbox textarea{width:100%;box-sizing:border-box}
 .mwho{font-weight:700;margin-bottom:10px} .mbtns{margin-top:18px;display:flex;gap:8px;justify-content:flex-end}
 .catchband,.flash{border-left:3px solid var(--k-warn);background:var(--k-warn-bg);padding:12px 16px;margin:0 0 20px;line-height:1.7}
 .catchband{display:none}
 .cbsend,.cbskip{margin-left:8px;padding:5px 13px}
 .skipbtn{padding:2px 9px;font-size:.88rem;margin-left:6px}
 /* Below 760px each party becomes an entry of its own: name and balance on
    top, every field labelled, nothing hidden behind a sideways scrollbar. */
 @media (max-width:760px){
   #ptable,#ptable tbody{display:block}
   #ptable tr:not([data-name]){display:none}
   #ptable tr[data-name]{display:block;border-bottom:1px solid var(--k-ink);padding:10px 0}
   #ptable tr[data-name]:hover td{background:none}
   #ptable td,#ptable .c-rem{display:flex;width:auto;align-items:center;justify-content:space-between;gap:14px;border:0;padding:5px 0;text-align:right}
   #ptable td::before{content:attr(data-label);color:var(--k-ink-2);font-size:.92rem;font-family:var(--k-sans);font-weight:400}
   #ptable td.c-party{display:block;text-align:left}
   #ptable td.c-party::before{display:none}
   #ptable td.c-act{justify-content:flex-start;gap:8px;flex-wrap:wrap}
   #ptable td.c-act::before{display:none}
   .cb{width:24px;height:24px}
   .bchip,.phbtn{padding-right:0}
   .bar{position:static}
   .phead .big{font-size:2.7rem}
 }
"""

TODAY = """
 .hd{color:var(--k-ink-2)}
 .synp{display:inline-block;font-size:.9rem;color:var(--k-ink-2)}
 .synp.stale{color:var(--k-warn);font-weight:600}
 .day{display:grid;grid-template-columns:minmax(0,1fr) 320px;gap:48px;align-items:start}
 @media(max-width:960px){.day{grid-template-columns:1fr;gap:0}}
 .sec{margin-top:28px} .sec h2{margin:0}
 .sec .sub{margin:2px 0 8px}
 .clist{border-top:2px solid var(--k-ink)}
 .sec h2+.clist,.sec h2+.card{margin-top:8px}
 .crow{display:flex;gap:14px;align-items:center;padding:11px 0;border-bottom:1px solid var(--k-line);flex-wrap:wrap}
 .crank{width:26px;align-self:stretch;flex-shrink:0;color:var(--k-ink-2);display:flex;align-items:center;border-right:4px double var(--k-margin);margin:-11px 0}
 .cmain{flex:1;min-width:150px}
 .cmain .nm{font-weight:650;font-size:1.05rem}
 .cmain .mt{color:var(--k-ink-2);font-size:.9rem;font-variant-numeric:tabular-nums}
 .drow .cmain .mt{color:var(--k-ink)}
 .cmain .mt .late{margin:0}
 .camt{font-size:1.02rem}
 .cacts{display:flex;gap:6px;flex-shrink:0}
 .cacts a,.cacts button{font-size:.92rem;font-weight:600;padding:6px 12px;border-radius:6px;text-decoration:none;border:1px solid var(--k-line-2);background:none;color:var(--k-ink)}
 .cacts a:hover,.cacts button:hover{background:var(--k-paper-2);border-color:var(--k-ink-2)}
 .cacts .rem{border-color:var(--k-ink)}
 .crow:first-child .cacts .rem{background:var(--k-ink);color:var(--k-paper)}
 .cacts .warn{color:var(--k-bad)}
 @media(max-width:600px){.crow{display:grid;grid-template-columns:30px 1fr auto;gap:8px 12px}
  .crank{grid-row:1/3} .crow .cmain{min-width:0} .cacts{grid-column:2/-1} .drow{grid-template-columns:8px 1fr}}
 .kdot{width:8px;height:8px;border-radius:50%;flex-shrink:0;background:var(--k-ink-2)}
 .kdot.setup,.kdot.post_failed{background:var(--k-bad)}.kdot.promise_broken{background:var(--k-warn)}
 /* The day's figures as a statement: name on the left, figure on the right. */
 .hero{border-top:2px solid var(--k-ink)}
 .hcard{display:grid;grid-template-columns:1fr auto;align-items:baseline;gap:0 14px;padding:11px 0;border-bottom:1px solid var(--k-line)}
 .hcard .l{font-weight:600}
 .hcard .n{font-size:1.5rem;font-weight:700;font-stretch:75%;font-variant-numeric:tabular-nums;line-height:1.1}
 .hcard .s{grid-column:1/-1;color:var(--k-ink-2);font-size:.9rem}
 .hcard .up{color:var(--k-good);font-weight:600} .hcard .dn{color:var(--k-bad);font-weight:600}
 .side{padding-top:28px}
 .xline{display:block;text-decoration:none;border-left:3px solid var(--k-warn);background:var(--k-warn-bg);padding:11px 16px}
 .setup{display:flex;align-items:center;gap:16px;text-decoration:none;border-left:3px solid var(--k-ink);background:var(--k-paper-2);padding:12px 16px;margin:0 0 24px}
 .setup span{flex:1} .setup b{display:block} .setup i{font-style:normal;font-weight:600;text-decoration:underline;text-underline-offset:3px}
 .sk i{display:block;height:52px;border-bottom:1px solid var(--k-line)}
 .anrow{display:flex;gap:10px;align-items:center;padding:10px 0;border-bottom:1px solid var(--k-line);flex-wrap:wrap}
 .anmain{flex:1;min-width:120px} .anmain .nm{font-weight:600} .anmain .mt{color:var(--k-ink-2);font-size:.9rem}
 input.aninp:not([type=checkbox]){width:150px;font-family:var(--k-mono)}
 .saved{color:var(--k-good);font-weight:700}
"""

TIMELINE = """
 .tl{border-top:2px solid var(--k-ink);max-height:340px;overflow:auto;margin-bottom:22px}
 .tl-row{display:flex;gap:12px;align-items:flex-start;padding:8px 0;border-bottom:1px solid var(--k-line);font-size:.95rem}
 .tl-when{color:var(--k-ink-2);font-variant-numeric:tabular-nums;white-space:nowrap;width:82px;flex:none}
 .tl-dot{width:8px;height:8px;border-radius:50%;flex:none;margin-top:7px;background:var(--k-line-2)}
 .tl-dot.bill{background:var(--k-ink)}.tl-dot.money{background:var(--k-good)}.tl-dot.tap,.tl-dot.promise{background:var(--k-warn)}
 .tl-txt{flex:1;min-width:0}
 .tl-more{color:var(--k-ink-2);font-size:.9rem;padding:8px 0}
"""

PARTY = """
 .tablewrap th.n+th:not(.n),.tablewrap td.n+td:not(.n){padding-left:28px}
 .back{display:inline-block;margin-bottom:12px;color:var(--k-ink-2);text-decoration:none;font-weight:600}
 .back:hover{color:var(--k-ink)}
 .remrow{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;padding:14px 0;border-top:1px solid var(--k-line)}
 .remrow:first-child{border-top:0;padding-top:0}
 .remrow>div{flex:1 1 320px}
 #remhint{margin:-8px 0 14px}
 .setrow{display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding:12px 0;border-top:1px solid var(--k-line)}
 .setrow label{margin:0;min-width:110px}
 .setrow input:not([type=checkbox]){width:80px;text-align:right;font-family:var(--k-mono)}
 .tablewrap{overflow-x:auto}
 .foldsec{border-top:2px solid var(--k-ink);margin:28px 0 0}
 .foldsec>summary{cursor:pointer;list-style:none;padding:12px 0;font-weight:700;font-stretch:75%;font-size:1.3rem;display:flex;justify-content:space-between;align-items:center}
 .foldsec>summary::-webkit-details-marker{display:none}
 .foldsec>summary::after{content:"Show";font-size:.95rem;font-stretch:100%;font-weight:600;color:var(--k-ink-2)}
 .foldsec[open]>summary::after{content:"Hide"}
 .foldsec .card{border-top:1px solid var(--k-line)}
 .ntbtn{padding:5px 11px;font-size:.92rem;font-weight:600;border-radius:6px;white-space:nowrap}
 .ntbtn.ntdel{color:var(--k-bad)}
 .ntbtn.ntadd,.ntbtn.ntpay{margin-left:10px;vertical-align:middle;font-stretch:100%}
 .pactions{display:flex;gap:8px;margin:12px 0 0;flex-wrap:wrap}
 .modalbox{display:flex;flex-direction:column;overflow:hidden}
 .modalbox>.scroll{overflow-y:auto;margin:0 -24px;padding:0 24px;min-height:0}
 .mbtns{display:flex;justify-content:flex-end;gap:10px;margin-top:20px}
 /* The legal card: one heading, one sentence, one row of buttons. */
 .lcard{margin-bottom:18px;padding:16px 18px}
 .lhead{font-weight:700;font-size:1.1rem;margin-bottom:5px}
 .lstep{display:flex;gap:12px;padding:11px 0;border-top:1px solid var(--k-line)}
 .lstep:first-child{border-top:0;padding-top:2px}
 .ln{flex:none;width:20px;font-weight:700;color:var(--k-ink-2)}
 .lsh{font-weight:700}
 .lst{color:var(--k-ink-2);font-size:.92rem;line-height:1.5;margin-top:2px}
 .lmore{margin-top:14px;border-top:1px solid var(--k-line);padding-top:12px}
 .lmore summary{cursor:pointer;font-size:.92rem}
 .chips{display:flex;gap:4px 14px;flex-wrap:wrap}
 .chip.next{color:var(--k-ink);font-weight:700;text-decoration:underline;text-underline-offset:3px}
"""

PAYMENTS = """
 .cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:12px 48px;margin-top:14px}
 .colp{min-width:0}
 .card.pad0{padding:0}
 .prow{display:flex;gap:12px;align-items:flex-start;flex-wrap:wrap;padding:12px 0;border-bottom:1px solid var(--k-line)}
 .pmain{flex:1;min-width:180px}
 .cnt{color:var(--k-ink-2);font-weight:600;margin-left:4px}
 .postnote{color:var(--k-ink-2);font-size:.9rem;margin:2px 0 8px}
 .said{color:var(--k-ink-2);font-size:.92rem;margin-top:3px;line-height:1.45}
 .meta{color:var(--k-ink-2);font-size:.9rem;margin-top:3px;font-variant-numeric:tabular-nums}
 .pacts{display:flex;flex-direction:column;gap:6px;flex-shrink:0}
 .mini{padding:6px 12px;font-size:.92rem}
 .cfbox select,.cfbox input[type=date]{width:100%;box-sizing:border-box}
 .cfparty{border-bottom:1px solid var(--k-line);padding:8px 0;font-weight:650;margin-bottom:6px}
 .cfparty:empty{display:none}
"""

REMINDERS = BASE + NAV + """
 .wrap{max-width:940px}
 .card{border-top:2px solid var(--k-ink);padding:18px 0;margin:28px 0 0}
 .card h3{margin:0 0 12px}
 .row{display:flex;align-items:center;gap:12px;margin:10px 0;flex-wrap:wrap}
 .row>label{min-width:180px;margin:0}
 #setmsg,#simplemsg,#batchmsg{color:var(--k-good);font-weight:600}
 .btn2,.brm,.calhead button{background:none;color:var(--k-ink);border-color:var(--k-line-2)}
 .btn2:hover,.brm:hover,.calhead button:hover{background:var(--k-paper-2);border-color:var(--k-ink-2)}
 .brm{color:var(--k-bad);padding:7px 11px} .bprev{padding:7px 12px}
 .calwrap{max-width:360px}
 .calhead{display:flex;align-items:center;justify-content:space-between;margin:14px 0 10px}
 .calhead button{padding:4px 12px}
 .calhead span{font-size:1.3rem;font-weight:700;font-stretch:75%}
 .calgrid{display:grid;grid-template-columns:repeat(7,1fr);border-top:1px solid var(--k-line)}
 .dow{text-align:center;font-size:.88rem;color:var(--k-ink-2);padding:8px 0}
 .calrule{grid-column:1/-1;border-bottom:1px solid var(--k-line)}
 .day{text-align:center;padding:9px 0;border-radius:6px;cursor:pointer;font-variant-numeric:tabular-nums}
 .day:hover{background:var(--k-paper-2)}
 .day.today{box-shadow:inset 0 0 0 2px var(--k-ink);font-weight:700}
 .day.hol{background:var(--k-bad);color:var(--k-paper);font-weight:700}
 .day.past{color:var(--k-line-2)}
 .day.past,.day.blank{cursor:default}
 .day.past:hover,.day.blank:hover{background:none}
 .holist{margin-top:14px;font-size:.92rem;color:var(--k-ink-2);max-width:360px}
 .holchip{display:inline-block;color:var(--k-bad);font-weight:600;margin:4px 12px 0 0}
 .msgprev{white-space:pre-wrap;border-top:1px solid var(--k-line);padding:12px 0;line-height:1.5;max-height:50vh;overflow:auto}
 /* On a narrow screen the fixed columns scroll sideways inside the list
    instead of squashing or spilling off the page. */
 #batchlist{overflow-x:auto}
 .batch-headers,.brow{display:flex;gap:10px;align-items:center;min-width:760px;padding:8px 0;border-bottom:1px solid var(--k-line)}
 .batch-headers{font-weight:600;font-size:.88rem;color:var(--k-ink-2)}
 .hcol-num,.bnum{width:24px;flex-shrink:0;font-weight:700}
 .hcol-name,.bname{flex:1;min-width:120px} .hcol-lang,.blang{width:110px} .hcol-upi,.bupi{width:170px} .hcol-time,.btime{width:96px}
 .hcol-disc,.bdisc-wrap{width:90px} .bdisc-wrap{display:inline-flex;align-items:center;gap:4px} .bdisc{width:52px}
 .hcol-acts,.bacts{width:130px;display:inline-flex;gap:6px;justify-content:flex-end}
 .pct{color:var(--k-ink-2)}
 details.adv>summary,details.guide summary{cursor:pointer;font-weight:650}
 details.adv>summary{font-size:1.15rem}
 .guide{color:var(--k-ink-2);font-size:.95rem;line-height:1.6}
"""

# Desktop apps already installed paint every page with their own theme sheet, all !important and
# written for the old cards and pills. These hold the ruled look under it; the colours still follow
# light and dark by themselves. Goes last on a page.
HOLD = """
 html body :is(.card,.hcard,.clist,.tl,.foldsec,.prow,.brow,table,th){background:none!important}
 html body .card.lcard{background:var(--k-bad-bg)!important}
 html body table th{border-bottom-color:var(--k-line)!important}
 html body :is(table,.card,.clist,.hero,.tl,.foldsec){border-top-color:var(--k-ink)!important}
 html body :is(.late,.latechip,.tag,.chip,.synp){background:none!important;border:0!important}
 html body :is(.late,.latechip,.tag.due,.chip.bad,.od){color:var(--k-bad)!important}
 html body #ptable .c-rem{border-right-color:var(--k-margin)!important}
 html body :is(.topnav a,.back,.setup,.xline,.plink,.nbills,.hd){color:var(--k-ink)!important}
 html body .topnav a:not(.on){color:var(--k-ink-2)!important}
 html body .topnav a.on{background:none!important;border-color:var(--k-ink)!important}
 html body .subtabs button{background:none!important;border-color:transparent!important;color:var(--k-ink-2)!important}
 html body .subtabs button.on{background:none!important;border-bottom-color:var(--k-ink)!important;color:var(--k-ink)!important}
 html body :is(.bchip,.bhead,.phbtn,.exclbtn){background:none!important;border-color:transparent!important}
 html body :is(.bchip,.bhead,.phbtn):hover{background:var(--k-paper-2)!important}
 html body .bno{color:#fff!important}
 html body .cdays{background:none!important}
 html body .phbtn.add{color:var(--k-bad)!important}
 html body :is(.sendbtn,.paybtn,.nbills,.ntbtn,button.ghost,button.danger,.btn2,.cacts a,.cacts button){background:none!important;border-color:var(--k-line-2)!important}
 html body :is(.cacts .rem){color:var(--k-ink)!important}
 html body :is(button.primary,.cbsend,.crow:first-child .cacts .rem){background:var(--k-ink)!important;border-color:var(--k-ink)!important;color:var(--k-paper)!important}
"""
