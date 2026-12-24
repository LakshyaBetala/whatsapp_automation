"""The look every owner page shares: the original ASVA one (warm page, white cards, green buttons).

The desktop app's Blue, Midnight and Steel themes repaint these pages by class name (THEME in
desktop/renderer/index.html), so keep the class names, or a page goes half dark. Colours sit in
--k- names, which never meet the phone and team skins' own, and follow light and dark by themselves.
"""

_LIGHT_DARK = {
    "paper": ("#F7F6F3", "#141b19"), "paper-2": ("#F4F4F1", "#2a3533"), "sheet": ("#FFFFFF", "#1e2829"),
    "ink": ("#2F3437", "#E6ECE8"), "ink-2": ("#6B6A66", "#A3B2AB"),
    "line": ("#EAEAEA", "#33403F"), "line-2": ("#D9D8D4", "#4A5A57"),
    "good": ("#0A7D33", "#7FE0A6"), "bad": ("#9F2F2D", "#FF9E95"), "warn": ("#8A5C00", "#F0D68A"),
    "good-bg": ("#EDF3EC", "#17351F"), "bad-bg": ("#FDEBEC", "#3B201E"), "warn-bg": ("#FBF3DB", "#38311F"),
    "link": ("#1F6C9F", "#8AC6F0"),
    # the money bar: not late, up to a month, up to three, older
    "b0": ("#2E9E5B", "#4FBF7E"), "b1": ("#E9B949", "#E0B64E"), "b2": ("#E07B39", "#E58A4E"), "b3": ("#C0392B", "#E0665A"),
}
TOKENS = (
    '\n @font-face{font-family:"Anek";src:url("/admin/font.woff2") format("woff2");font-weight:400 800;font-stretch:75% 100%;font-display:swap}'
    "\n html{color-scheme:light;--k-act:#0A7D33;--k-act-2:#086B2B;--k-on-act:#FFFFFF;"
    + "".join(f"--k-{k}:{light};" for k, (light, _) in _LIGHT_DARK.items())
    + '--k-sans:"Anek","Segoe UI Variable Text","Segoe UI",-apple-system,"Nirmala UI",Roboto,system-ui,sans-serif}'
    + "\n @supports (color:light-dark(#000,#fff)){html{"
    + "".join(f"--k-{k}:light-dark({light},{dark});" for k, (light, dark) in _LIGHT_DARK.items()) + "}}\n")

