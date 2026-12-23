// ASVA Desktop - the control center.
// Supervises the backend + both WhatsApp services + the Tally watcher as
// child processes (replacing START.bat and its cmd windows), and shows the
// dashboard / QR setup / status in one window with a tray icon.
const { app, BrowserWindow, Tray, Menu, ipcMain, nativeImage, Notification } = require('electron');
const { spawn, spawnSync } = require('child_process');
const http = require('http');
const https = require('https');
// Pick the right client for the URL. The thin client's backend is
// https://app.tryasva.com, and Node's `http` module CANNOT talk HTTPS (it throws
// "Protocol https: not supported"). Using the wrong one is why the backend
// showed red and the dashboard/reminders/analytics stayed blank on real installs
// while a localhost (http) standalone worked. Always choose by protocol.
function httpMod(url) {
  try { return new URL(url).protocol === 'https:' ? https : http; }
  catch (e) { return http; }
}
const os = require('os');
const path = require('path');
const fs = require('fs');

const REPO = path.join(__dirname, '..'); // desktop/ lives inside the repo root
// Identifiable User-Agent so Cloudflare's bot check never blocks the app's own
// calls to the server (heartbeat, health, reload). Matches tally_agent.
const USER_AGENT = `Mozilla/5.0 (compatible; ASVA-Desktop/${app.getVersion()}; +https://tryasva.com)`;
let mainWindow = null;
let tray = null;
app.isQuitting = false;
let updateReady = false;      // an update is downloaded and waiting to install
let autoUpdater = null;       // set in setupAutoUpdate; module scope so close/quit can apply it

// ── Anti-blank-screen hardening ───────────────────────────────────────────
// Budget shop laptops have flaky GPU drivers; hardware-accelerated Electron
// often paints a WHITE/BLACK blank window there. Software rendering is a hair
// slower but rock-solid, which is what a till machine needs. This is the single
// biggest fix for "the app goes blank".
app.disableHardwareAcceleration();
// Don't let a crashed GPU process take the window down - keep painting.
app.commandLine.appendSwitch('disable-gpu-compositing');
// A renderer that crashes should be relaunched, not left blank.
process.on('uncaughtException', (e) => console.error('[main] uncaughtException:', (e && e.message) || e));
process.on('unhandledRejection', (e) => console.error('[main] unhandledRejection:', (e && e.message) || e));

// Any webview whose render process dies gets reloaded automatically (belt-and-
// suspenders alongside the per-webview handlers in the renderer).
app.on('web-contents-created', (e, contents) => {
  const kick = () => { try { if (!contents.isDestroyed()) contents.reload(); } catch (_) {} };
  contents.on('render-process-gone', kick);
  contents.on('unresponsive', kick);
  // A <webview> has no popup handler by default, so a target="_blank" link inside
  // a page (the Today "WhatsApp" button = https://wa.me/<number>) opened a blocked
  // popup and did NOTHING. Route every external link to the real browser / WhatsApp
  // instead, and never let a page spawn a stray in-app window.
  try {
    contents.setWindowOpenHandler(({ url }) => {
      if (/^https?:\/\//i.test(url)) {
        try { require('electron').shell.openExternal(url); } catch (_) {}
      }
      return { action: 'deny' };
    });
  } catch (_) {}
});

// ── Config: token + backend URL come from Asva/config.json ────────────────
// Multi-company: the primary company is the top-level token; extra Tally
// companies (added via `agent --add-company`) live in config.companies[].
// Each has its OWN token = its own isolated data. The renderer shows a
// dropdown when there is more than one.
function pageUrls(backend, token) {
  const q = `?token=${encodeURIComponent(token)}`;
  return {
    todayUrl: `${backend}/admin/today${q}`,
    dashboardUrl: `${backend}/admin${q}`,
    remindersUrl: `${backend}/admin/reminders${q}`,
    paymentsUrl: `${backend}/admin/payments${q}`,
    analyticsUrl: `${backend}/admin/analytics${q}`,
    accountsUrl: `${backend}/admin/accounts${q}`,
  };
}
// ── Where this shop's identity + WhatsApp login live ──────────────────────
// The bundled Tally reader (asva-agent.exe) sits in resources/agent, but the
// MUTABLE data - the pairing (config.json) and the WhatsApp session - must NOT
// live inside the install folder: an installer or auto-update REPLACES that
// folder, which would silently un-pair the shop and log WhatsApp out on every
// update. So both live in Electron's userData (%APPDATA%\ASVA\...), which
// survives reinstalls, and the agent + wa_service are pointed at it via env
// vars (ASVA_CONFIG_PATH / WA_AUTH_DIR). This is what makes updates seamless.
const AGENT_DIR = app.isPackaged ? path.join(process.resourcesPath, 'agent')
                                 : path.join(REPO, 'tally_agent');
const USER_DATA = app.getPath('userData');
const DATA_CONFIG = path.join(USER_DATA, 'config.json');   // the live pairing
const WA_AUTH_ROOT = path.join(USER_DATA, 'wa');           // WhatsApp login root
// Remembers the last version we ran (in userData, survives updates) so that when a
// silent update relaunches the app we can greet the owner with a "you're up to date,
// nothing was lost" confirmation instead of an unexplained reopen.
const VERSION_STAMP = path.join(USER_DATA, 'last_version.txt');
// Every bundled agent child (watch, drain, --pair, --set-company, --diagnose)
// inherits this via process.env, so they all read/write the same config.json.
process.env.ASVA_CONFIG_PATH = DATA_CONFIG;
// The one-file agent unpacks itself into TEMP on every start and leaves ~25 MB behind when it is killed. In a
// folder of our own, those are cleared at the next start, and Windows' Temp clean-up cannot pull files from a
// running agent.
const AGENT_TMP = path.join(USER_DATA, 'agent-tmp');

// Older locations config used to live in, kept only so the one-time migration
// below can carry an existing shop's pairing forward on the first upgrade.
const RES_CONFIG = path.join(AGENT_DIR, 'config.json');
const LEGACY_CONFIG_PATH = path.join(REPO, 'Asva', 'config.json');

// One-time migration. An install made before data moved to userData kept its
// config (and WhatsApp login) inside the install folder. If userData has none
// yet but an old copy still exists, carry it over so the upgrade keeps the
// pairing and stays linked. Best-effort: any failure just means one re-pair.
function migrateData() {
  try {
    // Where the install dir sits, so we can recover config/login that a
    // pre-userData build wrote next to the exe (this is what strands an upgrade
    // from a very old build - the pairing lived beside the program, not here).
    let exeDir = '';
    try { exeDir = path.dirname(app.getPath('exe')); } catch (_) {}

    if (!fs.existsSync(DATA_CONFIG)) {
      // Broadest-first list of every place an older build may have kept config.
      const oldConfigs = [
        RES_CONFIG, LEGACY_CONFIG_PATH,
        app.isPackaged ? path.join(process.resourcesPath, 'config.json') : '',
        exeDir ? path.join(exeDir, 'config.json') : '',
        exeDir ? path.join(exeDir, 'resources', 'config.json') : '',
      ];
      for (const old of oldConfigs) {
        if (old && fs.existsSync(old)) {
          fs.mkdirSync(USER_DATA, { recursive: true });
          fs.copyFileSync(old, DATA_CONFIG);
          break;
        }
      }
    }

    const newAuth = path.join(WA_AUTH_ROOT, '.baileys_auth');
    if (!fs.existsSync(newAuth)) {
      // Every place an older build may have kept the Baileys WhatsApp login.
      const oldAuths = [
        app.isPackaged ? path.join(process.resourcesPath, 'wa_service', '.baileys_auth')
                       : path.join(REPO, 'wa_service', '.baileys_auth'),
        exeDir ? path.join(exeDir, 'wa_service', '.baileys_auth') : '',
        exeDir ? path.join(exeDir, 'resources', 'wa_service', '.baileys_auth') : '',
      ];
      for (const oldAuth of oldAuths) {
        if (oldAuth && fs.existsSync(oldAuth)) {
          fs.mkdirSync(WA_AUTH_ROOT, { recursive: true });
          fs.cpSync(oldAuth, newAuth, { recursive: true });
          break;
        }
      }
    }
  } catch (e) { console.error('[main] data migration skipped:', (e && e.message) || e); }
}
migrateData();   // must run before loadConfig() reads the pairing below

