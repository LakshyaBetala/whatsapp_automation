"""The look ASVA's phone screens share: the desktop app's dark shell, gold tick, Anek type and its
four themes (desktop/renderer/index.html). Used by team_ui.py, mobile_ui.py and team.py (app=1).
"""

THEMES = """
 :root,[data-theme=green]{--head:#17211b;--head2:#22312a;--on:#294d38;--hline:#2d4034;--hink:#f2f6f3;--hdim:#a3bcab;
  --page:#F7F6F3;--card:#fff;--fill:#EFEDE7;--line:#E4E1DA;--ink:#17211b;--dim:#66655f;--accent:#0a7d33;--accent-ink:#fff;--wash:#e4f2e8;
  --paid:#10703a;--paid-bg:#e0f5e5;--due:#8a5600;--due-bg:#fdefd2;--late:#a82e29;--late-bg:#ffeae7;--gold:#F2B705;--gold-ink:#14201B}
 [data-theme=blue]{--head:#121b28;--head2:#1d2a3d;--on:#2454b3;--hline:#2a374b;--hink:#f0f4fb;--hdim:#a2afc2;
  --page:#f7fafe;--fill:#e9eff7;--line:#dae1eb;--ink:#121b28;--dim:#5d6672;--accent:#2454b3;--wash:#e3ebfa}
 :root[data-theme=midnight],:root[data-theme=slate]{color-scheme:dark}
 [data-theme=midnight]{--head:#1b241e;--head2:#28362e;--on:#2f6b45;--hline:#33443a;--hink:#e9f1eb;--hdim:#a0b6a7;
  --page:#121814;--card:#1c2620;--fill:#26332c;--line:#2c3a33;--ink:#e2ebe5;--dim:#9db2a4;--accent:#58c984;--accent-ink:#0d2115;--wash:#203a2b;
  --paid:#72cf8e;--paid-bg:#193521;--due:#edbb64;--due-bg:#3f2c10;--late:#f98f84;--late-bg:#47211d}
 [data-theme=slate]{--head:#1b222a;--head2:#28323d;--on:#2f5aa8;--hline:#323d49;--hink:#e7ecf2;--hdim:#9dabb9;
  --page:#12171d;--card:#1c242d;--fill:#26303b;--line:#2f3944;--ink:#dfe6ee;--dim:#98a6b4;--accent:#83b0fa;--accent-ink:#0e1a2c;--wash:#22344f;
  --paid:#72cf8e;--paid-bg:#193521;--due:#edbb64;--due-bg:#3f2c10;--late:#f98f84;--late-bg:#47211d}
"""

FONT = ('<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
        '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Anek+Latin:wght@400..800&family=Anek+Devanagari:wght@400..700&display=swap">')

# The chosen theme, before first paint. Not chosen: green, or midnight on a dark phone.
THEME_JS = """<script>
function asvaTheme(k){
  try { if (k) localStorage.setItem('asva_theme', k); k = localStorage.getItem('asva_theme'); } catch (e) {}
  if (['green','blue','midnight','slate'].indexOf(k) < 0) k = matchMedia('(prefers-color-scheme:dark)').matches ? 'midnight' : 'green';
  document.documentElement.dataset.theme = k;
  document.querySelectorAll('meta[name=theme-color]').forEach(function(m){ m.content = {green:'#17211b',blue:'#121b28',midnight:'#1b241e',slate:'#1b222a'}[k]; });
  return k;
}
asvaTheme();
</script>"""

_SHELL = """
 body{font-family:'Anek Latin','Anek Devanagari',system-ui,'Segoe UI',sans-serif;font-size:1rem}
 header{background:var(--head);color:var(--hink);border:0;backdrop-filter:none;padding-bottom:14px}
 header::after{content:'';position:absolute;left:0;right:0;top:100%;height:24px;pointer-events:none;
  background:radial-gradient(circle at 24px 24px,transparent 23.500px,var(--head) 24px) left/24px 24px no-repeat,radial-gradient(circle at 0 24px,transparent 23.500px,var(--head) 24px) right/24px 24px no-repeat}
"""