# The parts the pages have in common. Page styles come after this and may refine it.
BASE = TOKENS + """
 body{font-family:var(--k-sans);font-size:16.5px;line-height:1.45;-webkit-font-smoothing:antialiased;margin:0;background:var(--k-paper);color:var(--k-ink)}
 .wrap{max-width:1240px;margin:0 auto;padding:22px clamp(14px,2vw,24px) 56px}
 h1,.hi{font-size:2rem;font-weight:700;letter-spacing:-.02em;line-height:1.15;margin:0 0 2px;text-wrap:balance}
 h2{font-size:1.35rem;font-weight:700;letter-spacing:-.01em;margin:32px 0 10px;line-height:1.25}
 h3{font-size:1.2rem;font-weight:700;margin:0 0 6px;line-height:1.25}
 .muted,.sub{color:var(--k-ink-2);font-size:1rem}
 .hint{color:var(--k-ink-2);font-size:.95rem;line-height:1.5;margin-top:6px;max-width:46rem}
 a{color:var(--k-link);text-underline-offset:3px}
 button{font:inherit;font-weight:600;background:var(--k-act);color:var(--k-on-act);border:1px solid var(--k-act);border-radius:10px;padding:9px 16px;cursor:pointer;transition:background 140ms}
 button:hover{background:var(--k-act-2)}
 button:active{transform:scale(.98)}
 input,select,textarea{font:inherit;color:var(--k-ink);background:var(--k-sheet);border:1px solid var(--k-line-2);border-radius:10px;padding:9px 12px}
 input[type=checkbox]{accent-color:var(--k-act);width:18px;height:18px;margin:0;cursor:pointer}
 label{display:block;font-size:.9rem;color:var(--k-ink-2);margin:14px 0 5px;font-weight:600}
 :focus-visible{outline:2px solid var(--k-act);outline-offset:2px}
 .card,.tablewrap,.clist,.tl,.foldsec{background:var(--k-sheet);border:1px solid var(--k-line);border-radius:16px}
 .card{padding:20px 22px}
 .card .card,.card .tablewrap,.foldsec .card,.foldsec .tablewrap{border:0;padding:0}
 table{width:100%;border-collapse:collapse;background:transparent}
 th,td{padding:12px 14px;text-align:left;border-bottom:1px solid var(--k-line);font-size:1rem}
 th{color:var(--k-ink-2);font-weight:500;font-size:.92rem}
 tr:last-child td{border-bottom:0}
 td.n,th.n{text-align:right}
 td.n,.amt,.camt,.num{font-variant-numeric:tabular-nums;white-space:nowrap}
 .amt,.camt{font-weight:700}
 /* The one headline of the money pages, and the bar that says how late the money is. */
 .shop{font-weight:600;font-size:1.05rem;color:var(--k-ink-2)}
 h1.money{font-size:clamp(2.5rem,5.2vw,3.5rem);letter-spacing:-.03em;line-height:1.08;font-variant-numeric:tabular-nums;margin:2px 0 0}
 .count{font-size:1.1rem;color:var(--k-ink-2)} .count b{color:var(--k-ink);font-variant-numeric:tabular-nums}
 .mbar{display:flex;gap:4px;height:22px;margin:18px 0 6px}
 .mbar i{flex:1 1 0;min-width:8px;border-radius:5px;transition:opacity 160ms}
 .mbar i:first-child{border-radius:11px 5px 5px 11px} .mbar i:last-child{border-radius:5px 11px 11px 5px} .mbar i:only-child{border-radius:11px}
 .mbar i.dim{opacity:.22}
 .mkey{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin-bottom:8px}
 .mkey>*{display:grid;grid-template-columns:auto 1fr;column-gap:8px;align-items:center;text-align:left;text-decoration:none;color:var(--k-ink);background:transparent;border:1px solid transparent;border-radius:12px;padding:9px 12px;font-weight:500;cursor:pointer}
 .mkey>:hover{background:var(--k-paper-2)}
 .mkey>[aria-pressed=true]{background:var(--k-sheet);border-color:var(--k-ink)}
 .mkey>:disabled,.mkey>a:not([href]){opacity:.5;cursor:default}
 .mkey i{width:11px;height:11px;border-radius:50%} .mkey span{color:var(--k-ink-2);font-size:.95rem} .mkey b{grid-column:2;font-size:1.2rem;font-variant-numeric:tabular-nums}
 .b0{background:var(--k-b0)}.b1{background:var(--k-b1)}.b2{background:var(--k-b2)}.b3{background:var(--k-b3)}
 @media(max-width:760px){.mkey{grid-template-columns:1fr 1fr;gap:4px}.mkey>*{padding:8px}}
 @media(prefers-reduced-motion:reduce){*{transition:none!important}}
 .modal,.cfback{position:fixed;inset:0;background:rgba(0,0,0,.45);align-items:center;justify-content:center;z-index:20;padding:16px}
 .modal{display:none} .modal.show{display:flex}
 .modalbox,.cfbox{background:var(--k-sheet);color:var(--k-ink);max-width:440px;width:100%;border-radius:14px;padding:20px 22px;box-sizing:border-box;max-height:88vh;overflow:auto}
"""

NAV = """
 nav.topnav{display:flex;align-items:center;gap:2px;flex-wrap:wrap;background:var(--k-sheet);border:1px solid var(--k-line);border-radius:10px;padding:6px 10px;margin:0 0 20px}
 .topnav .brand{font-weight:800;color:var(--k-good);padding:6px 12px 6px 6px;font-size:1.05rem}
 .topnav a{color:var(--k-ink-2);text-decoration:none;padding:7px 12px;border-radius:7px;font-size:.93rem;font-weight:600}
 .topnav a:hover{background:var(--k-paper-2)}
 .topnav a.on{background:var(--k-act);color:var(--k-on-act)}
 .topnav .sp{flex:1}
 /* Inside the desktop app the sidebar navigates and the app's own top bar
    carries Tally status + reload + language, so the whole in-page nav is
    hidden - no redundant strip on top of every page. */
 .in-app .topnav{display:none}
 @media(max-width:760px){nav.topnav{flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none} .topnav a,.topnav .brand{flex:none}}
 .upbanner{background:var(--k-good-bg);border:1px solid var(--k-line);border-radius:10px;padding:10px 14px;margin:0 0 14px;font-size:.93rem}
"""

