"""Software download page + gated file serving.

GET /download            -> page: current version + (with a valid token) a button.
GET /download/<file>?token=  -> the actual zip.

The zip is GATED: the shop build still carries the Supabase key, so only an
onboarded shop (a valid agent_token) or the operator (the admin key) may pull it.
You get a ready-to-send download link on the Add Business screen. This gate is
removed once the shop becomes a credential-free thin client.

Put the built ASVA_shop.zip in settings.downloads_dir (default C:/ASVA/downloads)
on the host. Version control: the page shows the latest app_releases version, and
each running shop learns "update available" from its own /license/heartbeat.
"""
from __future__ import annotations

import os
import secrets

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse

from app.config import settings
from app.db import get_client

router = APIRouter(tags=["download"])

# Public download name -> real file on disk. Only these may be fetched.
ALLOWED = {
    "ASVA_shop.zip": "ASVA_shop.zip",
    "ASVA-Setup.exe": "ASVA-Setup.exe",
    "TallyVoice.zip": "TallyVoice.zip",              # the voice agent: no key, no token inside
    "TallyVoice-install.ps1": "TallyVoice-install.ps1",
    # Tally Voice on test: its own zip and installer, kept apart from ASVA's download until fully tested.
    # A copy installed from here updates only from TallyVoice-beta.zip (channel.txt inside the zip).
    "TallyVoice-beta.zip": "TallyVoice-beta.zip",
    "TallyVoice-beta-install.ps1": "TallyVoice-beta-install.ps1",
    # The phone apps (android/ in this repo): web apps over /m and /s, no secret inside.
    "ASVA.apk": "ASVA.apk",
    "ASVA-Sales.apk": "ASVA-Sales.apk",
}

# Downloads that need NO token. The installer carries no secret: no database
# key, no agent token, no config. A fresh install knows nothing until the owner
# types a pairing code, so gating it would only break the website's Download
# button for no security gain. The legacy zip stays gated - it still ships the
# service-role key.
PUBLIC = {"ASVA-Setup.exe", "TallyVoice.zip", "TallyVoice-install.ps1",
          "TallyVoice-beta.zip", "TallyVoice-beta-install.ps1", "ASVA.apk", "ASVA-Sales.apk"}

# The key the phone apps are signed with (SHA-256). Android opens app.tryasva.com/m and /s links in them, full
# screen, only when this file says the site trusts that key.
APP_CERT = "51:47:30:76:B6:04:12:44:53:91:48:0C:2F:68:20:AD:EF:FF:81:82:5B:64:80:47:45:7E:3D:57:40:72:56:30"
APP_PACKAGES = ("com.tryasva.owner", "com.tryasva.sales")


@router.get("/.well-known/assetlinks.json")
def assetlinks():
    return JSONResponse([{"relation": ["delegate_permission/common.handle_all_urls"],
                          "target": {"namespace": "android_app", "package_name": p, "sha256_cert_fingerprints": [APP_CERT]}}
                         for p in APP_PACKAGES])


def _path(real: str) -> str:
    return os.path.join(settings.downloads_dir or "downloads", real)


def _token_ok(token: str | None) -> bool:
    """A download is allowed for the operator (admin key) or any onboarded shop
    (a real agent_token). Keeps the key-bearing zip off open public access."""
    if not token:
        return False
    admin = (settings.admin_api_key or "").strip()
    if admin and secrets.compare_digest(token, admin):
        return True
    db = get_client()
    if db is None:
        return False
    try:
        r = (db.table("businesses").select("id")
             .eq("agent_token", token).limit(1).execute())
        return bool(r.data)
    except Exception:
        return False