# The owner's phone app (/m): its own layout kept, its colours and chrome from the shell.
OWNER_SKIN = THEMES + """
 :root[data-theme]{--bg:var(--page);--bg2:var(--fill);--ink2:color-mix(in srgb,var(--ink) 82%,var(--page));--muted:var(--dim);--line2:var(--line);
  --accent2:var(--accent);--accent-ink:var(--accent);--accent-wash:var(--wash);--crit:var(--late);--crit-bg:var(--late-bg);--warn:var(--due);--warn-bg:var(--due-bg);--ok:var(--paid);
  --shadow:none;--shadow-sm:none;--r:22px;--r2:17px;--r3:12px;--tabh:74px}
""" + _SHELL + """
 header .mark,header .mark img,header .mark svg{width:38px;height:38px}header .mark img{border-radius:11px;box-shadow:0 0 0 1px var(--hline)}
 header .n{font-size:1.2rem;font-weight:700;letter-spacing:-.02em;line-height:1.2}header .s{font-size:.88rem;color:var(--hdim)}
 header .back{width:44px;height:44px;border-radius:14px;background:var(--head2);border-color:var(--hline);color:var(--hink)}
 .wrap{padding-top:30px}
 nav.tabs{grid-template-columns:none;grid-auto-flow:column;grid-auto-columns:1fr;gap:4px;background:var(--head);border-color:var(--hline);backdrop-filter:none;padding:8px 10px calc(8px + env(safe-area-inset-bottom))}
 nav.tabs button{min-height:58px;border-radius:16px;color:var(--hdim);font-size:.8rem;font-weight:560;position:relative;justify-content:center}
 nav.tabs button.on{background:var(--on);color:#fff}nav.tabs button svg{width:24px;height:24px}nav.tabs .dot{background:var(--gold);width:9px;height:9px;margin-left:24px}
 nav.tabs i{position:absolute;top:5px;left:calc(50% + 6px);min-width:18px;height:18px;padding:0 5px;border-radius:9px;background:var(--gold);color:var(--gold-ink);font:700 .7rem/18px 'Anek Latin',sans-serif}
 .lede{font-size:1.5rem;font-weight:680}.leded{font-size:.98rem}
 .sect{font-size:1.14rem;font-weight:680;letter-spacing:-.02em;text-transform:none;color:var(--ink);margin:28px 2px 12px}.sect .cnt{font-size:.92rem;color:var(--muted)}
 .big .l{font-size:.94rem;font-weight:560;letter-spacing:0;text-transform:none}.big .v{font-weight:700;letter-spacing:-.04em}.duo .big{padding:17px}.duo .big .v{font-size:1.62rem}
 .act{background:var(--head);border-color:var(--hline);color:var(--hink);padding:20px}.act h3{font-size:1.2rem;font-weight:680}.act p{color:var(--hdim);font-size:.98rem}
 .act .btn{background:var(--head2);border-color:var(--hline);color:var(--hink)}.act .btn-pri{background:var(--gold);border-color:var(--gold);color:var(--gold-ink)}
 .row,.srow{padding:15px 16px}.row .stripe,.trow .stripe{display:none}.row.sv2 .nm > span,.trow.sv2 .nm > span{color:var(--late)}.row.sv1 .nm > span,.trow.sv1 .nm > span{color:var(--due)}
 .row .nm b,.trow .nm b,.srow .sl b{font-size:1.03rem;font-weight:620}.row .nm span,.trow .nm > span,.srow .sl span{font-size:.88rem}.row .amt,.trow .amt{font-size:1.06rem;font-weight:680}
 .row .mini{border-radius:13px;width:42px;height:42px}.btn{font-size:1rem;font-weight:620}.btn-pri,.qa-pri{color:var(--accent-ink)}.qa{border-radius:13px;font-size:.9rem;min-height:42px}
 :root[data-theme] .btn-pri,:root[data-theme] .qa-pri{color:#fff}:root[data-theme=midnight] .btn-pri,:root[data-theme=midnight] .qa-pri{color:#0d2115}:root[data-theme=slate] .btn-pri,:root[data-theme=slate] .qa-pri{color:#0e1a2c}
 :root[data-theme] .act .btn-pri{color:var(--gold-ink)}
 .chip{border-radius:14px;font-size:.92rem;min-height:42px}.chip.on{background:var(--on);border-color:var(--on);color:#fff}.pill{border-radius:9px;font-size:.8rem;font-weight:620}
 .sw.on{background:var(--gold);border-color:var(--gold)}#tst{border-radius:17px;font-size:.96rem;bottom:calc(var(--tabh) + 34px)}.foot{font-size:.86rem}label.fl{font-size:.94rem}
 .themes{display:grid;grid-template-columns:1fr 1fr;gap:10px}.themes button{display:flex;align-items:center;gap:12px;min-height:62px;padding:10px 12px;border-radius:19px;background:var(--card);border:1px solid var(--line);font:inherit;font-weight:600;color:inherit;cursor:pointer}
 .themes button.on{border-color:var(--accent);box-shadow:inset 0 0 0 1px var(--accent)}.themes i{width:40px;height:40px;border-radius:13px;background:linear-gradient(135deg,var(--head) 50%,var(--page) 50%);border:1px solid var(--line);display:grid;place-items:center}.themes i::after{content:'';width:12px;height:12px;border-radius:5px;background:var(--on)}
 .login .lm{width:64px;height:64px}.login h1{font-weight:680}
"""