SHARED = BASE + """
 .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));margin:18px 0;background:var(--k-sheet);border:1px solid var(--k-line);border-radius:16px;overflow:hidden}
 .card.kpi{padding:16px 20px;border:0;border-radius:0;background:none;box-shadow:-1px 0 0 var(--k-line)}
 .kpi .n{font-size:1.6rem;font-weight:700;letter-spacing:-.015em;line-height:1.2;font-variant-numeric:tabular-nums}
 .kpi .l{color:var(--k-ink-2);font-size:.88rem;margin-top:3px}
 .age{display:flex;align-items:center;gap:12px;margin:9px 0}
 .age .lbl{width:80px;font-size:.88rem;color:var(--k-ink-2)}
 .age .amt{width:104px;text-align:right;font-size:.88rem;font-weight:600}
 .barwrap{flex:1;height:8px;background:var(--k-paper-2);border-radius:6px;overflow:hidden}
 .barwrap>i{display:block;height:100%;background:var(--k-bad)}
 input:not([type=checkbox]){width:100%;box-sizing:border-box}
 button.ghost,.ntbtn{background:var(--k-sheet);color:var(--k-ink);border:1px solid var(--k-line-2)}
 button.ghost:hover,.ntbtn:hover{background:var(--k-paper-2)}
 button.danger{background:#C0392B;border-color:#C0392B}
 button.danger:hover{background:#A93226}
 .okmsg{color:var(--k-good);font-weight:600;margin-left:10px}
 .empty{color:var(--k-ink-2);padding:20px 16px;line-height:1.5}
 .tag,.chip{display:inline-block;font-size:.8rem;font-weight:600;white-space:nowrap;border-radius:6px;padding:2px 8px;background:var(--k-paper-2);color:var(--k-ink-2)}
 .tag.ok,.chip.due{background:var(--k-good-bg);color:var(--k-good)}
 .tag.warn,.chip.over,.chip.wait{background:var(--k-warn-bg);color:var(--k-warn)}
 .tag.due,.chip.bad{background:var(--k-bad-bg);color:var(--k-bad)}
 .late,.latechip{color:var(--k-bad);font-weight:600}
 .latechip{font-size:.88rem;margin-left:8px}
 .flash{max-height:0;overflow:hidden;opacity:0;transition:opacity .2s;background:var(--k-good-bg);color:var(--k-good);border-radius:10px;font-weight:600;padding:0 14px}
 .flash[style]{max-height:none;opacity:1;padding:12px 16px;margin:0 0 18px}
 .flash.on{max-height:90px;opacity:1;padding:11px 14px;margin-top:12px}
""" + NAV