function configPath() {
  // DEV ONLY: if ASVA_DEV_CONFIG points at a file, use it. This lets the real
  // app run against the local dev backend (for demos/videos) WITHOUT touching the
  // installed app's pairing in userData or the shop's tally_agent/config.json.
  // Production never sets this env var, so this is a no-op in the field.
  if (process.env.ASVA_DEV_CONFIG && fs.existsSync(process.env.ASVA_DEV_CONFIG)) {
    return process.env.ASVA_DEV_CONFIG;
  }
  if (fs.existsSync(DATA_CONFIG)) return DATA_CONFIG;
  if (fs.existsSync(RES_CONFIG)) return RES_CONFIG;
  if (fs.existsSync(LEGACY_CONFIG_PATH)) return LEGACY_CONFIG_PATH;
  return DATA_CONFIG;                       // where a fresh pairing will write
}
function readConfigFile() {
  try { return JSON.parse(fs.readFileSync(configPath(), 'utf8')); } catch (e) { return null; }
}
// Unpaired = no identity yet, so the app opens the setup wizard instead of the
// dashboard. This is what lets the installer ship with no secret inside.
function isPaired() {
  const c = readConfigFile();
  return !!(c && c.agent_token && c.business_id);
}

function loadConfig() {
  let token = '';
  let backend = 'http://localhost:8000';
  let companies = [];
  try {
    const c = readConfigFile() || {};
    if (!c.agent_token) throw new Error('unpaired');
    token = c.agent_token || '';
    if (c.backend_url) backend = c.backend_url.replace(/\/+$/, '');
    const primaryName = c.company_name || c.business_name || 'Company 1';
    if (token) companies.push({ name: primaryName, token });
    for (const extra of (c.companies || [])) {
      if (extra && extra.agent_token && extra.company_name
          && extra.company_name !== primaryName) {
        companies.push({ name: extra.company_name, token: extra.agent_token });
      }
    }
  } catch (e) {
    // config missing/invalid - dashboard tab will show a helpful message
  }
  const base = token ? pageUrls(backend, token) : {
    todayUrl: '', dashboardUrl: '', remindersUrl: '', paymentsUrl: '', analyticsUrl: '', accountsUrl: '',
  };
  return {
    token,
    backendUrl: backend,
    appVersion: app.getVersion(),
    companies: companies.map((co) => ({ name: co.name, ...pageUrls(backend, co.token) })),
    ...base,
  };
}
const CONFIG = loadConfig();

// ── Child-process supervision (thin client) ────────────────────────────────
// The packaged shop runs NO local backend and needs NO Python or system Node:
//   - wa_service runs on Electron's OWN Node runtime (ELECTRON_RUN_AS_NODE),
//   - the Tally reader + the outbox drainer are the bundled asva-agent.exe.
// In dev (unpackaged) we fall back to plain `node` and the repo's Python so the
// same file still runs from source.
const WA_DIR = app.isPackaged ? path.join(process.resourcesPath, 'wa_service')
                              : path.join(REPO, 'wa_service');
const AGENT_EXE = path.join(AGENT_DIR, 'asva-agent.exe');
const USE_AGENT_EXE = app.isPackaged && fs.existsSync(AGENT_EXE);
// Dev-only Python (the packaged app never touches Python).
const VENV_PY = path.join(REPO, '.venv', 'Scripts', 'python.exe');
const PY = fs.existsSync(VENV_PY) ? VENV_PY : 'python';

// wa_service on Electron's bundled Node in the packaged app; plain node in dev.
const NODE_CMD = app.isPackaged ? process.execPath : 'node';
const NODE_ENV = app.isPackaged ? { ELECTRON_RUN_AS_NODE: '1' } : {};

// The Tally reader / drainer: bundled exe when packaged, source in dev.
function agentService(extraArgs) {
  // PYTHONUNBUFFERED so the reader's log lines stream to the app's log panel
  // live (the packaged exe otherwise buffers stdout and the panel looks empty).
  return USE_AGENT_EXE
    ? { cmd: AGENT_EXE, args: extraArgs, cwd: AGENT_DIR, env: { PYTHONUNBUFFERED: '1', TEMP: AGENT_TMP, TMP: AGENT_TMP } }
    : { cmd: PY, args: ['-u', 'tally_agent/agent.py', ...extraArgs], cwd: REPO, env: { PYTHONUNBUFFERED: '1' } };
}

// ONE number, one wa_service instance:
//   whatsapp (3001) = the shop's own number -> bills, reminders, customer replies
//   watcher         = reads Tally, pushes to the server (app.tryasva.com)
//   drainer         = delivers the server's queued sends from this shop's number
const SPECS = {
  whatsapp: { cmd: NODE_CMD, args: [path.join(WA_DIR, 'index.js')], cwd: WA_DIR,
              // BACKEND_URL points wa_service at the REMOTE backend so inbound
              // customer replies (PAID, payment screenshots) actually reach ASVA.
              // Without it, wa_service defaults to localhost:8000 - which does not
              // exist on a thin-client shop laptop (ECONNREFUSED) - so paid/promise
              // detection never fires. Falls back to shop config's backend_url.
              env: { ...NODE_ENV, PORT: '3001', SESSION_ID: 'default', WA_CHANNEL: 'shop',
                     BACKEND_URL: CONFIG.backendUrl || 'http://localhost:8000',
                     // Token lets wa_service pull this shop's customer allow-list, so
                     // it forwards ONLY customer messages and personal chats never
                     // leave the laptop. Omitted -> filter off (fails open).
                     WA_TOKEN: CONFIG.token || '',
                     WA_AUTH_DIR: WA_AUTH_ROOT } },
  watcher: agentService(['--watch']),
  drainer: agentService(['--drain-outbox']),
};
const services = {}; // name -> { proc, restarts }
// One-off Tally reader runs (setup steps, manual refresh). They are not in
// `services`, so without this they outlived a close and kept the installer
// from replacing asva-agent.exe.
const oneOffAgents = new Set();
const logs = {};     // name -> ring buffer of recent output lines

// asva://open/<tab> - Tally Voice (and anything else on this PC) brings ASVA up on one tab:
// "aaj ka galla" -> Today, "reports" -> Reports. Only known tab names pass; anything else opens Today.
const LINK_TABS = new Set(['today', 'dash', 'payments', 'reminders', 'accounts', 'setup', 'analytics']);
function linkTab(argv) {
  const url = (argv || []).find((a) => typeof a === 'string' && a.toLowerCase().startsWith('asva://'));
  if (!url) return null;
  try {
    const u = new URL(url);
    const tab = (u.host === 'open' ? u.pathname.replace(/^\/+/, '') : u.host).toLowerCase();
    return LINK_TABS.has(tab) ? tab : 'today';
  } catch (_) { return 'today'; }
}
let pendingTab = linkTab(process.argv);   // started by the link itself: the tab waits for the page

function sendToWindow(channel, payload) {
  if (mainWindow && !mainWindow.isDestroyed()) mainWindow.webContents.send(channel, payload);
}

function startService(name) {
  const spec = SPECS[name];
  if (!spec) return;
  if (!fs.existsSync(spec.cwd)) {
    sendToWindow('log', { name, line: `[${name}] folder missing: ${spec.cwd}\n` });
    return;
  }
  let proc;
  try {
    proc = spawn(spec.cmd, spec.args, {
      cwd: spec.cwd,
      env: { ...process.env, ...spec.env },
      windowsHide: true,
    });
  } catch (e) {
    sendToWindow('log', { name, line: `[${name}] failed to start: ${e.message}\n` });
    return;
  }
  services[name] = services[name] || { restarts: 0 };
  services[name].proc = proc;
  logs[name] = logs[name] || [];

  const push = (buf) => {
    const raw = buf.toString();
    // Pull out real sync-progress markers ("ASVA_PROGRESS done/total label")
    // and drive the % bar with them; keep them OUT of the technical log so it
    // stays readable. Anything not a marker is logged as normal.
    let mm; const rx = /ASVA_PROGRESS\s+(\d+)\/(\d+)\s*([^\r\n]*)/g;
    while ((mm = rx.exec(raw)) !== null) {
      sendToWindow('sync-progress', { done: +mm[1], total: +mm[2], label: (mm[3] || '').trim() });
    }
    if (name === 'watcher') watcherSyncSeenAt = Date.now();   // it is talking, so it is not hung
    const s = raw.replace(/ASVA_(PROGRESS|ALIVE)[^\r\n]*\r?\n?/g, '');
    if (!s.trim()) return;                 // the chunk was only marker(s)
    logs[name].push(s);
    if (logs[name].length > 250) logs[name].shift();
    sendToWindow('log', { name, line: s });
  };
  proc.stdout.on('data', push);
  proc.stderr.on('data', push);
  proc.on('error', (e) => push(Buffer.from(`[${name}] ${e.message}\n`)));
  services[name].startedAt = Date.now();
  if (name === 'watcher') watcherSyncSeenAt = Date.now(); // give a fresh window
  proc.on('exit', (code) => {
    push(Buffer.from(`\n[${name} stopped, code ${code}]\n`));
    services[name].proc = null;
    if (!app.isQuitting) {
      services[name].restarts = (services[name].restarts || 0) + 1;
      // Quick-crash backoff: a process that dies within 15s of starting is
      // looping on a real error - back off up to 30s so we don't spin at 4s
      // forever (and the log stays readable). A healthy long run resets it.
      const ranMs = Date.now() - (services[name].startedAt || 0);
      const quick = ranMs < 15000;
      const delay = quick ? Math.min(4000 * services[name].restarts, 30000) : 4000;
      if (!quick) services[name].restarts = 0;
      setTimeout(() => startService(name), delay);
    }
  });
}

