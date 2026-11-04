"""End-to-end rehearsal of WhatsApp Embedded Signup + the Cloud API transport.

Real: ASVA's code (connect page, browser script, /complete, meta_signup,
cloud_api, whatsapp.send_message, the reminder composer, /webhooks/meta).
Simulated: Meta (SDK, popup, Graph API) and the database (in memory).
Safety: SUPABASE_URL is forced empty (an environment variable beats .env) and
asserted before the app is imported, and the app runs with lifespan off so the
scheduler never starts. Nothing leaves this machine.

Run before connecting the first real shop:  python deploy/rehearse_meta_signup.py
Needs: pip install playwright && python -m playwright install chromium
"""
import asyncio
import copy
import hashlib
import hmac
import json
import os
import sys
import threading
import time
import uuid
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import MagicMock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ.update(SUPABASE_URL="", SUPABASE_SERVICE_KEY="e2e-key", OPENWA_URL="http://127.0.0.1:9")
sys.path.insert(0, REPO)
sys.modules.setdefault("weasyprint", MagicMock())

import uvicorn                                   # noqa: E402
from fastapi import FastAPI, Request             # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

from app.config import settings                  # noqa: E402
assert not settings.supabase_url, "refusing to run: a real database is configured"
from app.main import app                         # noqa: E402
from app.models import MessageType, Plan         # noqa: E402
from app.routers import wa_connect, webhooks     # noqa: E402
from app.services import bot, cloud_api, meta_signup, whatsapp  # noqa: E402

BIZ = str(uuid.uuid4())
WABA, PHONE = "102290129340398", "106540352242922"
ASVA, GRAPH = 8770, 8771
for k, v in {"meta_signup_enabled": True, "meta_app_id": "123", "meta_app_secret": "s3cret",
             "meta_config_id": "987", "meta_system_user_id": "555",
             "meta_system_user_token": "SYSTEM-TOKEN", "send_via_outbox": False,
             "public_base_url": f"http://127.0.0.1:{ASVA}"}.items():
    setattr(settings, k, v)


# ── the database, in memory ────────────────────────────────────────────────
class Q:
    def __init__(self, db, name):
        self.db, self.name, self.f, self.op, self.payload, self.n = db, name, [], "select", None, None
        self.conflict, self.one = None, False

    def select(self, *a, **k): return self
    def eq(self, c, v): self.f.append(lambda r: str(r.get(c)) == str(v)); return self
    def in_(self, c, vs): vs = [str(x) for x in vs]; self.f.append(lambda r: str(r.get(c)) in vs); return self
    def gt(self, c, v): self.f.append(lambda r: str(r.get(c) or "") > str(v)); return self
    def order(self, *a, **k): return self
    def limit(self, n): self.n = n; return self
    def single(self): self.one = True; return self
    def insert(self, row): self.op, self.payload = "insert", row; return self
    def upsert(self, row, on_conflict=None): self.op, self.payload, self.conflict = "upsert", row, on_conflict; return self
    def update(self, patch): self.op, self.payload = "update", patch; return self

    def execute(self):
        rows = self.db.t.setdefault(self.name, [])
        if self.op == "insert":
            new = dict(self.payload, id=self.payload.get("id") or str(uuid.uuid4()))
            rows.append(new)
            return MagicMock(data=[copy.deepcopy(new)])
        if self.op == "upsert":
            key = self.conflict
            rows[:] = [r for r in rows if not key or r.get(key) != self.payload.get(key)]
            rows.append(dict(self.payload))
            return MagicMock(data=[dict(self.payload)])
        hit = [r for r in rows if all(f(r) for f in self.f)]
        if self.op == "update":
            for r in hit:
                r.update(self.payload)
            return MagicMock(data=copy.deepcopy(hit))
        hit = copy.deepcopy(hit[: self.n] if self.n else hit)
        return MagicMock(data=(hit[0] if hit else None) if self.one else hit)


class DB:
    def __init__(self):
        self.t, self.rpcs = {}, []

    def table(self, name): return Q(self, name)

    def rpc(self, name, args):
        self.rpcs.append(name)
        return MagicMock(execute=lambda: MagicMock(data={"allowed": True, "count": 1, "source": "plan"}))