PARTIES = BASE + NAV + """
 body{max-width:1320px;margin:0 auto;padding:20px clamp(12px,1.6vw,24px) 56px}
 button{background:var(--k-sheet);color:var(--k-ink);border-color:var(--k-line-2)}
 button:hover{background:var(--k-paper-2)}
 button.primary,.cbsend{background:var(--k-act);color:var(--k-on-act);border-color:var(--k-act)}
 button.primary:hover,.cbsend:hover{background:var(--k-act-2)}
 .phead{position:relative} .phead .hint{margin:0}
 @media(min-width:761px){.phead .hint{position:absolute;right:0;top:2px}}
 #todaycard{display:none;background:var(--k-bad-bg);border-radius:12px;padding:12px 16px;margin:14px 0 0}
 .subtabs{display:inline-flex;gap:4px;max-width:100%;overflow-x:auto;border-radius:12px;background:var(--k-paper-2);padding:4px;margin:18px 0 2px}
 .subtabs button{border:0;border-radius:9px;padding:7px 15px;background:transparent;color:var(--k-ink-2);white-space:nowrap}
 .subtabs button.on{background:var(--k-act);color:var(--k-on-act)}
 .bar{position:sticky;top:0;background:var(--k-paper);padding:10px 0;display:flex;gap:8px;align-items:center;z-index:3;flex-wrap:wrap}
 input[type=search]{flex:1;min-width:180px}
 #msg{color:var(--k-good);font-weight:600} #msg:empty{display:none}
 .more{position:relative}
 .more summary{list-style:none;cursor:pointer;padding:9px 16px;border:1px solid var(--k-line-2);border-radius:8px;background:var(--k-sheet);font-weight:600}
 .more summary::-webkit-details-marker{display:none}
 .more .menu{position:absolute;right:0;top:calc(100% + 6px);z-index:5;background:var(--k-sheet);border:1px solid var(--k-line-2);border-radius:10px;padding:6px;min-width:260px;box-shadow:0 8px 24px rgba(0,0,0,.12)}
 .more .menu button{display:block;width:100%;text-align:left;border:0}
 .tablewrap{overflow-x:auto}
 .none{padding:22px 16px;color:var(--k-ink-2)} .none button{margin-left:8px;padding:5px 11px}
 #ptable td,#ptable th{padding:9px 10px;vertical-align:middle}
 #ptable tr[data-name]:hover td{background:var(--k-paper-2)}
 #ptable .c-rem{width:44px;padding:9px 12px 9px 18px}
 /* Reminders on or off, as a phone shows it. */
 .cb{appearance:none;position:relative;width:42px!important;height:25px!important;border:0!important;border-radius:13px!important;padding:0!important;background:var(--k-line-2)!important;transition:background 140ms;vertical-align:middle}
 .cb::before{content:"";position:absolute;top:3px;left:3px;width:19px;height:19px;border-radius:50%;background:#fff;transition:transform 140ms}
 .cb:checked{background:var(--k-act)!important} .cb:checked::before{transform:translateX(17px)}
 .cb:disabled{opacity:.45;cursor:default}
 #ptable th.r,#ptable td.r{text-align:right}
 .c-party{min-width:170px}
 .plink{font-weight:600;font-size:1.1rem;text-decoration:none;color:var(--k-ink)}
 .plink:hover{text-decoration:underline}
 .c-party small{display:block;color:var(--k-ink-2);font-size:.92rem;margin-top:1px}
 .c-party small.hot{color:var(--k-bad)}
 .c-party .noff{display:none}
 tr:has(.cb:not(:checked)) .nx{display:none}
 tr:has(.cb:not(:checked)) .noff{display:block}
 .od{color:var(--k-bad);white-space:nowrap;font-variant-numeric:tabular-nums}
 /* Batch and credit days read as text until touched: a small arrow and a box say they can be changed. */
 .bchip{display:inline-flex;align-items:center;gap:6px;padding:5px 9px;font-weight:500;font-size:.92rem;max-width:150px;white-space:nowrap}
 .bchip span{overflow:hidden;text-overflow:ellipsis}
 .bchip::after{content:"";flex:none;border:4px solid transparent;border-top-color:currentColor;margin-top:4px;opacity:.55}
 .bchip .bno{display:none}
 .bno{flex:none;width:22px;height:22px;border-radius:50%;display:inline-grid;place-items:center;background:var(--k-good-bg);color:var(--k-good);font-size:.82rem;font-weight:700}
 .saving{opacity:.5}
 .bpop{position:absolute;z-index:12;display:none;background:var(--k-sheet);border:1px solid var(--k-line-2);border-radius:10px;min-width:250px;max-width:330px;padding:6px;box-shadow:0 8px 24px rgba(0,0,0,.16)}
 .bpop.show{display:block}
 .bpophd{padding:6px 10px;font-size:.88rem;color:var(--k-ink-2)}
 .bpopitem{display:flex;gap:10px;align-items:center;width:100%;text-align:left;border:0;padding:8px 10px}
 .bpopitem .bl{display:block;font-size:.83rem;font-weight:400;color:var(--k-ink-2)}
 .bpopitem.cur{background:var(--k-paper-2)}
 .bpop a{display:block;padding:9px 10px;border-top:1px solid var(--k-line);margin-top:4px;font-size:.9rem}
 .cdwrap{white-space:nowrap}
 .cdays{width:2.6em;text-align:center;padding:5px 6px;font-size:.92rem;font-variant-numeric:tabular-nums}
 .cdays.bad{border-color:var(--k-bad)!important}
 .phbtn{padding:5px 9px;font-weight:500;font-size:1rem;font-variant-numeric:tabular-nums;background:transparent;border-color:transparent;color:var(--k-ink)}
 .phbtn.add{font-weight:600;background:var(--k-bad-bg);color:var(--k-bad)}
 .c-act{white-space:nowrap}
 .sendbtn,.paybtn,.nbills,.exclbtn{padding:5px 11px;font-size:.92rem}
 .sendbtn{color:var(--k-good);border-color:var(--k-act)}
 .nbills{display:inline-block;border:1px solid var(--k-line-2);border-radius:8px;text-decoration:none;font-weight:600}
 .exclbtn{font-weight:500;color:var(--k-ink-2);border-color:transparent;background:none;padding:5px 6px}
 .msgprev{white-space:pre-wrap;background:var(--k-paper);border:1px solid var(--k-line);border-radius:8px;padding:12px;line-height:1.5;max-height:50vh;overflow:auto}
 .modalbox input,.modalbox textarea{width:100%;box-sizing:border-box}
 .mwho{font-weight:700;margin-bottom:10px} .mbtns{margin-top:18px;display:flex;gap:8px;justify-content:flex-end}
 .catchband,.flash{background:var(--k-warn-bg);color:var(--k-warn);border-radius:12px;padding:12px 16px;margin:0 0 14px;line-height:1.7}
 .catchband{display:none}
 .cbsend,.cbskip{margin-left:8px;padding:6px 14px}
 .skipbtn{padding:2px 9px;font-size:.85rem;margin-left:6px}
 /* Below 760px each party becomes a card of its own: name and balance on top,
    every field labelled, nothing hidden behind a sideways scrollbar. */
 @media (max-width:760px){
   .tablewrap{background:none!important;border:0}
   #ptable,#ptable tbody{display:block}
   #ptable tr:not([data-name]){display:none}
   #ptable tr[data-name]{display:flex;flex-direction:column;background:var(--k-sheet);border:1px solid var(--k-line);border-radius:12px;margin:10px 0;padding:8px 14px}
   #ptable tr[data-name]:hover td{background:none!important}
   #ptable td,#ptable .c-rem{display:flex;width:auto;align-items:center;justify-content:space-between;gap:14px;border:0;padding:5px 0;text-align:right}
   #ptable td::before{content:attr(data-label);color:var(--k-ink-2);font-size:.9rem;font-weight:400}
   #ptable td.c-party{order:-1;display:block;text-align:left}
   #ptable td.c-party::before{display:none}
   #ptable td.c-act{justify-content:flex-start;gap:8px;flex-wrap:wrap}
   #ptable td.c-act::before{display:none}
      .bar{position:static}
 }
"""