// ── Watcher stall watchdog ────────────────────────────────────────────────
// The Tally watcher prints ASVA_ALIVE on every pass of its loop, Tally open or
// not. If it prints nothing AND last_synced_at stops advancing, it has hung (the
// "synced 15h ago while Tally was on" bug) - kill it so it respawns fresh.
// A closed Tally is not a hang: judging by the sync alone restarted the watcher
// every 10 minutes all night.
let watcherSyncValue = null;      // last last_synced_at we saw
let watcherSyncSeenAt = Date.now(); // wall time it last CHANGED
let watcherLastKick = 0;          // wall time we last restarted it
const SYNC_STALL_MS = 7 * 60 * 1000;
const WATCHER_KICK_COOLDOWN_MS = 10 * 60 * 1000;

function noteSyncValue(lastSyncedAt) {
  if (lastSyncedAt && lastSyncedAt !== watcherSyncValue) {
    watcherSyncValue = lastSyncedAt;
    watcherSyncSeenAt = Date.now();
  }
}

function maybeKickStalledWatcher(backendOk) {
  if (!backendOk || !CONFIG.token) return;   // backend down / no company: not the watcher
  const proc = services.watcher && services.watcher.proc;
  if (!proc) return;                          // already (re)starting
  const now = Date.now();
  if (now - watcherSyncSeenAt < SYNC_STALL_MS) return;        // sync is fresh
  if (now - watcherLastKick < WATCHER_KICK_COOLDOWN_MS) return; // one kick per cooldown
  watcherLastKick = now;
  watcherSyncSeenAt = now;   // give the fresh watcher a full window before judging again
  sendToWindow('log', { name: 'watcher',
    line: '\n[watchdog] Tally sync stalled 7+ min - restarting the Tally watcher.\n' });
  killTree(proc);   // exit handler respawns it
}

// Self-update BEFORE starting services, then launch. Blocks up to ~90s on the
// updater (which no-ops when already current), so a new version is applied on
// the next open with zero action from the shop. Failure never blocks startup.
function startAll() {
  // An unpaired install has no business to serve - the services would just
  // crash-loop on a missing config. Setup starts them when it finishes.
  if (!isPaired()) {
    console.log('[main] not paired yet - waiting for setup');
    return;
  }
  // DEV DEMO (pitch/video on mock data): ASVA_DEV_CONFIG is set. There is no
  // Tally, so skip the Tally reader (watcher), the outbox drainer, and the
  // source-tree updater - start ONLY wa_service so the WhatsApp Setup/QR demo
  // still works. The dashboard + Payments run off the mock backend. This keeps
  // the demo clean (no red "Tally watcher not running" noise) while the UI/UX
  // stays byte-for-byte the real app.
  const DEV_DEMO = !!process.env.ASVA_DEV_CONFIG;
  // Dev only: the source-tree Python updater. The packaged app updates via its
  // own installer, not by overwriting files, so there is no Python to run.
  if (!app.isPackaged && !DEV_DEMO) {
    try {
      const upd = spawnSync(PY, ['updater.py'], { cwd: REPO, timeout: 90000, encoding: 'utf8' });
      if (upd && upd.stdout) console.log('[update]', upd.stdout.trim());
    } catch (e) { console.error('updater skipped:', (e && e.message) || e); }
  }
  // 'whatsapp' (the local :3001 service) is deliberately NOT started: the
  // shop's session lives on ASVA's server. Running one here would compete for
  // the same number and knock the server session offline with a 440. The spec
  // is kept so DEV_DEMO can still run a local one.
  const toStart = DEV_DEMO ? ['whatsapp'] : Object.keys(SPECS).filter((n) => n !== 'whatsapp');
  // STAGGER the heavy children instead of firing them in one tick.
  // Each agent service is a one-file PyInstaller exe that unpacks its whole
  // bundle to %TEMP% on every launch, and wa_service is a full Node runtime.
  // Starting all three at once - which used to happen BEFORE the window even
  // opened - saturated disk and RAM at exactly the moment the owner was also
  // booting Windows and opening Tally, so ASVA appeared to stop other programs
  // from starting. Spacing them out costs a few seconds of nothing and keeps
  // the laptop usable. Order matters: WhatsApp first (customer sends depend on
  // it), then the Tally reader, then the outbox drainer.
  const STAGGER_MS = 6000;
  toStart.forEach((name, i) => {
    if (i === 0) return startService(name);
    setTimeout(() => { if (!app.isQuitting) startService(name); }, i * STAGGER_MS);
  });
}

// ── Setup wizard plumbing ─────────────────────────────────────────────────
// The bundled Tally reader does the actual work (it owns the hard-won Tally
// XML handling); we just run it and read one JSON line. Every failure returns
// a message written for a shopkeeper - never a traceback.
function agentSpec(args) {
  return USE_AGENT_EXE
    ? { cmd: AGENT_EXE, args, cwd: AGENT_DIR, env: { TEMP: AGENT_TMP, TMP: AGENT_TMP } }
    : { cmd: PY, args: ['tally_agent/agent.py', ...args], cwd: REPO };
}

function runAgent(args, timeoutMs = 90000) {
  return new Promise((resolve) => {
    const spec = agentSpec(args);
    let out = '';
    let proc;
    try {
      proc = spawn(spec.cmd, spec.args, { cwd: spec.cwd, env: { ...process.env, ...spec.env }, windowsHide: true });
    } catch (e) {
      return resolve({ ok: false, error: 'Setup helper could not start.' });
    }
    oneOffAgents.add(proc);
    const done = (v) => { clearTimeout(timer); oneOffAgents.delete(proc); resolve(v); };
    const timer = setTimeout(() => {
      killTree(proc);
      done({ ok: false, error: 'That took too long. Please try again.' });
    }, timeoutMs);
    proc.stdout.on('data', (d) => { out += d.toString(); });
    proc.on('error', () => done({ ok: false, error: 'Setup helper could not start.' }));
    proc.on('exit', () => {
      const line = out.trim().split(/\r?\n/).filter(Boolean).pop() || '';
      try { done(JSON.parse(line)); }
      catch (e) { done({ ok: false, error: 'Setup did not complete. Please try again.' }); }
    });
  });
}

// Kill a child AND its whole tree. On Windows a plain proc.kill() often leaves
// grandchildren alive (the bundled exe, Electron's node child), which keeps
// port 3001 held and makes "ASVA still runs after I closed it" happen. taskkill
// /T /F takes down the entire tree so nothing lingers.
function killTree(proc) {
  if (!proc) return;
  try {
    if (process.platform === 'win32' && proc.pid) {
      spawnSync('taskkill', ['/pid', String(proc.pid), '/T', '/F'], { windowsHide: true });
    } else {
      proc.kill();
    }
  } catch (e) { try { proc.kill(); } catch (_) { /* ignore */ } }
}

function stopAll() {
  app.isQuitting = true;   // stops the exit-handler from respawning anything
  for (const name of Object.keys(services)) {
    const p = services[name] && services[name].proc;
    if (p) killTree(p);
    if (services[name]) services[name].proc = null;
  }
  for (const p of oneOffAgents) killTree(p);
  oneOffAgents.clear();
  sweepAgents();
}