db = DB()
db.t["businesses"] = [{"id": BIZ, "business_name": "Gupta Electricals", "plan": "pro",
                       "whatsapp_number": "919444294894", "upi_vpa": "gupta@ybl",
                       "plan_expires_on": (date.today() + timedelta(days=300)).isoformat(),
                       "subscription_status": "active", "price_version": "2026-11",
                       "msg_language": "english", "reminder_batches": None}]
for mod in (wa_connect,):
    mod.get_client = lambda: db
for mod in (whatsapp, webhooks):
    mod.require_db = lambda: db

# ── Meta's Graph API, simulated ────────────────────────────────────────────
graph_calls = []
graph = FastAPI()


@graph.api_route("/{path:path}", methods=["GET", "POST"])
async def graph_any(path: str, request: Request):
    body = (await request.body()).decode() or ""
    graph_calls.append((request.method, "/" + path, dict(request.query_params),
                        request.headers.get("authorization"), body))
    if path.endswith("oauth/access_token"):
        ok = request.query_params.get("code") == "CODE-OK"
        return {"access_token": "BUSINESS-TOKEN"} if ok else {"error": {"message": "bad code"}}
    if path.endswith("/messages"):
        return {"messaging_product": "whatsapp", "messages": [{"id": "wamid.E2E1"}]}
    if path.endswith("/message_templates"):
        return {"id": "tpl", "status": "PENDING", "category": "UTILITY"}
    return {"success": True}


meta_signup.GRAPH = cloud_api.GRAPH = f"http://127.0.0.1:{GRAPH}"


def serve(application, port):
    server = uvicorn.Server(uvicorn.Config(application, host="127.0.0.1", port=port,
                                           lifespan="off", log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            return server
        time.sleep(0.05)
    raise SystemExit(f"server on {port} did not start")


serve(graph, GRAPH)
serve(app, ASVA)

FB_SDK = """window.FB = {init: function () {}, login: function (cb, opts) {
  window.__login = opts;
  var f = document.createElement('iframe'); f.src = 'https://www.facebook.com/__e2e_popup';
  document.body.appendChild(f);
  setTimeout(function () { cb({authResponse: {code: 'CODE-OK'}}); }, 400);
}};
setTimeout(function () { window.fbAsyncInit && window.fbAsyncInit(); }, 0);"""
POPUP = ("<script>parent.postMessage(JSON.stringify({type: 'WA_EMBEDDED_SIGNUP', "
         "event: 'FINISH_WHATSAPP_BUSINESS_APP_ONBOARDING', "
         f"data: {{waba_id: '{WABA}', phone_number_id: '{PHONE}'}}}}), '*');</script>")

results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail and not ok else ""))


# ── 1. the owner connects their WhatsApp in a browser ─────────────────────
with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page()
    page.route("https://connect.facebook.net/**", lambda r: r.fulfill(
        status=200, content_type="application/javascript", body=FB_SDK))
    page.route("https://www.facebook.com/__e2e_popup", lambda r: r.fulfill(
        status=200, content_type="text/html", body=POPUP))
    token = meta_signup.connect_token(BIZ)
    page.goto(f"http://127.0.0.1:{ASVA}/connect/whatsapp/{token}")
    check("connect page names the shop", "Gupta Electricals" in page.content())
    page.wait_for_selector("#go:not([disabled])", timeout=5000)
    page.click("#go")
    page.wait_for_function("document.getElementById('s').textContent.indexOf('Connected') === 0",
                           timeout=10000)
    status = page.text_content("#s")
    login = page.evaluate("window.__login")
    browser.close()

check("browser shows 'Connected'", status.startswith("Connected"), status)
check("popup launched with coexistence + config id",
      login["extras"]["featureType"] == "whatsapp_business_app_onboarding"
      and login["config_id"] == "987" and login["response_type"] == "code", json.dumps(login))

paths = [(m, pth) for m, pth, *_ in graph_calls]
check("code exchanged for a token", paths[0] == ("GET", "/v27.0/oauth/access_token")
      and graph_calls[0][2].get("code") == "CODE-OK", str(paths[:1]))