TODAY = """
 .hd{color:var(--k-ink-2)}
 .synp{color:var(--k-ink-2)} .synp.stale{color:var(--k-warn);font-weight:600}
 .day{display:grid;grid-template-columns:minmax(0,1fr) 300px;gap:24px;align-items:start}
 @media(max-width:900px){.day{grid-template-columns:1fr;gap:0}}
 .sec{margin-top:22px} .sec h2{margin:0}
 .sec .sub{margin:1px 0 10px}
 .sec h2+.clist,.sec h2+.card{margin-top:10px}
 .crow{display:flex;gap:12px;align-items:center;padding:14px 18px;border-bottom:1px solid var(--k-line);flex-wrap:wrap}
 .crow:last-child{border-bottom:0}
 .crank{width:18px;flex-shrink:0;color:var(--k-ink-2);font-size:.88rem;font-weight:600}
 .cmain{flex:1;min-width:150px}
 .cmain .nm{font-weight:600;font-size:1.1rem}
 .cmain .mt{color:var(--k-ink-2);font-size:.95rem;font-variant-numeric:tabular-nums}
 .cacts{display:flex;gap:7px;flex-shrink:0}
 .cacts a,.cacts button{font-size:.97rem;font-weight:600;padding:7px 13px;border-radius:8px;text-decoration:none;border:1px solid var(--k-line-2);background:var(--k-sheet);color:var(--k-ink)}
 .cacts a:hover,.cacts button:hover{background:var(--k-paper-2)}
 .cacts .rem{background:var(--k-act);border-color:var(--k-act);color:var(--k-on-act)}
 .cacts .rem:hover{background:var(--k-act-2)}
 .cacts .warn{background:var(--k-warn-bg);border-color:transparent;color:var(--k-warn)}
 @media(max-width:600px){.crow{display:grid;grid-template-columns:18px 1fr auto;gap:8px 10px}
  .crow .cmain{min-width:0} .cacts{grid-column:2/-1} .drow{grid-template-columns:8px 1fr}}
 .kdot{width:8px;height:8px;border-radius:50%;flex-shrink:0;background:var(--k-ink-2)}
 .kdot.setup,.kdot.post_failed{background:var(--k-bad)}.kdot.promise_broken{background:var(--k-warn)}
 /* The day's figures in one card, a line each, instead of four boxes. */
 .hero{background:var(--k-sheet);border:1px solid var(--k-line);border-radius:16px;overflow:hidden}
 .hcard{padding:13px 18px;border-bottom:1px solid var(--k-line)} .hcard:last-child{border-bottom:0}
 .hcard .l{color:var(--k-ink-2);font-size:.97rem}
 .hcard .n{font-size:1.5rem;font-weight:700;letter-spacing:-.01em;font-variant-numeric:tabular-nums;line-height:1.3}
 .hcard .s{color:var(--k-ink-2);font-size:.92rem}
 .hcard.accent{background:var(--k-good-bg)}
 .hcard .up{color:var(--k-good);font-weight:600} .hcard .dn{color:var(--k-bad);font-weight:600}
 .side{padding-top:22px}
 .xline{display:block;text-decoration:none;background:var(--k-warn-bg);color:var(--k-warn);border-radius:12px;padding:12px 16px}
 .setup{display:flex;align-items:center;gap:16px;text-decoration:none;background:var(--k-good-bg);color:var(--k-ink);border-radius:12px;padding:12px 16px;margin:0 0 20px}
 .setup span{flex:1} .setup b{display:block} .setup i{font-style:normal;font-weight:600;background:var(--k-act);color:var(--k-on-act);border-radius:8px;padding:8px 14px}
 .sk i{display:block;height:54px;border-radius:12px;background:var(--k-paper-2);margin-bottom:10px}
 .anrow{display:flex;gap:10px;align-items:center;padding:10px 0;border-bottom:1px solid var(--k-line);flex-wrap:wrap}
 .anmain{flex:1;min-width:120px} .anmain .nm{font-weight:600} .anmain .mt{color:var(--k-ink-2);font-size:.88rem}
 input.aninp:not([type=checkbox]){width:150px}
 .saved{color:var(--k-good);font-weight:700}
"""