// Belt and braces: a run whose parent handle we lost still holds the exe, and
// that is exactly what blocks an update. The name is ours alone.
function sweepAgents() {
  if (process.platform !== 'win32') return;
  try {
    spawnSync('taskkill', ['/IM', 'asva-agent.exe', '/T', '/F'],
              { windowsHide: true, timeout: 8000 });
  } catch (e) { /* nothing was running */ }
}

// Before anything starts: no reader left over from a crash or an older version
// (each one reads Tally too), and none of their unpacked files.
function freshAgentStart() {
  if (!USE_AGENT_EXE) return;
  sweepAgents();
  try { fs.rmSync(AGENT_TMP, { recursive: true, force: true }); } catch (e) { /* still held: next start */ }
  fs.mkdirSync(AGENT_TMP, { recursive: true });
}

// True once no ASVA child process is left holding a file the installer needs.
function childrenGone() {
  if (process.platform !== 'win32') return true;
  try {
    const r = spawnSync('tasklist', ['/FI', 'IMAGENAME eq asva-agent.exe', '/NH'],
                        { windowsHide: true, encoding: 'utf8', timeout: 8000 });
    return !(r.stdout || '').toLowerCase().includes('asva-agent.exe');
  } catch (e) { return true; }
}

// The version we're about to install (from update-downloaded), shown on the splash.
let pendingUpdateVersion = '';
let updateSplash = null;

// A flag file whose PRESENCE means "an update is in progress". The detached
// updating window (a separate process that outlives Electron) watches it and
// closes itself the moment the freshly-installed app deletes it on launch.
const UPDATING_FLAG = path.join(os.tmpdir(), 'asva_updating.flag');
const UPDATING_PS1 = path.join(os.tmpdir(), 'asva_updating.ps1');

// The one gap our in-app splash cannot cover: during the NSIS reinstall the
// Electron process is DEAD, so no Electron window can exist for ~30-60s - the
// screen goes blank and the shopkeeper thinks ASVA was deleted. Fix: spawn a
// SEPARATE, detached Windows window (PowerShell + WinForms, no bundled files)
// that keeps "Updating ASVA..." on screen right through the reinstall and closes
// itself when the new app relaunches and removes the flag.
function spawnDetachedUpdatingWindow(version) {
  if (process.platform !== 'win32' || !app.isPackaged) return;
  try {
    try { fs.writeFileSync(UPDATING_FLAG, String(Date.now())); } catch (_) {}
    const title = version ? `Updating ASVA to ${version}...` : 'Updating ASVA...';
    const ps = [
      "Add-Type -AssemblyName System.Windows.Forms",
      "Add-Type -AssemblyName System.Drawing",
      "$flag = Join-Path $env:TEMP 'asva_updating.flag'",
      "$f = New-Object System.Windows.Forms.Form",
      "$f.FormBorderStyle = 'None'",
      "$f.StartPosition = 'CenterScreen'",
      "$f.Size = New-Object System.Drawing.Size(480,300)",
      "$f.BackColor = [System.Drawing.Color]::FromArgb(11,18,32)",
      "$f.TopMost = $true",
      "$f.ShowInTaskbar = $true",
      "$f.Text = 'Updating ASVA'",
      "$t = New-Object System.Windows.Forms.Label",
      "$t.Text = " + JSON.stringify(title),
      "$t.ForeColor = [System.Drawing.Color]::White",
      "$t.Font = New-Object System.Drawing.Font('Segoe UI',17,[System.Drawing.FontStyle]::Bold)",
      "$t.TextAlign = 'MiddleCenter'",
      "$t.SetBounds(20,64,440,40)",
      "$f.Controls.Add($t)",
      "$m = New-Object System.Windows.Forms.Label",
      "$m.Text = ('It will reopen by itself in about a minute.' + [char]10 + 'Your customers, bills and reminders are safe.')",
      "$m.ForeColor = [System.Drawing.Color]::FromArgb(185,196,220)",
      "$m.Font = New-Object System.Drawing.Font('Segoe UI',10)",
      "$m.TextAlign = 'MiddleCenter'",
      "$m.SetBounds(30,112,420,60)",
      "$f.Controls.Add($m)",
      "$pb = New-Object System.Windows.Forms.ProgressBar",
      "$pb.Style = 'Marquee'",
      "$pb.MarqueeAnimationSpeed = 30",
      "$pb.SetBounds(70,192,340,16)",
      "$f.Controls.Add($pb)",
      "$w = New-Object System.Windows.Forms.Label",
      "$w.Text = 'Please do not turn off the computer.'",
      "$w.ForeColor = [System.Drawing.Color]::FromArgb(124,136,163)",
      "$w.Font = New-Object System.Drawing.Font('Segoe UI',9)",
      "$w.TextAlign = 'MiddleCenter'",
      "$w.SetBounds(30,224,420,28)",
      "$f.Controls.Add($w)",
      "$script:n = 0",
      "$tm = New-Object System.Windows.Forms.Timer",
      "$tm.Interval = 1000",
      "$tm.Add_Tick({ $script:n++; if ((-not (Test-Path $flag)) -or ($script:n -gt 180)) { $tm.Stop(); $f.Close() } })",
      "$tm.Start()",
      "[void]$f.ShowDialog()",
    ].join("\n");
    fs.writeFileSync(UPDATING_PS1, ps, "utf8");
    spawn("powershell.exe",
      ["-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-File", UPDATING_PS1],
      { detached: true, stdio: "ignore", windowsHide: false }).unref();
  } catch (_) { /* best-effort; never block the update */ }
}

// The silent reinstall makes ASVA VANISH for 30-60s (no window, and Windows even
// removes the Start-menu/search shortcut mid-install) before it reopens itself.
// With no feedback that reads to a shopkeeper as "my app got deleted" - the exact
// panic one owner hit on 2.0.0. This shows a clear "updating, will reopen, your
// data is safe" splash + a durable OS notification that survives our process dying
// during the reinstall, so the vanish always feels intentional, never like a loss.
function showUpdatingSplash(version) {
  const v = version ? ` to ${version}` : '';
  try {
    if (Notification && Notification.isSupported && Notification.isSupported()) {
      new Notification({
        title: `ASVA is updating${v}`,
        body: 'Please wait about a minute. ASVA will close and reopen on its own. '
            + 'Your customers, bills and reminders are all safe - nothing is lost.',
        silent: false,
      }).show();
    }
  } catch (_) {}
  try {
    if (updateSplash && !updateSplash.isDestroyed()) return;
    updateSplash = new BrowserWindow({
      width: 480, height: 300, frame: false, resizable: false, movable: false,
      minimizable: false, maximizable: false, alwaysOnTop: true, center: true,
      skipTaskbar: false, title: 'Updating ASVA', backgroundColor: '#0b1220',
      icon: trayIcon(),
      webPreferences: { contextIsolation: true, nodeIntegration: false },
    });
    updateSplash.setMenuBarVisibility(false);
    const html = `<!doctype html><html><head><meta charset="utf-8"><style>
      *{box-sizing:border-box;margin:0} html,body{height:100%}
      body{background:#0b1220;color:#e8eefc;font-family:Segoe UI,system-ui,Arial,sans-serif;
        display:flex;flex-direction:column;align-items:center;justify-content:center;
        text-align:center;padding:28px;gap:14px;user-select:none}
      .ring{width:46px;height:46px;border:4px solid rgba(255,255,255,.15);
        border-top-color:#4f8cff;border-radius:50%;animation:spin 1s linear infinite}
      @keyframes spin{to{transform:rotate(360deg)}}
      h1{font-size:20px;font-weight:700;letter-spacing:.2px}
      p{font-size:14px;line-height:1.55;color:#b9c4dc;max-width:380px}
      .safe{font-size:13px;color:#8fe0a8;font-weight:600}
      .wait{font-size:12px;color:#7c88a3;margin-top:2px}
    </style></head><body>
      <div class="ring"></div>
      <h1>Updating ASVA${version ? (' to ' + version) : ''}&hellip;</h1>
      <p>ASVA will close and reopen by itself in about a minute.</p>
      <p class="safe">Your customers, bills and reminders are safe. Nothing is lost.</p>
      <p class="wait">Please do not turn off the computer.</p>
    </body></html>`;
    updateSplash.loadURL('data:text/html;charset=utf-8,' + encodeURIComponent(html));
    updateSplash.on('closed', () => { updateSplash = null; });
  } catch (_) {}
}