# The Team page when opened from the phone app (/admin/team?app=1).
TEAM_SKIN = THEMES + _SHELL + """
 html{background:var(--head)}body{background:var(--page);color:var(--ink)}
 header{position:sticky;top:0;z-index:30;display:flex;align-items:center;gap:13px;padding:calc(env(safe-area-inset-top) + 12px) 18px 14px}
 header a{flex:none;width:44px;height:44px;border-radius:14px;background:var(--head2);border:1px solid var(--hline);color:var(--hink);display:grid;place-items:center}
 header svg{width:24px;height:24px;fill:none;stroke:currentColor;stroke-width:1.750;stroke-linecap:round;stroke-linejoin:round}header img{width:38px;height:38px;border-radius:11px;box-shadow:0 0 0 1px var(--hline);margin-left:auto}
 header b{display:block;font-size:1.3rem;font-weight:700;letter-spacing:-.02em;line-height:1.15}header small{color:var(--hdim);font-size:.9rem}
 .wrap{max-width:620px;padding:30px 18px 40px}.wrap>h1,.wrap>.muted{display:none}
 .card,.sm,.dlg{background:var(--card);border-color:var(--line);color:var(--ink)}.card{border-radius:22px}.card.list{overflow:hidden}.sm,.feed .row,.bill td,.dlg .hd2,.dlg .ft,.pr{border-color:var(--line)}
 .sub,.sm .sub,.hint,.muted,.st,.feed .t,.bill th,label,.h .n,.pr .who{color:var(--dim)}.sub,.sm .sub,.hint{font-size:.92rem}
 .h{font-size:1.16rem;font-weight:680;letter-spacing:-.02em}.who2 .nm{font-size:1.08rem;font-weight:640}
 .ptabs{display:grid;grid-auto-flow:column;grid-auto-columns:1fr;width:100%;margin:0 0 22px;background:var(--fill);border-radius:19px;padding:5px}.ptabs button{color:var(--dim);border-radius:15px;min-height:50px;padding:8px}
 .ptabs button[aria-selected=true]{background:var(--on);color:#fff;box-shadow:none}.cnt2{background:var(--gold);color:var(--gold-ink)}
 button{background:var(--accent);color:var(--accent-ink);border-radius:15px;font-weight:620;min-height:46px}button:hover{background:var(--accent);filter:brightness(1.06)}
 .ghost,.sm .ghost{background:var(--fill);border-color:var(--line);color:var(--ink)}.ghost:hover{background:var(--fill)}
 .bill .ba button:last-child,.sm .acts button:not(.ghost){background:var(--gold);color:var(--gold-ink)}.bill .ba button{flex:1;min-height:52px}.ba{flex-wrap:wrap}.err:not(:empty){flex-basis:100%}
 input{background:var(--card);border-color:var(--line);color:var(--ink);border-radius:15px;min-height:50px}.bill td input{min-height:46px;border-radius:13px}label,.bill th{text-transform:none;letter-spacing:0;font-size:.94rem}
 .nt{background:var(--fill);border-radius:14px}.av{width:50px;height:50px;border-radius:17px;background:var(--fill);color:var(--ink);font-weight:700}.av.on{background:var(--gold);color:var(--gold-ink);box-shadow:none}.st.on{color:var(--paid)}
 .pill{background:var(--paid-bg);color:var(--paid);border-radius:9px}.pill.v{background:var(--fill);color:var(--dim)}.err{color:var(--late)}.map a,.feed a{color:var(--accent)}.dlg{border-radius:24px}
 .sm .acts{margin-left:0!important;flex-basis:100%;display:grid;grid-template-columns:repeat(auto-fit,minmax(104px,1fr));gap:8px}#p-approve .sm .acts{margin-left:0}.map iframe{border-radius:18px;border-color:var(--line)}
 #p-approve .card>.sm.sub{display:block}
 .wrap{box-sizing:border-box;min-height:calc(100vh - 76px)}.ptabs{box-sizing:border-box}.bill table,.bill thead,.bill tr,.bill th,.bill td{background:none}.bill th{border-color:var(--line)}
 .pr{min-height:52px;padding:4px 0;margin:0;color:var(--ink);font-size:1rem}.pr input{min-height:0;width:22px;height:22px;margin:0 4px 0 0;flex:none;accent-color:var(--on)}.ba button{margin:0}
 .dlg .ft button:last-child{background:var(--gold);color:var(--gold-ink)}
"""