TIMELINE = """
 .tl{padding:6px 16px;max-height:340px;overflow:auto;margin-bottom:22px}
 .tl-row{display:flex;gap:12px;align-items:flex-start;padding:8px 0;border-bottom:1px solid var(--k-line);font-size:.92rem}
 .tl-row:last-child{border-bottom:0}
 .tl-when{color:var(--k-ink-2);font-variant-numeric:tabular-nums;white-space:nowrap;width:82px;flex:none}
 .tl-dot{width:8px;height:8px;border-radius:50%;flex:none;margin-top:7px;background:var(--k-line-2)}
 .tl-dot.bill{background:var(--k-ink)}.tl-dot.money{background:var(--k-good)}.tl-dot.tap,.tl-dot.promise{background:var(--k-warn)}
 .tl-txt{flex:1;min-width:0}
 .tl-more{color:var(--k-ink-2);font-size:.88rem;padding:8px 0}
"""

PARTY = """
 .back{display:inline-block;margin-bottom:10px;text-decoration:none;font-weight:600}
 .remrow{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;padding:14px 0;border-top:1px solid var(--k-line)}
 .remrow:first-child{border-top:0;padding-top:0}
 .remrow>div{flex:1 1 320px}
 #remhint{margin:-8px 0 14px}
 .setrow{display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding:12px 0;border-top:1px solid var(--k-line)}
 .setrow label{margin:0;min-width:110px}
 .setrow input:not([type=checkbox]){width:80px;text-align:center}
 .tablewrap{overflow-x:auto}
 .foldsec{margin:18px 0 0;padding:0 20px}
 .foldsec>summary{cursor:pointer;list-style:none;padding:14px 0;font-weight:700;font-size:1.05rem;display:flex;justify-content:space-between;align-items:center}
 .foldsec>summary::-webkit-details-marker{display:none}
 .foldsec>summary::after{content:"Show";font-size:.9rem;font-weight:600;color:var(--k-ink-2)}
 .foldsec[open]>summary::after{content:"Hide"}
 .foldsec[open]{padding-bottom:14px}
 .ntbtn{padding:6px 12px;font-size:.92rem;font-weight:600;border-radius:8px;white-space:nowrap}
 .ntbtn.ntdel{color:var(--k-bad)}
 .ntbtn.ntadd,.ntbtn.ntpay{margin-left:10px;vertical-align:middle}
 .pactions{display:flex;gap:8px;margin:12px 0 0;flex-wrap:wrap}
 .modalbox{display:flex;flex-direction:column;overflow:hidden}
 .modalbox>.scroll{overflow-y:auto;margin:0 -22px;padding:0 22px;min-height:0}
 .mbtns{display:flex;justify-content:flex-end;gap:10px;margin-top:20px}
 /* The legal card: one heading, one sentence, one row of buttons. */
 .lcard{margin-bottom:18px}
 .lhead{font-weight:700;font-size:1.05rem;margin-bottom:5px}
 .lstep{display:flex;gap:12px;padding:11px 0;border-top:1px solid var(--k-line)}
 .lstep:first-child{border-top:0;padding-top:2px}
 .ln{flex:none;width:20px;font-weight:700;color:var(--k-good)}
 .lsh{font-weight:700}
 .lst{color:var(--k-ink-2);font-size:.9rem;line-height:1.5;margin-top:2px}
 .lmore{margin-top:14px;border-top:1px solid var(--k-line);padding-top:12px}
 .lmore summary{cursor:pointer;font-size:.9rem}
 .chips{display:flex;gap:6px;flex-wrap:wrap}
 .chip.next{background:var(--k-act);color:var(--k-on-act)}
"""