// Apply a downloaded update WITHOUT the "ASVA cannot be closed" installer prompt.
// Two things caused that prompt: (1) the window's close-confirm dialog blocked the
// installer's close request, and (2) wa_service runs as ASVA.exe (ELECTRON_RUN_AS_NODE),
// so a non-silent installer saw a lingering ASVA process. Fix: mark quitting (so the
// close-confirm is skipped), kill every child, give Windows a moment to reap them,
// then run the installer SILENTLY so it force-closes instead of prompting.
let _updateApplying = false;
function applyUpdateAndQuit() {
  if (_updateApplying) return;
  _updateApplying = true;
  app.isQuitting = true;
  // Show the reassuring "updating" splash BEFORE anything closes, and hide the main
  // window so the splash is the only thing on screen during the changeover.
  try { showUpdatingSplash(pendingUpdateVersion); } catch (e) {}
  // AND spawn the detached window that OUTLIVES this process, so the screen never
  // goes blank during the windowless NSIS reinstall (the real "app deleted" gap).
  try { spawnDetachedUpdatingWindow(pendingUpdateVersion); } catch (e) {}
  try { if (mainWindow && !mainWindow.isDestroyed()) mainWindow.hide(); } catch (e) {}
  try { stopAll(); } catch (e) {}
  // A clear pause so the "updating, will reopen, data safe" splash is read before
  // the process is replaced (the reinstall itself runs windowless; the durable
  // OS notification + welcome-back on relaunch cover that ~minute).
  // Hand over only once our children are really gone: NSIS cannot replace a
  // file that is still open, and a half-applied update is what makes an owner
  // think the app broke. Poll briefly, then go anyway rather than hang.
  const started = Date.now();
  const handOver = () => {
    try {
      if (autoUpdater) autoUpdater.quitAndInstall(true, true);   // isSilent, isForceRunAfter
      else app.quit();
    } catch (e) { try { app.quit(); } catch (_) {} }
  };
  const waitThenInstall = () => {
    if (childrenGone() || Date.now() - started > 12000) return handOver();
    try { stopAll(); } catch (e) {}
    setTimeout(waitThenInstall, 800);
  };
  setTimeout(waitThenInstall, 3200);
}

// ── Health polling (done in main to avoid renderer CORS) ──────────────────
function ping(url, cb, timeoutMs) {
  let req;
  try {
    req = httpMod(url).get(url, { timeout: timeoutMs || 2500, headers: { 'User-Agent': USER_AGENT } }, (res) => {
      let body = '';
      res.on('data', (d) => (body += d));
      res.on('end', () => cb(res.statusCode === 200, body));
    });
  } catch (e) { return cb(false, ''); }
  req.on('error', () => cb(false, ''));
  req.on('timeout', () => { req.destroy(); cb(false, ''); });
}

// POST JSON to the backend (used by the top-bar Reload button -> /admin/reload).
function httpPostJson(url, bodyObj, cb) {
  let data;
  try { data = Buffer.from(JSON.stringify(bodyObj)); } catch (e) { return cb(false, {}); }
  let req;
  try {
    const u = new URL(url);
    req = httpMod(url).request({
      hostname: u.hostname,
      port: u.port || (u.protocol === 'https:' ? 443 : 80),
      path: u.pathname + u.search,
      method: 'POST', timeout: 8000,
      headers: { 'Content-Type': 'application/json', 'Content-Length': data.length, 'User-Agent': USER_AGENT },
    }, (res) => {
      let body = '';
      res.on('data', (d) => (body += d));
      res.on('end', () => { let j = {}; try { j = JSON.parse(body); } catch (e) {} cb(res.statusCode === 200, j); });
    });
  } catch (e) { return cb(false, {}); }
  req.on('error', () => cb(false, {}));
  req.on('timeout', () => { req.destroy(); cb(false, {}); });
  req.write(data); req.end();
}

// ── WhatsApp lives on ASVA's server, not on this computer ────────────────
// There used to be two QRs: this laptop's wa_service on :3001, and the shop's
// own session on ASVA's server. The WhatsApp button only ever showed the
// laptop one, so every shop that scanned ended up on laptop transport - which
// only delivers while this computer is awake and linked, and whose queue then
// expires unsent. Worse, a shop that somehow scanned BOTH had two processes
// holding one number, which WhatsApp answers with a 440 and reads to the owner
// as "it keeps disconnecting".
//
// So there is now ONE QR and it belongs to the server. The session is created
// there by the scan itself - nothing is transferred afterwards, because a
// Baileys session cannot be moved. This window only displays it.
function waStatus(cb) {
  if (!CONFIG.token || !CONFIG.backendUrl) return cb({ reachable: false, ready: false, qr: null });
  const u = `${CONFIG.backendUrl}/admin/whatsapp/status?token=${encodeURIComponent(CONFIG.token)}`;
  ping(u, (ok, body) => {
    if (!ok) return cb({ reachable: false, ready: false, qr: null });
    let d = {};
    try { d = JSON.parse(body); } catch (e) { return cb({ reachable: true, ready: false, qr: null }); }
    if (d.phase === 'not_started') {
      // No session reserved yet (a fresh shop). Ask for one; the manager has a
      // process up within a minute and the next poll shows its QR.
      httpPostJson(`${CONFIG.backendUrl}/admin/whatsapp/start`, { token: CONFIG.token }, () => {});
      return cb({ reachable: true, ready: false, qr: null });
    }
    cb({ reachable: true, ready: d.phase === 'connected', qr: d.qr || null });
  }, 12000);   // a shop's uplink is slower than localhost ever was
}

// ── License heartbeat ─────────────────────────────────────────────────────
// Report this shop as alive to the central Command Center: machine + build
// version (so the operator sees who's on an old version) and pull back the
// subscription state. Liveness is ALSO covered by /tally/sync every ~60s; this
// adds the version/machine and keeps last_seen fresh even if Tally is closed.
let SERVER_VERSION = '';
let WA_READY = null;   // shop WhatsApp connected? (reported to the health center)
function httpGetJson(url, cb) {
  let req;
  try {
    const u = new URL(url);
    req = httpMod(url).request({
      hostname: u.hostname,
      port: u.port || (u.protocol === 'https:' ? 443 : 80),
      path: u.pathname + u.search,
      method: 'GET', timeout: 8000,
      headers: { 'User-Agent': USER_AGENT },
    }, (res) => {
      let body = '';
      res.on('data', (d) => (body += d));
      res.on('end', () => { let j = {}; try { j = JSON.parse(body); } catch (e) {} cb(res.statusCode === 200, j); });
    });
  } catch (e) { return cb(false, {}); }
  req.on('error', () => cb(false, {}));
  req.on('timeout', () => { req.destroy(); cb(false, {}); });
  req.end();
}

// ── Money-in ping ─────────────────────────────────────────────────────────
// A shop owner's strongest habit trigger is "you got paid". The backend flags a
// payment the moment a customer says they paid / sends a screenshot; we poll for
// those and fire a native notification. Clicking it opens the Payments tab.
// lastMoneySince starts at the server's clock (set on the first poll) so we
// never replay old captures as a burst of pings when the app launches.
let lastMoneySince = null;
let UI_LANG = 'english';   // the window's language, for localized status text
let EXPECTED_OPEN = 0;
// The tray tooltip is the "badge": it names how many payments are expected
// (customers who tapped Pay on the link) so a glance at the tray answers
// "anything waiting?" without opening the window.
function updateTrayBadge() {
  try {
    if (!tray) return;
    tray.setToolTip(EXPECTED_OPEN > 0
      ? `ASVA - ${EXPECTED_OPEN} payment${EXPECTED_OPEN > 1 ? 's' : ''} expected`
      : 'ASVA - running');
  } catch (_) {}
}
function pollMoneyIn() {
  if (!CONFIG.token) return;
  const since = lastMoneySince ? `&since=${encodeURIComponent(lastMoneySince)}` : '';
  // v=2: the server may also send "tapped Pay" events, each with its own
  // title/body. Older shells (no v) only ever get payment captures, so a tap
  // is never rendered through the "Money in" wording by mistake.
  httpGetJson(`${CONFIG.backendUrl}/admin/notifications?token=${encodeURIComponent(CONFIG.token)}${since}&v=2`,
    (ok, j) => {
      if (!ok || !j) return;
      if (j.now) lastMoneySince = j.now;         // advance the watermark
      if (typeof j.expected_open === 'number') { EXPECTED_OPEN = j.expected_open; updateTrayBadge(); }
      const events = Array.isArray(j.events) ? j.events : [];
      if (!events.length) return;
      if (!Notification || !Notification.isSupported || !Notification.isSupported()) return;
      // A new tap also asks Windows for attention (taskbar flash) once; the
      // notification alone is easy to miss behind Tally.
      if (events.some((e) => e.kind === 'tap')) { try { mainWindow && mainWindow.flashFrame(true); } catch (_) {} }
      for (const e of events) {
        try {
          const amt = e.amount ? ('₹' + Number(e.amount).toLocaleString('en-IN')) : '';
          const n = new Notification({
            title: e.title || (amt ? `Money in: ${amt}` : 'A customer says they paid'),
            body: e.body || `${e.party || 'A customer'} - open Payments to check and post to Tally.`,
            silent: false,
          });
          n.on('click', () => {
            try { if (mainWindow) { mainWindow.show(); mainWindow.focus(); mainWindow.flashFrame(false); } } catch (_) {}
            sendToWindow('focus-tab', { tab: 'payments' });
          });
          n.show();
        } catch (_) { /* a failed ping must never crash the app */ }
      }
    });
}