def _newest_installer() -> str | None:
    """The exe the auto-update feed currently serves, read from updates/latest.yml
    (its 'path:' names the current build). Single source of truth so the website
    Download button always matches the published version and never goes stale.
    Falls back to the legacy stable file if the feed is not published."""
    updates_dir = os.path.join(settings.downloads_dir or "downloads", "updates")
    yml = os.path.join(updates_dir, "latest.yml")
    try:
        with open(yml, "r", encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if s.startswith("path:"):
                    fn = s.split(":", 1)[1].strip().strip('"\'')
                    if fn and "/" not in fn and "\\" not in fn and ".." not in fn:
                        p = os.path.join(updates_dir, fn)
                        if os.path.exists(p):
                            return p
                    break
    except Exception:
        pass
    legacy = _path("ASVA-Setup.exe")
    return legacy if os.path.exists(legacy) else None


def _latest_version() -> str:
    """The published installer's version (updates/latest.yml, what the button serves). The app_releases row
    is only a fallback: it was left at 1.8.1 while the feed went on to 2.2.10 (seen 19 Dec 2026)."""
    try:
        with open(_updates_path("latest.yml"), encoding="utf-8") as f:
            for line in f:
                if line.startswith("version:"):
                    v = line.split(":", 1)[1].strip().strip('"\'')
                    if v:
                        return v
    except OSError:
        pass
    db = get_client()
    if db is not None:
        try:
            r = (db.table("app_releases").select("version")
                 .order("created_at", desc=True).limit(1).execute()).data
            if r:
                return str(r[0]["version"])
        except Exception:
            pass
    return settings.app_version


@router.get("/download/latest")
def download_latest():
    """Public installer, redirect to the CURRENT versioned exe (immutable URL) with
    no-store. Versioned targets never go stale in a CDN cache, and no-store keeps
    the redirect itself always pointing at the newest build - so the website button
    can never serve an old installer (the bug where a shop got 1.9.6 while the feed
    was on 2.0.4). Falls back to serving the legacy stable file if unpublished."""
    updates_dir = os.path.join(settings.downloads_dir or "downloads", "updates")
    yml = os.path.join(updates_dir, "latest.yml")
    fn = None
    try:
        with open(yml, "r", encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if s.startswith("path:"):
                    cand = s.split(":", 1)[1].strip().strip('"\'')
                    if cand and "/" not in cand and "\\" not in cand and ".." not in cand \
                            and os.path.exists(os.path.join(updates_dir, cand)):
                        fn = cand
                    break
    except Exception:
        fn = None
    if fn:
        r = RedirectResponse(url=f"/updates/{fn}", status_code=302)
        r.headers["Cache-Control"] = "no-store, max-age=0"
        return r
    p = _newest_installer()
    if not p or not os.path.exists(p):
        raise HTTPException(status_code=404,
                            detail="Not available yet - the host has not published this file.")
    resp = FileResponse(p, filename="ASVA-Setup.exe",
                        media_type="application/vnd.microsoft.portable-executable")
    resp.headers["Cache-Control"] = "no-store, max-age=0"
    return resp


@router.get("/download/voice", response_class=HTMLResponse)
def download_voice_page():
    """Tally Voice (beta), separate from ASVA: one command installs it (no admin) and it starts with Windows.
    Declared before /download/{name} so 'voice' is this page, not a file."""
    from app.routers.mobile import VOICE_BILLS_A_DAY
    from app.routers.signup import after_trial
    from app.site import WA_TRY, page_shell
    trial = VOICE_BILLS_A_DAY["trial"]
    ready = os.path.exists(_path("TallyVoice-beta.zip"))
    cmd = 'powershell -ep bypass -c "irm https://app.tryasva.com/download/TallyVoice-beta-install.ps1 | iex"'
    if ready:
        size = f"{os.path.getsize(_path('TallyVoice-beta.zip')) / 1e6:.0f} MB"
        btn = (f'<button class="btn btn-p" onclick="navigator.clipboard.writeText(document.getElementById(\'tvcmd\')'
               f'.innerText);this.innerText=\'Copied: now Win+R, paste, Enter\'">Copy the install command</button>'
               f'<a class="btn" href="/download/TallyVoice-beta-install.ps1">Download the installer (app {size})</a>')
    else:
        btn = f'<a class="btn btn-p" href="{WA_TRY}">Talk to us on WhatsApp</a>'
    body = f"""<div class="wrap">
 <section class="page-hero reveal">
  <span class="eyebrow">Download &middot; Beta</span>
  <h1>Tally Voice for Windows</h1>
  <p class="lede">Speak to TallyPrime. Hold Ctrl+Space anywhere, say the bill, and watch it typed into Tally.
    This is a test build, kept separate from the ASVA app.</p>
  <div class="cta-row">{btn}</div>
  <pre id="tvcmd" style="white-space:pre-wrap;word-break:break-all;background:#f4f4f2;padding:12px;border-radius:8px;
   font-size:13px">{cmd}</pre>
 </section>
 <section>
  <div class="sechead"><span class="eyebrow">Setup</span><h2>Three steps</h2></div>
  <div class="flow reveal">
   <div class="row"><div class="idx">1</div><div><h3>Run the command</h3>
     <p>Press Win+R, paste the command, press Enter. It installs for this Windows user only; no admin needed.</p></div></div>
   <div class="row"><div class="idx">2</div><div><h3>Link it to your shop</h3>
     <p>If ASVA is on this PC it links itself; otherwise type your ASVA setup code when asked.
       No code yet? <a href="/start">Start free and get one</a>.</p></div></div>
   <div class="row"><div class="idx">3</div><div><h3>Turn on Tally's connection</h3>
     <p>In TallyPrime: F1 Help &gt; Settings &gt; Connectivity: TallyPrime acts as Both, port 9000.
       Then hold Ctrl+Space and speak.</p></div></div>
  </div>
 </section>
 <section>
  <style>.vfree{{max-width:62ch;margin:0 0 16px}}.vfree ul{{padding-left:20px;margin:0 0 12px}}</style>
  <div class="sechead"><h2>Free, and what comes with ASVA</h2></div>
  <p class="lede">The trial has everything, with {trial} bills a day by voice. When it ends you keep these free:</p>
  <div class="vfree">{after_trial()}</div>
  <p class="vfree">What you say to Tally Voice, what it answered, and a picture of Tally's screen when a step fails go to your ASVA account, so we can fix
    mistakes and teach it names. You can switch this off: the installer shows how.
    <a href="https://tryasva.com/privacy">Privacy policy</a></p>
 </section>
</div>"""
    return HTMLResponse(page_shell(
        path="/download/voice",
        title="Tally Voice (beta) for Windows | ASVA",
        description="Speak to TallyPrime: bills, balances and stock by voice. Beta build, separate from the ASVA app.",
        body=body))


@router.get("/download/{name}")
def download_file(name: str, token: str = Query("")):
    real = ALLOWED.get(name)
    if not real:
        raise HTTPException(status_code=404, detail="Unknown download")
    if name not in PUBLIC and not _token_ok(token):
        raise HTTPException(status_code=403,
                            detail="This download needs your ASVA link. Ask your ASVA contact for it.")
    # The installer button always serves the CURRENT published build (the exe the
    # auto-update feed points to), so a new release never leaves it on an old file.
    p = _newest_installer() if name == "ASVA-Setup.exe" else _path(real)
    if not p or not os.path.exists(p):
        raise HTTPException(status_code=404,
                            detail="Not available yet - the host has not published this file.")
    media = ("application/vnd.android.package-archive" if real.lower().endswith(".apk") else
             "application/vnd.microsoft.portable-executable"
             if real.lower().endswith(".exe") else "text/plain; charset=utf-8"
             if real.lower().endswith(".ps1") else "application/zip")
    return FileResponse(p, filename=real, media_type=media)


# ── Auto-update feed (electron-updater, generic provider) ───────────────────
# The desktop app polls this feed and updates itself in the background. Publish
# a new build by copying THREE files from dist_installer into
# <downloads_dir>/updates on the host:
#   latest.yml, ASVA-Setup-<version>.exe, ASVA-Setup-<version>.exe.blockmap
# latest.yml names the version + sha512; the .blockmap lets the app download
# only the changed bytes (small delta), so "one push to the i3" quietly updates
# every shop. These files carry NO secret (same as the public installer), so the
# feed is open - a token gate would only break the auto-updater for no gain.
_UPDATE_EXT = (".yml", ".exe", ".blockmap")


def _updates_path(name: str) -> str:
    base = os.path.join(settings.downloads_dir or "downloads", "updates")
    return os.path.join(base, name)


@router.get("/updates/{name}")
def update_feed_file(name: str):
    # Hard-lock the name: no path traversal, only the feed's own file types.
    if "/" in name or "\\" in name or ".." in name or not name.lower().endswith(_UPDATE_EXT):
        raise HTTPException(status_code=404, detail="Unknown file")
    p = _updates_path(name)
    if not os.path.exists(p):
        raise HTTPException(status_code=404, detail="Not published yet")
    if name.lower().endswith(".exe"):
        media = "application/vnd.microsoft.portable-executable"
    elif name.lower().endswith(".yml"):
        media = "text/yaml"
    else:
        media = "application/octet-stream"
    return FileResponse(p, filename=name, media_type=media)


@router.get("/download", response_class=HTMLResponse)
def download_page(token: str = Query("")):
    from app.site import WA_TRY, page_shell
    ver = _latest_version()
    p = _newest_installer() or _path("ASVA-Setup.exe")       # the exe /download/latest serves (the feed's)
    ready = os.path.exists(p)
    size = f"{os.path.getsize(p) / 1e6:.0f} MB" if ready else ""
    # The installer is public and carries no secret, so the button always works.
    if ready:
        btn = (f'<a class="btn btn-p" href="/download/latest">'
               f'Download ASVA for Windows ({size})</a>')
        note = ''
    else:
        btn = (f'<a class="btn btn-p" href="{WA_TRY}">Talk to us on WhatsApp</a>')
        note = ('<p class="undernote" style="color:#8a5a00">The new installer is being published. '
                'Message us and we will set you up right away.</p>')
    body = f"""<div class="wrap">
 <section class="page-hero reveal">
  <span class="eyebrow">Download &middot; Version {ver}</span>
  <h1>Download ASVA for Windows</h1>
  <p class="lede">One installer. It reads your TallyPrime and sends bills and reminders on
    WhatsApp from your own number. You need Windows 10 or 11, TallyPrime, and the setup
    code we give you. Nothing else to install.</p>
  <div class="cta-row">{btn}<a class="btn" href="/download/voice">Tally Voice (beta)</a></div>{note}
 </section>
 <section>
  <div class="sechead"><span class="eyebrow">Setup</span><h2>Three steps, about five minutes</h2></div>
  <div class="flow reveal">
   <div class="row"><div class="idx">1</div><div><h3>Run the installer</h3>
     <p>Open the file you just downloaded and it installs itself. No settings to choose,
       and nothing else to install first.</p></div></div>
   <div class="row"><div class="idx">2</div><div><h3>Type your setup code</h3>
     <p>We read you a short code such as <b>K7P2-9M4T</b>. Type it in and ASVA connects
       itself to your shop. There is nothing to copy or paste.</p></div></div>
   <div class="row"><div class="idx">3</div><div><h3>Pick your company and scan WhatsApp</h3>
     <p>Choose your company from the list ASVA reads out of Tally, then scan the square with
       your shop's phone, the same way you use WhatsApp Web. That is the whole setup.</p></div></div>
  </div>
  <p class="undernote">Don't have a setup code yet? <a href="{WA_TRY}" style="color:var(--accent)">Message us</a> and we will get you started.</p>
 </section>
</div>"""
    return HTMLResponse(page_shell(
        path="/download",
        title="Download ASVA for Windows | Tally to WhatsApp collections",
        description="Download the ASVA shop app for Windows. It reads TallyPrime and sends bills and payment reminders on WhatsApp from your own number. Setup takes a few minutes.",
        body=body))