PAYMENTS = """
 .cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:18px;margin-top:14px}
 .colp{min-width:0}
 .card.pad0{padding:0}
 .prow{display:flex;gap:12px;align-items:flex-start;flex-wrap:wrap;padding:13px 16px;border-bottom:1px solid var(--k-line)}
 .prow:last-child{border-bottom:0}
 .pmain{flex:1;min-width:180px}
 .cnt{color:var(--k-ink-2);font-weight:600;margin-left:4px}
 .postnote{color:var(--k-ink-2);font-size:.88rem;margin:2px 0 8px}
 .said{color:var(--k-ink-2);font-size:.9rem;margin-top:3px;line-height:1.45}
 .meta{color:var(--k-ink-2);font-size:.88rem;margin-top:3px;font-variant-numeric:tabular-nums}
 .pacts{display:flex;flex-direction:column;gap:6px;flex-shrink:0}
 .mini{padding:7px 12px;font-size:.9rem}
 .cfbox select,.cfbox input[type=date]{width:100%;box-sizing:border-box}
 .cfparty{background:var(--k-paper);border:1px solid var(--k-line);border-radius:8px;padding:8px 12px;font-weight:600;margin-bottom:6px}
 .cfparty:empty{display:none}
"""

REMINDERS = BASE + NAV + """
 .wrap{max-width:940px}
 .card{margin:14px 0 0}
 .card h3{margin:0 0 12px}
 .row{display:flex;align-items:center;gap:12px;margin:10px 0;flex-wrap:wrap}
 .row>label{min-width:180px;margin:0}
 #setmsg,#simplemsg,#batchmsg{color:var(--k-good);font-weight:600}
 .btn2,.brm,.calhead button{background:var(--k-sheet);color:var(--k-ink);border-color:var(--k-line-2)}
 .btn2:hover,.brm:hover,.calhead button:hover{background:var(--k-paper-2)}
 .brm{color:var(--k-bad);padding:7px 11px} .bprev{padding:7px 12px}
 .calwrap{max-width:340px}
 .calhead{display:flex;align-items:center;justify-content:space-between;margin:14px 0 10px}
 .calhead button{padding:4px 12px}
 .calhead span{font-size:1.15rem;font-weight:700}
 .calgrid{display:grid;grid-template-columns:repeat(7,1fr)}
 .dow{text-align:center;font-size:.85rem;color:var(--k-ink-2);font-weight:600;padding:8px 0}
 .calrule{grid-column:1/-1;border-bottom:1px solid var(--k-line);margin-bottom:6px}
 .day{text-align:center;padding:9px 0;border-radius:8px;cursor:pointer;font-variant-numeric:tabular-nums}
 .day:hover{background:var(--k-paper-2)}
 .day.today{box-shadow:inset 0 0 0 2px var(--k-act);font-weight:700}
 .day.hol{background:#C92F22;color:#fff;font-weight:700}
 .day.past{color:var(--k-line-2)}
 .day.past,.day.blank{cursor:default}
 .day.past:hover,.day.blank:hover{background:none}
 .holist{margin-top:14px;font-size:.9rem;color:var(--k-ink-2);max-width:340px}
 .holchip{display:inline-block;background:var(--k-bad-bg);color:var(--k-bad);border-radius:6px;padding:3px 9px;margin:4px 5px 0 0}
 .msgprev{white-space:pre-wrap;background:var(--k-paper);border:1px solid var(--k-line);border-radius:8px;padding:12px;line-height:1.5;max-height:50vh;overflow:auto}
 /* On a narrow screen the fixed columns scroll sideways inside the list
    instead of squashing or spilling off the page. */
 #batchlist{overflow-x:auto}
 .batch-headers,.brow{display:flex;gap:10px;align-items:center;min-width:760px;padding:8px 0;border-bottom:1px solid var(--k-line)}
 .batch-headers{font-weight:600;font-size:.85rem;color:var(--k-ink-2)}
 .hcol-num,.bnum{width:24px;flex-shrink:0;font-weight:700}
 .hcol-name,.bname{flex:1;min-width:120px} .hcol-lang,.blang{width:110px} .hcol-upi,.bupi{width:170px} .hcol-time,.btime{width:96px}
 .hcol-disc,.bdisc-wrap{width:90px} .bdisc-wrap{display:inline-flex;align-items:center;gap:4px} .bdisc{width:52px}
 .hcol-acts,.bacts{width:130px;display:inline-flex;gap:6px;justify-content:flex-end}
 .pct{color:var(--k-ink-2)}
 details.adv>summary,details.guide summary{cursor:pointer;font-weight:600}
 details.adv>summary{font-size:1.05rem}
 .guide{color:var(--k-ink-2);font-size:.92rem;line-height:1.6}
"""