function sendHeartbeat() {
  if (!CONFIG.token) return;
  try {
    httpPostJson(`${CONFIG.backendUrl}/license/heartbeat`, {
      agent_token: CONFIG.token,
      machine_id: os.hostname(),
      agent_version: app.getVersion(),   // THIS shop's app build (e.g. 1.8.3), not the server's
      wa_ready: (typeof WA_READY === 'boolean') ? WA_READY : undefined,
    }, (ok, j) => {
      // If the server says this build is below the fleet floor, it is too old to
      // update itself (predates the self-updater). Auto-update can't rescue it,
      // so tell the owner plainly to reinstall the latest. Non-destructive nudge.
      if (ok && j && j.below_min) {
        sendToWindow('update', { state: 'required',
          version: j.latest_version || j.min_supported_version,
          url: `${CONFIG.backendUrl}/download` });
      }
      // Let the app adopt the server's saved language (fresh/re-paired laptop).
      if (ok && j && j.owner_language) {
        sendToWindow('lang', { language: j.owner_language });
      }
    });
  } catch (e) { /* never let a heartbeat crash the app */ }
}

function pollStatus() {
  const out = {};
  let pending = 3;
  const done = () => { if (--pending === 0) sendToWindow('status', out); };
  ping(`${CONFIG.backendUrl}/health`, (ok, b) => {
    out.backend = ok;
    if (ok) { try { const v = JSON.parse(b).version; if (v) SERVER_VERSION = v; } catch (e) {} }
    done();
  });
  waStatus((w) => {
    out.whatsapp = w.ready; out.whatsappReachable = w.reachable; out.whatsappQr = w.qr;
    if (w.reachable) WA_READY = !!w.ready;   // only trust a real answer
    done();
  });
  // Tally sync freshness for the top bar (label + dot colour + last-sync ISO).
  const su = CONFIG.token
    ? `${CONFIG.backendUrl}/admin/sync-status?token=${encodeURIComponent(CONFIG.token)}&lang=${encodeURIComponent(UI_LANG)}`
    : `${CONFIG.backendUrl}/health`;
  ping(su, (ok, b) => {
    if (ok) { try { const d = JSON.parse(b);
      out.tallyLabel = d.tally_label; out.tallyColor = d.tally_color;
      out.lastSyncedLabel = d.last_synced_label; out.lastSyncedAt = d.last_synced_at;
      // Onboarding-tour signals (verify each step is actually done).
      out.upi = d.upi; out.ownerNumber = d.owner_number;
      out.botNumber = d.bot_number; out.lastInboundAt = d.last_inbound_at;
      noteSyncValue(d.last_synced_at);
    } catch (e) {} }
    // ok here means the backend answered sync-status = backend is up.
    maybeKickStalledWatcher(ok);
    done();
  });
}

// After a silent auto-update the app relaunches on its own. If the version changed
// since last run, greet the owner so the reopen reads as "updated + everything's
// here", never as a mysterious fresh start. Best-effort; writes the new stamp either
// way so the greeting fires exactly once per update.
function maybeWelcomeAfterUpdate() {
  try {
    const cur = app.getVersion();
    let prev = '';
    try { prev = fs.readFileSync(VERSION_STAMP, 'utf8').trim(); } catch (_) {}
    if (prev && prev !== cur) {
      try {
        if (Notification && Notification.isSupported && Notification.isSupported()) {
          new Notification({
            title: `ASVA updated to ${cur}`,
            body: 'All your customers, bills and reminders are here - nothing was lost.',
            silent: false,
          }).show();
        }
      } catch (_) {}
      sendToWindow('updated-welcome', { version: cur, from: prev });
    }
    try { fs.writeFileSync(VERSION_STAMP, cur); } catch (_) {}
  } catch (_) {}
}

// After a SILENT update, Windows can drop our per-user Start-menu shortcut, so
// the app "disappears" from search - and the owner then reinstalls a STALE
// installer left in Downloads, downgrading themselves (the exact loop we saw).
// Self-heal it on every launch: recreate the Start-menu .lnk pointing at the
// CURRENT exe, so searching "ASVA" always finds the real app, never the setup.
function ensureStartMenuShortcut() {
  if (process.platform !== 'win32' || !app.isPackaged) return;
  try {
    const exe = app.getPath('exe');
    const et = JSON.stringify(exe);
    const wd = JSON.stringify(path.dirname(exe));
    const ic = JSON.stringify(exe + ',0');
    // Recreate the shortcut in BOTH the Start-menu Programs folder AND on the
    // Desktop, pointing at the CURRENT exe. A silent auto-update can leave the
    // old shortcuts orphaned (pointing at a path that no longer exists), so the
    // owner searches "ASVA", finds only the stale Setup in Downloads, and
    // reinstalls an OLD version - the exact downgrade loop. We overwrite the
    // .lnk every time (cheap) so search + desktop always reach the real app.
    const mk = (dirExpr) => (
      `$d=${dirExpr}; if($d -and (Test-Path $d)){` +
      `$l=Join-Path $d "ASVA.lnk";` +
      `$s=$w.CreateShortcut($l);` +
      `$s.TargetPath=${et};$s.WorkingDirectory=${wd};$s.IconLocation=${ic};` +
      `$s.Description="ASVA";$s.Save();}`
    );
    const ps = [
      '$ErrorActionPreference="SilentlyContinue";',
      '$w=New-Object -ComObject WScript.Shell;',
      mk('Join-Path $env:APPDATA "Microsoft\\Windows\\Start Menu\\Programs"'),
      mk('[Environment]::GetFolderPath("Desktop")'),
    ].join(' ');
    spawn('powershell.exe',
      ['-NoProfile', '-NonInteractive', '-WindowStyle', 'Hidden', '-Command', ps],
      { windowsHide: true, detached: true, stdio: 'ignore' }).unref();
  } catch (e) { /* best-effort; never block launch */ }
}

// ── Window + tray ─────────────────────────────────────────────────────────
function trayIcon() {
  const p = path.join(__dirname, 'icon.png');
  if (fs.existsSync(p)) return nativeImage.createFromPath(p);
  return nativeImage.createEmpty();
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1180,
    height: 800,
    title: 'ASVA',
    icon: trayIcon(),
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      webviewTag: true,
      contextIsolation: true,
      nodeIntegration: false,
    },
  });
  mainWindow.setMenuBarVisibility(false);
  // A fresh install opens the setup wizard; a paired one opens the dashboard.
  const loadUI = () => mainWindow.loadFile(path.join(
    __dirname, 'renderer', isPaired() ? 'index.html' : 'setup.html'));
  loadUI();
  mainWindow.webContents.on('did-finish-load', () => {
    if (pendingTab) { sendToWindow('focus-tab', { tab: pendingTab }); pendingTab = null; }
  });
  // If the whole UI process dies or hangs (the "everything goes blank" case),
  // rebuild it automatically instead of leaving a blank window.
  mainWindow.webContents.on('render-process-gone', (e, details) => {
    console.error('[main] renderer gone:', details && details.reason, '- reloading UI');
    setTimeout(() => { try { if (!mainWindow.isDestroyed()) loadUI(); } catch (_) {} }, 800);
  });
  mainWindow.webContents.on('unresponsive', () => {
    console.error('[main] renderer unresponsive - reloading UI');
    try { mainWindow.webContents.forcefullyCrashRenderer(); } catch (_) {}
  });
  // A failed initial load (rare) retries rather than sitting blank.
  mainWindow.webContents.on('did-fail-load', (e, code) => {
    if (code === -3) return; // aborted (normal on fast reloads)
    setTimeout(() => { try { if (!mainWindow.isDestroyed()) loadUI(); } catch (_) {} }, 1500);
  });
  // Closing the window CLOSES ASVA (after a confirm) and stops every background
  // process - it does NOT hide to the tray and keep running. The confirm makes
  // clear what stops, so nobody closes it by accident and wonders why bills
  // stopped going.
  mainWindow.on('close', (e) => {
    if (app.isQuitting) return;                 // a real quit is already underway
    // A downloaded update is waiting: closing = apply it. Never show the
    // close-confirm here, or it blocks the updater ("ASVA cannot be closed").
    if (updateReady) { e.preventDefault(); applyUpdateAndQuit(); return; }
    e.preventDefault();
    const { dialog } = require('electron');
    const choice = dialog.showMessageBoxSync(mainWindow, {
      type: 'question',
      buttons: ['Keep ASVA running', 'Close ASVA'],
      defaultId: 0,
      cancelId: 0,
      noLink: true,
      title: 'Close ASVA?',
      message: 'Close ASVA completely?',
      detail: 'While ASVA is closed it will not send bills or reminders and will '
            + 'not read new entries from Tally. Everything starts again the next '
            + 'time you open ASVA.',
    });
    if (choice === 1) { app.isQuitting = true; stopAll(); app.quit(); }
  });
}