check("webhooks subscribed on the shop's account", ("POST", f"/v27.0/{WABA}/subscribed_apps") in paths)
assigned = [c for c in graph_calls if c[1] == f"/v27.0/{WABA}/assigned_users"]
check("ASVA's system user given MANAGE", assigned and assigned[0][2] == {"user": "555", "tasks": '["MANAGE"]'})
check("number not re-registered (coexistence)", not any(pth.endswith("/register") for _, pth in paths))
tpls = [json.loads(c[4]) for c in graph_calls if c[1].endswith("/message_templates")]
check("both templates submitted as UTILITY", sorted(t["name"] for t in tpls) ==
      ["asva_new_bill", "asva_payment_reminder"] and all(t["category"] == "UTILITY" for t in tpls))
acct = db.t.get("wa_cloud_accounts", [])
check("shop's account recorded, connected", len(acct) == 1 and acct[0]["phone_number_id"] == PHONE
      and acct[0]["status"] == "connected" and acct[0]["coexistence"] is True, str(acct))
check("business token never stored", "BUSINESS-TOKEN" not in json.dumps(db.t, default=str))

# ── 2. the real reminder composer sends through the official API ──────────
graph_calls.clear()
today = date.today()
entry = {"client": {"id": str(uuid.uuid4()), "name": "Ramesh Traders", "whatsapp_number": "919812345678",
                    "language": "hi", "reminder_batch": None},
         "total": Decimal("18400"),
         "bills": [{"id": str(uuid.uuid4()), "invoice_number": "4021", "outstanding": 18400,
                    "invoice_date": (today - timedelta(days=42)).isoformat(),
                    "due_date": (today - timedelta(days=12)).isoformat()}]}
ok, line = asyncio.run(bot._send_consolidated_reminder(db.t["businesses"][0], entry))
sends = [c for c in graph_calls if c[1] == f"/v27.0/{PHONE}/messages"]
check("reminder handed to Meta from the shop's number", ok and len(sends) == 1, line)
if sends:
    body = json.loads(sends[0][4])
    fields = [x["text"] for x in body["template"]["components"][0]["parameters"]]
    check("sent as the approved utility template, with ASVA's token",
          body["type"] == "template" and body["template"]["name"] == "asva_payment_reminder"
          and sends[0][3] == "Bearer SYSTEM-TOKEN" and body["to"] == "919812345678")
    check("fields: due-date wording, pay link, no line breaks",
          fields[3] == "invoice 4021 (12 days overdue)" and "/pay/" in fields[4]
          and all("\n" not in f for f in fields), json.dumps(fields))
msg = [m for m in db.t.get("messages", []) if m.get("aisensy_message_id") == "wamid.E2E1"]
check("message logged with Meta's id", len(msg) == 1 and msg[0]["delivery_status"] == "sent")


# ── 3. Meta's webhook: the customer replies, then the receipt arrives ──────
def signed_post(body):
    import httpx
    raw = json.dumps(body).encode()
    sig = "sha256=" + hmac.new(b"s3cret", raw, hashlib.sha256).hexdigest()
    return httpx.post(f"http://127.0.0.1:{ASVA}/webhooks/meta", content=raw,
                      headers={"x-hub-signature-256": sig, "content-type": "application/json"})


seen = []


async def fake_handle(sender, text, **kw):
    seen.append((sender, text, kw))
    return ""


bot.handle = fake_handle
reply = {"entry": [{"changes": [{"field": "messages", "value": {
    "metadata": {"phone_number_id": PHONE},
    "messages": [{"from": "919812345678", "id": "wamid.IN1", "type": "text", "text": {"body": "PAID"}}],
    "statuses": [{"id": "wamid.E2E1", "status": "delivered"}]}}]}]}
r1, r2 = signed_post(reply), signed_post(reply)
check("signed webhook accepted", r1.status_code == 200 and r2.status_code == 200)
check("reply routed to silent capture once, for this shop",
      len(seen) == 1 and seen[0][1] == "PAID" and seen[0][2].get("business_id") == BIZ
      and seen[0][2].get("channel") == "shop", str(seen))
check("delivery receipt recorded", msg and db.t["messages"][db.t["messages"].index(
    next(m for m in db.t["messages"] if m.get("aisensy_message_id") == "wamid.E2E1"))]["delivery_status"] == "delivered")
import httpx  # noqa: E402
check("unsigned webhook refused", httpx.post(f"http://127.0.0.1:{ASVA}/webhooks/meta",
                                            content=b"{}").status_code == 403)

print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