# The installed desktop apps' dark themes paint every bare button grey and every <details> as a card.
# These put back the few places where that hides meaning. Goes last on a page.
HOLD = """
 html body .count b,html body .mkey b{color:var(--k-ink)!important}
 html body .mkey>*{background:transparent!important;color:var(--k-ink)!important;border-color:transparent!important}
 html body .mkey>[aria-pressed=true]{background:var(--k-sheet)!important;border-color:var(--k-ink)!important}
 html body .subtabs button:not(.on){background:transparent!important;border-color:transparent!important}
 html body .phbtn:not(.add){background:transparent!important;border-color:transparent!important}
 html body .plink{color:var(--k-ink)!important}
 html body details.more{background:none!important}
 html body .more summary{background:var(--k-sheet)!important;color:var(--k-ink)!important}
 html body .lcard{background:var(--k-bad-bg)!important}
 html body .lhead{color:var(--k-bad)!important}
 html body :is(.phbtn.add,.ntbtn.ntdel,.brm){color:var(--k-bad)!important}
 html body .exclbtn{background:none!important;border-color:transparent!important}
 html body button.danger{background:#C0392B!important;border-color:#C0392B!important;color:#fff!important}
 html body :is(.late,.latechip){background:none!important}
 html body td.od{color:var(--k-bad)!important}
 html body .hero .hcard{border-color:var(--k-line)!important}
 html body .seg button.on{background:var(--k-act)!important;color:var(--k-on-act)!important}
 html body .setup i{color:var(--k-on-act)!important}
"""