function createTray() {
  try {
    tray = new Tray(trayIcon());
  } catch (e) { return; }
  tray.setToolTip('ASVA - running');
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: 'Open ASVA', click: () => mainWindow && mainWindow.show() },
    {
      label: 'Reload window (if blank)',
      click: () => { try { mainWindow && mainWindow.reload(); mainWindow && mainWindow.show(); } catch (e) {} },
    },
    {
      label: 'Restart all services',
      click: () => Object.keys(SPECS).forEach((n) => {
        const p = services[n] && services[n].proc;
        if (p) killTree(p); // exit handler auto-restarts it
      }),
    },
    { type: 'separator' },
    { label: 'Quit ASVA (stops reminders)', click: () => { stopAll(); app.quit(); } },
  ]));
  tray.on('click', () => mainWindow && mainWindow.show());
}

// ── IPC ───────────────────────────────────────────────────────────────────
ipcMain.handle('get-config', () => CONFIG);
ipcMain.handle('get-autostart', () => app.getLoginItemSettings().openAtLogin);
ipcMain.handle('set-autostart', (e, val) => {
  app.setLoginItemSettings({ openAtLogin: !!val });
  return app.getLoginItemSettings().openAtLogin;
});
ipcMain.handle('restart-service', (e, name) => {
  const p = services[name] && services[name].proc;
  if (p) killTree(p);
  else startService(name);
  return true;
});
// Recent service output for the "Show technical logs" panel. main keeps a ring
// buffer per service; the renderer pulls it on open so the box is never empty
// just because the interesting lines arrived before the window existed.
ipcMain.handle('get-logs', () => {
  const out = [];
  for (const name of Object.keys(logs)) {
    for (const line of logs[name]) out.push('[' + name + '] ' + line);
  }
  return out.join('');
});
// Change which Tally company ASVA reads, mid-run. Writes the new company, then
// restarts ONLY the Tally reader (never startAll - that would double-spawn
// WhatsApp + the drainer). The reader reads company_name fresh on start, so it
// begins reading the new company; the caller then forces a resync.
ipcMain.handle('change-company', async (e, name) => {
  const clean = String(name || '').trim();
  if (!clean) return { ok: false, error: 'No company chosen.' };
  const r = await runAgent(['--set-company', clean]);
  if (!r || !r.ok) return r || { ok: false, error: 'Could not save the company.' };
  Object.assign(CONFIG, loadConfig());        // pick up the new company_name
  const w = services.watcher && services.watcher.proc;
  if (w) killTree(w);                          // exit handler respawns it fresh
  else startService('watcher');
  return { ok: true, company: clean };
});
// Top-bar "Reload data" -> force an immediate Tally refresh (rate-limited to
// once/10min server-side). Returns {ok, cooldown, wait_min, detail}.
ipcMain.handle('tally-reload', () => new Promise((resolve) => {
  if (!CONFIG.token) return resolve({ ok: false, detail: 'no token' });
  httpPostJson(`${CONFIG.backendUrl}/admin/reload`, { token: CONFIG.token },
    (ok, j) => resolve(ok ? j : { ok: false, detail: 'backend down' }));
}));

// "Clean up removed parties" -> flag a reconcile; the agent's next outstanding
// push archives any party no longer in Tally (soft + reversible on the server).
ipcMain.handle('tally-reconcile', () => new Promise((resolve) => {
  if (!CONFIG.token) return resolve({ ok: false, detail: 'no token' });
  httpPostJson(`${CONFIG.backendUrl}/admin/reconcile`, { token: CONFIG.token },
    (ok, j) => resolve(ok ? j : { ok: false, detail: 'backend down' }));
}));

// ── Setup wizard IPC ──────────────────────────────────────────────────────
ipcMain.handle('pair-redeem', (e, code) => runAgent(['--pair', String(code || '').trim()]));
ipcMain.handle('pair-companies', () => runAgent(['--list-companies-json']));
// Connection doctor - runs the agent's --diagnose and returns its JSON verdict.
ipcMain.handle('run-diagnose', () => runAgent(['--diagnose'], 40000));
ipcMain.handle('pair-finish', async (e, company) => {
  if (company) {
    const r = await runAgent(['--set-company', String(company)]);
    if (!r.ok) return r;
  }
  Object.assign(CONFIG, loadConfig());   // pick up the identity we just wrote
  startAll();                            // WhatsApp + Tally reader come up now
  return { ok: true };
});
ipcMain.handle('open-dashboard', () => {
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.loadFile(path.join(__dirname, 'renderer', 'index.html'));
  }
  return true;
});
ipcMain.handle('wa-status', () => new Promise((resolve) => { waStatus(resolve); }));
// Relink goes through the backend too: the shop's session lives on the server
// and its child binds 127.0.0.1 there, so this window cannot reach it directly.
ipcMain.handle('wa-relink', () => new Promise((resolve) => {
  if (!CONFIG.token || !CONFIG.backendUrl) return resolve({ ok: false });
  httpPostJson(`${CONFIG.backendUrl}/admin/whatsapp/relink`, { token: CONFIG.token },
    (ok, body) => resolve({ ok: !!ok, body }));
}));
// Open a link in the owner's real browser (used by the "reinstall" bar to reach
// the download page). Only ever opens http(s) - never a local file or command.
ipcMain.handle('open-external', (e, url) => {
  try {
    const s = String(url || '');
    if (/^https?:\/\//i.test(s)) require('electron').shell.openExternal(s);
  } catch (_) {}
  return true;
});
// Persist the owner's chosen language on the server so the WhatsApp assistant
// answers in the same language as the app. Fire and forget.
ipcMain.handle('set-language', (e, l) => {
  // Remember it for the status poll too, so the top bar is not Hinglish
  // while the rest of the window is English.
  UI_LANG = (l === 'hinglish' || l === 'hindi') ? l : 'english';
  if (!CONFIG.token) return false;
  const lang = (l === 'hinglish') ? 'hinglish' : 'english';
  try {
    httpPostJson(`${CONFIG.backendUrl}/license/set-language`,
      { agent_token: CONFIG.token, language: lang }, () => {});
  } catch (_) {}
  return true;
});

// ── Auto-update (notice style) ─────────────────────────────────────────────
// The app quietly checks the ASVA server's /updates feed, downloads a newer
// build IN THE BACKGROUND (differential, so it's small), then just SHOWS the
// owner a "new version ready" bar. Nothing is forced: they press Restart when
// convenient, or it applies on the next quit. Because config + WhatsApp login
// live in userData now, the update never loses data. This is what turns "visit
// every shop to update" into "one push to the i3 updates everyone".
function setupAutoUpdate() {
  if (!app.isPackaged) return;               // dev has no installer to replace
  try { ({ autoUpdater } = require('electron-updater')); }
  catch (e) { console.error('[update] electron-updater not available:', (e && e.message) || e); return; }

  // Write the updater's own account of what happened. Without this its
  // errors go to a console that does not exist in a packaged app, which is
  // why "could not finish automatically" has never had a reason attached.
  const updLog = path.join(USER_DATA, 'update.log');
  const logLine = (level, msg) => {
    try {
      fs.appendFileSync(updLog,
        `${new Date().toISOString()} [${level}] ${msg}\n`, 'utf8');
    } catch (e) { /* logging must never break an update */ }
  };
  autoUpdater.logger = {
    info: (m) => logLine('info', m),
    warn: (m) => logLine('warn', m),
    error: (m) => logLine('error', (m && m.stack) || m),
    debug: () => {},
  };
  logLine('info', `--- ASVA ${app.getVersion()} starting update check ---`);

  // DO NOT add publisherName to build.win in package.json without also adding a
  // real code-signing certificate. electron-updater runs its Authenticode check
  // only when publisherName is set, and these builds are unsigned - so the check
  // could never pass, and EVERY auto-update died with "not signed by the
  // application owner ... signerCertificate null". That was the original reason
  // five releases in a row ended in a manual reinstall. Integrity is still
  // enforced: latest.yml carries the sha512 and is served over HTTPS.
  autoUpdater.autoDownload = true;           // fetch quietly in the background
  // NEVER let electron-updater install silently on quit. Its built-in
  // quit-install runs inside before-quit as the process dies, so it CANNOT show
  // our "updating" splash or notification - the app just vanishes for 30-60s,
  // which reads to a shopkeeper as "ASVA got deleted" (the exact panic we fix).
  // With this OFF, EVERY install goes through applyUpdateAndQuit() (splash +
  // durable notification), whether triggered by the "Restart to update" button
  // or by closing/quitting the app while an update is downloaded.
  autoUpdater.autoInstallOnAppQuit = false;
  // Differential (delta) downloads are ON: an update fetches only the CHANGED
  // bytes, which is fast when a release is small. Two rules keep it that way and
  // avoid the "stuck at 9%" that a HUGE delta caused through Cloudflare:
  //   1. the bundled Tally agent is rebuilt ONLY when tally_agent/ actually
  //      changes (a rebuild changes almost all of its bytes), and it is now built
  //      WITHOUT UPX so unchanged code stays byte-identical between releases;
  //   2. a release that DOES rebuild the agent is published WITHOUT its .blockmap
  //      so clients do one clean FULL download for that jump instead of a giant
  //      delta; ordinary (agent-unchanged) releases publish the .blockmap = fast
  //      delta. See deploy note / BACKUP-style runbook.
  //
  // In practice no release has published a .blockmap, so every client asked for
  // one, got a 404 (confirmed in the server log, for every version), and only
  // then fell back to a full download. Asking for a file we have decided never
  // to publish is a failure path running on every update for no benefit, so the
  // differential step is off. Turn it back on the day blockmaps are published.
  autoUpdater.disableDifferentialDownload = true;
  const notesOf = (info) => {
    const n = info && info.releaseNotes;
    if (!n) return '';
    if (Array.isArray(n)) return n.map((x) => (x && x.note) || x).join('\n');
    return String(n);
  };
  // A laptop sliding into standby mid-download is what "Network I/O
  // suspended" means: Windows pulls the network out from under the request and
  // electron-updater gives up instead of resuming. Hold the machine awake for
  // as long as a download is actually in flight, and never longer.
  const { powerSaveBlocker } = require('electron');
  let dlBlocker = null;
  const holdAwake = () => {
    try {
      if (dlBlocker === null) {
        dlBlocker = powerSaveBlocker.start('prevent-app-suspension');
        logLine('info', 'power save blocker on for the download');
      }
    } catch (e) { /* never let this stop an update */ }
  };
  const letSleep = () => {
    try {
      if (dlBlocker !== null && powerSaveBlocker.isStarted(dlBlocker)) {
        powerSaveBlocker.stop(dlBlocker);
      }
    } catch (e) { /* ignore */ }
    dlBlocker = null;
  };

  autoUpdater.on('update-available', (info) => {
    holdAwake();
    sendToWindow('update', { state: 'downloading', version: info && info.version, notes: notesOf(info) });
  });
  autoUpdater.on('download-progress', (p) =>
    sendToWindow('update', { state: 'downloading', percent: Math.round((p && p.percent) || 0) }));
  autoUpdater.on('update-downloaded', (info) => {
    letSleep();
    updateReady = true;                        // closing the window now applies it
    pendingUpdateVersion = (info && info.version) || '';  // shown on the updating splash
    sendToWindow('update', { state: 'ready', version: info && info.version, notes: notesOf(info) });
  });
  autoUpdater.on('update-not-available', () => { letSleep(); sendToWindow('update', { state: 'current' }); });
  autoUpdater.on('error', (err) => {
    letSleep();
    const why = (err && (err.message || err.code)) || String(err);
    console.error('[update] error:', why);
    logLine('error', why);
    // Pass the reason to the window: "could not finish" with no cause is not
    // something the owner can report and not something we can act on.
    sendToWindow('update', { state: 'error', reason: String(why).slice(0, 160) });
  });
  // The owner presses "Restart to update" -> apply now.
  ipcMain.handle('install-update', () => {
    try { applyUpdateAndQuit(); } catch (e) {}
    return true;
  });

  const check = (manual) => {
    if (manual) sendToWindow('update', { state: 'checking' });
    try { autoUpdater.checkForUpdates(); } catch (e) { sendToWindow('update', { state: 'error' }); }
  };
  // A manual "Check for updates" button (owner can pull an update the moment one
  // is published, instead of waiting for the 6-hour poll).
  ipcMain.handle('check-update', () => { check(true); return true; });
  setTimeout(check, 12 * 1000);              // shortly after launch
  setInterval(check, 3 * 60 * 60 * 1000);    // and every 3 hours after that
}

// Single instance - double-clicking the launcher again just focuses the app
if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on('second-instance', (_e, argv) => {
    if (!mainWindow) return;
    if (mainWindow.isMinimized()) mainWindow.restore();
    // Windows won't let a background app take the front while the owner uses another window: on top for a
    // moment does (the voice opened it; the owner is looking for it)
    mainWindow.setAlwaysOnTop(true);
    mainWindow.show(); mainWindow.focus();
    setTimeout(() => { try { mainWindow.setAlwaysOnTop(false); } catch (_) {} }, 600);
    const tab = linkTab(argv);
    if (tab) sendToWindow('focus-tab', { tab });
  });
  // asva:// opens this app (HKCU, no admin). In development the exe is electron.exe, so it needs the script path.
  try {
    if (process.defaultApp) app.setAsDefaultProtocolClient('asva', process.execPath, [path.resolve(process.argv[1])]);
    else app.setAsDefaultProtocolClient('asva');
  } catch (e) { console.error('[main] asva:// not registered:', e && e.message); }
  app.whenReady().then(() => {
    try { app.setAppUserModelId('com.asva.shop'); } catch (e) {}   // stable Windows identity for search/pin
    // We're back after a (possible) update: remove the flag so the detached
    // "Updating ASVA" window closes itself now that the real app is on screen.
    try { fs.unlinkSync(UPDATING_FLAG); } catch (_) {}
    // Window FIRST: the owner sees ASVA immediately instead of staring at
    // nothing while three child processes fight over the disk.
    freshAgentStart();
    createWindow();
    createTray();
    setTimeout(() => { if (!app.isQuitting) startAll(); }, 2500);
    // Keep the app findable in Windows search after an update. Run it NOW (so
    // even an open-then-close within seconds heals the shortcut), again shortly
    // after (in case the exe path settles late post-update), and once more on
    // quit - belt and suspenders, because losing this is what sends the owner
    // back to the stale Setup in Downloads.
    ensureStartMenuShortcut();
    setTimeout(ensureStartMenuShortcut, 3000);
    app.on('before-quit', ensureStartMenuShortcut);
    // Greet the owner if we just relaunched from an update (after the UI has loaded).
    setTimeout(maybeWelcomeAfterUpdate, 4000);
    pollStatus();
    setInterval(pollStatus, 5000);
    // Heartbeat once the backend is up, then every 30 min.
    setTimeout(sendHeartbeat, 25000);
    setInterval(sendHeartbeat, 30 * 60 * 1000);
    // Money-in ping: prime the watermark, then poll for new payment captures.
    setTimeout(pollMoneyIn, 30000);
    setInterval(pollMoneyIn, 25000);
    setupAutoUpdate();
  });
  // Window closed = ASVA closed. Stop everything and exit (no tray-only ghost).
  app.on('window-all-closed', () => { stopAll(); app.quit(); });
  app.on('before-quit', () => stopAll());
}
