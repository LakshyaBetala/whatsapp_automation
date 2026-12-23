import argparse
import asyncio
import base64
import calendar
import os
import re
import shutil
import sys
import httpx
import logging
from datetime import date, datetime, timedelta
from config import load_config, save_config, company_entries
import tally_xml

# One certificate context for the whole run. httpx otherwise reads the CA file again for every client: 0.4 s of
# CPU a call, and in the packaged exe every send fails once Windows has cleaned that file out of %TEMP%.
_SSL = httpx.create_ssl_context()


def _attach_tally_pdfs(vouchers: list, pdf_dir: str) -> int:
    """For new Sales vouchers, attach Tally's own exported invoice PDF from
    pdf_dir (as base64) so the customer receives the EXACT Tally bill.

    Robust to filename format: tries Sales_<voucher>.pdf and <voucher>.pdf
    first, then falls back to ANY .pdf in the folder whose name contains the
    voucher number (case-insensitive). Returns how many were attached."""
    if not pdf_dir or not os.path.isdir(pdf_dir):
        return 0
    try:
        files = [f for f in os.listdir(pdf_dir) if f.lower().endswith('.pdf')]
    except Exception:
        return 0
    by_lower = {f.lower(): f for f in files}
    attached = 0
    for v in vouchers:
        if v.get('voucher_type') != 'Sales':
            continue
        num = (v.get('voucher_number') or '').strip()
        if not num:
            continue
        match = None
        for name in (f"Sales_{num}.pdf", f"{num}.pdf", f"Sales_{num.lower()}.pdf"):
            if name.lower() in by_lower:
                match = by_lower[name.lower()]
                break
        if not match:                      # fallback: any pdf containing the voucher no
            nl = num.lower()
            match = next((f for f in files if nl in f.lower()), None)
        if match:
            try:
                src = os.path.join(pdf_dir, match)
                with open(src, 'rb') as fh:
                    v['pdf_base64'] = base64.b64encode(fh.read()).decode('ascii')
                v['_pdf_src'] = src   # remembered so run_watch can move it after send
                attached += 1
            except Exception:
                pass
    return attached

def _voucher_from_filename(name: str) -> str:
    """The bill number inside an exported file name.

    Tally and the shops' own exports use Sales_<no>.pdf, <no>.pdf, and
    sometimes <no> with a suffix. Strip the extension and the common prefix
    and hand the rest to the backend, which matches on the voucher number or
    the invoice number.
    """
    base = os.path.splitext(os.path.basename(name))[0].strip()
    for prefix in ("Sales_", "sales_", "Invoice_", "invoice_", "Bill_", "bill_"):
        if base.startswith(prefix):
            base = base[len(prefix):]
            break
    return base.strip().strip("-_ ")


async def deliver_leftover_pdfs(config: dict, pdf_dir: str, limit: int = 20) -> int:
    """Send bills whose PDF is in the folder but matched no voucher this sync.

    This is the path for an OLD bill: the owner exported it deliberately, so
    age is not a reason to stay quiet. Each file ends up in /sent or /skipped,
    never back in the folder, so one file is never sent twice.
    """
    if not pdf_dir or not os.path.isdir(pdf_dir):
        return 0
    try:
        files = [f for f in os.listdir(pdf_dir)
                 if f.lower().endswith('.pdf')
                 and os.path.isfile(os.path.join(pdf_dir, f))]
    except Exception:
        return 0
    sent = 0
    for fname in files[:limit]:
        src = os.path.join(pdf_dir, fname)
        vnum = _voucher_from_filename(fname)
        if not vnum:
            continue
        try:
            with open(src, 'rb') as fh:
                b64 = base64.b64encode(fh.read()).decode('ascii')
        except Exception as e:
            log_and_print(f"Could not read {fname}: {e}", is_error=True)
            continue
        try:
            res = await send_to_backend(
                config['backend_url'], '/tally/bill-pdf', config['agent_token'],
                {"business_id": config['business_id'],
                 "agent_token": config['agent_token'],
                 "voucher_number": vnum,
                 "pdf_base64": b64})
        except Exception as e:
            log_and_print(f"Could not send {fname} yet: {e}", is_error=True)
            continue        # leave it in the folder and try again next tick
        ok = bool(res.get('sent'))
        dest = 'sent' if ok else 'skipped'
        if ok:
            log_and_print(f"Bill {vnum} sent on WhatsApp to {res.get('party') or 'the customer'}.")
            sent += 1
        else:
            log_and_print(f"Bill {vnum} was NOT sent: {res.get('reason') or 'unknown reason'}",
                          is_error=True)
        try:
            dest_dir = os.path.join(pdf_dir, dest)
            os.makedirs(dest_dir, exist_ok=True)
            shutil.move(src, os.path.join(dest_dir, fname))
        except Exception as e:
            log_and_print(f"Could not move {fname} to {dest}: {e}", is_error=True)
    return sent


# Setup file logging
logging.basicConfig(
    filename='agent.log',
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)

def log_and_print(msg: str, is_error=False):
    # flush=True is essential: the packaged .exe's stdout is a pipe (not a tty),
    # so Python fully-buffers it and the desktop app's log panel would stay empty
    # until the buffer filled (often never). Flushing streams every line live.
    if is_error:
        logging.error(msg)
        print(f"ERROR: {msg}", flush=True)
    else:
        logging.info(msg)
        print(msg, flush=True)


def emit_progress(done: int, total: int, label: str = "") -> None:
    """Machine-readable sync progress for the desktop app. The desktop parses
    'ASVA_PROGRESS done/total label' out of the agent's stdout and shows a real
    percentage bar. Harmless as a plain line when run from a CLI (no parser)."""
    try:
        print(f"ASVA_PROGRESS {int(done)}/{int(total)} {label}".rstrip(), flush=True)
    except Exception:
        pass


def emit_alive() -> None:
    """Tells the desktop app this loop is still turning, so 'Tally is closed' is not mistaken for a hung reader."""
    try:
        print("ASVA_ALIVE", flush=True)
    except Exception:
        pass


# Identifiable User-Agent on every call to the ASVA server. Without it,
# Cloudflare's bot check bans the request (HTTP 403, "error code: 1010") and the
# whole thin client silently stops working. See tally_agent/pair.py.
USER_AGENT = "Mozilla/5.0 (compatible; ASVA-Agent/1.6.0; +https://tryasva.com)"

# Folder ASVA watches for Tally-exported bill PDFs. The owner points Tally's
# invoice export/print-to-PDF at this same folder; the moment a PDF lands here,
# the watcher reads that bill and sends it on WhatsApp. Defaulted here so a fresh
# install watches a known folder even if config.json never set it.
DEFAULT_BILL_PDF_DIR = r"C:\ASVA\bills"


async def post_to_tally(host: str, port: int, payload: str, timeout: float = 180.0) -> bytes:
    url = f"http://{host}:{port}"
    async with httpx.AsyncClient(verify=_SSL, timeout=timeout) as client:
        resp = await client.post(url, data=payload, headers={"Content-Type": "text/xml"})
        resp.raise_for_status()
        return resp.content

async def fetch_and_parse(config: dict, query: str, timeout: float = 180.0) -> str:
    raw = await post_to_tally(config['tally_host'], config['tally_port'], query, timeout)
    return tally_xml.sanitize_xml(raw)


def readiness_decision(open_companies, company, ready_since, now, warmup_s):
    """Pure, testable gate for "is Tally safe to read heavily right now?".

    Tally opened AFTER ASVA (or still loading a company) will crash with a Memory
    Access Violation if hit with a big debtor/bill export before its data is fully
    in memory. So we only green-light a heavy read when Tally answers a tiny
    company-list query, THIS company is in the open list, AND a warm-up grace
    period has passed since it first looked ready.

      open_companies : list of open company names, or None if Tally did not answer
      ready_since    : monotonic time it first looked ready this streak, or None
      now            : current monotonic time
      warmup_s       : seconds to wait after it first looks ready

    Returns (ready: bool, new_ready_since). A dropout (Tally not answering, or the
    company gone) resets ready_since to None so the warm-up restarts next time.
    """
    if open_companies is None:
        return False, None
    want = (company or "").strip().lower()
    if want and not any((c or "").strip().lower() == want for c in open_companies):
        return False, None                      # HTTP up but our company not loaded yet
    rs = now if ready_since is None else ready_since
    return (now - rs >= max(0, warmup_s)), rs


_FY_SUFFIX_RE = re.compile(r"\s*-\s*\((?:from\s+)?[^)]*\)\s*$", re.I)


def strip_fy_suffix(name: str) -> str:
    """Drop trailing financial-year suffixes Tally companies carry.

    Real examples from the fleet:
      'SRI SHANKAR AGENCIES - (from 1-Apr-24)'
      'SUPREME PETRO CHEMICALS - (25-26)'
      'SURBHI ENTERPRISES - (from 1-Apr-2019) - (from 1-Apr-2020) - (from 1-Apr-2021)'
    The last one is why this loops: a company can accumulate several suffixes.
    """
    prev, s = None, (name or "").strip()
    while s != prev:
        prev = s
        s = _FY_SUFFIX_RE.sub("", s).strip()
    return s


def fy_rollover_candidate(configured: str, open_companies):
    """The open company that looks like `configured` rolled into a new FY, else None.

    Every April a shop opens next year's company and the old name disappears. The
    configured name then matches nothing, the readiness gate says "not ready", and
    ASVA silently stops syncing - a predictable, fleet-wide annual outage with no
    error shown to anyone.

    Deliberately CONSERVATIVE so it scales without ever guessing wrong:
      * if the configured company IS open, there is nothing to roll over;
      * otherwise compare FY-stripped, whitespace/case-normalised base names;
      * suggest ONLY when EXACTLY ONE open company matches that base. Two
        candidates (or none) -> None, and a human decides.
    Pure - unit tested.
    """
    if not configured or not open_companies:
        return None
    norm = _norm_company
    want = norm(configured)
    if any(norm(c) == want for c in open_companies):
        return None                      # already open: no rollover
    base = norm(strip_fy_suffix(configured))
    if not base:
        return None
    hits = [c for c in open_companies if norm(strip_fy_suffix(c)) == base]
    return hits[0] if len(hits) == 1 else None


def _norm_company(s: str) -> str:
    return " ".join((s or "").split()).casefold()


def cooldown_active(last_failure, now, cooldown_s) -> bool:
    """True while Tally must be left completely alone after a read that failed.

    A heavy read that throws usually means Tally just DIED mid-export (the Memory
    Access Violation that closes it). Retrying straight away hits a Tally that is
    restarting and loading - which crashes it again, in a loop. So after any heavy
    failure we stop touching Tally at all for `cooldown_s`, then restart the whole
    warm-up. Pure function - unit tested.
    """
    if last_failure is None:
        return False
    return (now - last_failure) < max(0, cooldown_s)


async def fetch_masters(config: dict, company: str, debtor_groups) -> str:
    """Memory-safe debtor-masters fetch.

    Tally's full all-ledger export (build_masters_query) is what trips
    TallyPrime's Memory Access Violation and closes Tally on a big shop. This
    fetches only the DEBTOR ledgers, in small batches of route-groups, so every
    request stays tiny (verified: ~0.3 MB/batch, ~2s total on a 937-debtor shop
    vs a multi-MB single export). Returns the same merged LEDGER document
    parse_masters expects. If batching yields nothing (an unusual group tree,
    a Tally quirk), it falls back to the single full query so behaviour never
    regresses. Use ONLY for debtor masters - callers that need Cash/Bank or other
    non-debtor ledgers must keep build_masters_query."""
    try:
        groups = sorted(debtor_groups or [])
        if groups:
            parts, batch = [], 25
            for i in range(0, len(groups), batch):
                parts.append(await fetch_and_parse(
                    config, tally_xml.build_masters_query_for_groups(groups[i:i + batch], company)))
            merged = tally_xml.merge_ledger_collections(parts)
            if '<LEDGER' in merged:
                return merged
    except Exception as e:                                    # noqa: BLE001
        log_and_print(f"Chunked masters fetch failed ({e}); using the full query.", is_error=True)
    return await fetch_and_parse(config, tally_xml.build_masters_query(company))

async def check_pending_refresh(config: dict) -> dict:
    """Did the owner press 'Reload data' (requested) or 'Clean up removed parties'
    (reconcile) on the dashboard? Returns {"requested": bool, "reconcile": bool} so
    we refresh outstanding immediately, optionally archiving parties gone from
    Tally, instead of waiting for the auto cycle."""
    try:
        base = config['backend_url'].rstrip('/')
        params = {"business_id": config['business_id'], "agent_token": config['agent_token']}
        async with httpx.AsyncClient(verify=_SSL, timeout=15.0, headers={"User-Agent": USER_AGENT}) as client:
            resp = await client.get(f"{base}/tally/pending-refresh", params=params)
            resp.raise_for_status()
            j = resp.json()
            return {"requested": bool(j.get("requested")), "reconcile": bool(j.get("reconcile"))}
    except Exception:
        return {"requested": False, "reconcile": False}


async def send_to_backend(url: str, endpoint: str, token: str, payload: dict):
    full_url = f"{url.rstrip('/')}/{endpoint.lstrip('/')}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
    }
    async with httpx.AsyncClient(verify=_SSL, timeout=300.0) as client:
        resp = await client.post(full_url, json=payload, headers=headers)
        resp.raise_for_status()
        return resp.json()


# ── Outbox drain (thin client) ────────────────────────────────────────────
# The shop has no database key. It pulls its own queued customer sends from the
# server and delivers each from the shop's WhatsApp (localhost:3001), then acks
# the outcome. The server owns the queue, the send window, and the audit trail;
# this loop is only the WhatsApp exit. A transient failure (shop WhatsApp not
# linked) leaves the item queued for the next cycle - nothing is ever lost.

def _shop_wa_url(config: dict) -> str:
    return str(config.get("shop_wa_url") or "http://localhost:3001").rstrip("/")


def _drain_transient(exc: Exception) -> bool:
    if isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout)):
        return True                                   # wa_service not up yet
    msg = str(exc).lower()
    return "503" in msg or "not ready" in msg         # up, but WhatsApp not linked


async def _drain_once(config: dict) -> int:
    import random
    base = config["backend_url"].rstrip("/")
    token = config["agent_token"]
    wa = _shop_wa_url(config)
    sent = 0
    async with httpx.AsyncClient(verify=_SSL, timeout=60.0, headers={"User-Agent": USER_AGENT}) as http:
        r = await http.post(f"{base}/license/outbox/pull",
                            json={"agent_token": token, "limit": 10})
        if r.status_code != 200:
            return 0
        items = r.json().get("items", [])
        for i, it in enumerate(items):
            if sent:
                await asyncio.sleep(random.uniform(8, 20))   # human pacing
            status, err, msg_id = "sent", None, None
            attempts = int(it.get("attempts", 0)) + 1
            try:
                resp = await http.post(f"{wa}/api/wa/send", json=it["payload"])
                resp.raise_for_status()
                data = resp.json()
                if not data.get("success", True):
                    raise RuntimeError(data.get("error", "wa_service reported failure"))
                msg_id = data.get("messageId")
                sent += 1
            except Exception as exc:                          # noqa: BLE001
                # Transient (WhatsApp session down / service not up) -> keep queued
                # and retry next cycle. A per-message failure (wa_service returned
                # success:false, e.g. not on WhatsApp) is permanent -> mark failed
                # and CONTINUE so one bad recipient never blocks the rest.
                status = "queued" if _drain_transient(exc) else "failed"
                err = str(exc)[:300]
            await http.post(f"{base}/license/outbox/ack",
                            json={"agent_token": token, "id": it["id"],
                                  "status": status, "attempts": attempts,
                                  "error": err, "message_id": msg_id})
            # Only STOP the batch when the WhatsApp session is genuinely down and
            # nothing has sent yet - hammering a down session is pointless. A
            # permanent per-message failure does NOT stop the batch (we continue to
            # the next row), so one poison recipient can't starve newer reminders.
            if status == "queued" and sent == 0:
                break               # shop WhatsApp offline - stop, retry next cycle
    return sent


async def run_drain_outbox(config: dict, interval: int = 20) -> None:
    """Deliver EVERY connected company's queued sends from this shop's ONE number.

    GAP-2 (silent data loss): this used to drain the PRIMARY token only, so a
    second company's reminders queued up forever and were never sent - the shop
    looked perfectly healthy (it synced, it listed debtors) while nothing went out.

    GAP-5 (ban safety): every company shares ONE physical WhatsApp number, so they
    must share ONE pacing budget. Draining them SEQUENTIALLY inside this single
    loop is what enforces that - two companies can no longer double the number's
    send rate, and bursts are the #1 ban trigger.

    The company list is re-read each cycle so `--add-company` takes effect without
    restarting the app.
    """
    entries = company_entries(config)
    log_and_print("Outbox drainer started for %d company(ies): %s"
                  % (len(entries), ", ".join(e["company_name"] for e in entries)))
    while True:
        try:                                  # pick up a newly added company
            entries = company_entries(load_config()) or entries
        except Exception:
            pass                              # keep the last good list
        for e in entries:
            try:
                n = await _drain_once(e)
                if n:
                    log_and_print(f"Outbox [{e['company_name']}]: delivered {n} message(s).")
            except Exception as ex:           # never let the loop die
                log_and_print(f"Outbox drainer error [{e.get('company_name')}] "
                              f"(continuing): {ex}", is_error=True)
        await asyncio.sleep(interval)


# ── Payment-entry drain (PAID -> queue -> confirm -> Tally) ────────────────
# The owner confirms a receipt in the app; it is held on the backend as
# 'confirmed'. This loop pulls confirmed receipts, allocates the amount FIFO
# against the party's OWN open bills in Tally (exact Agst Refs), writes the
# Receipt voucher, verifies Tally accepted it, and reports the outcome back. It
# only touches Tally when there is something to post, so it stays cheap.

async def _push_deposit_ledgers(config: dict) -> int:
    """Cache the shop's Cash/Bank ledger names on the backend so the confirm
    popup can offer the owner their own deposit accounts."""
    try:
        masters_xml = await fetch_and_parse(config, tally_xml.build_masters_query(config['company_name']))
        ledgers = tally_xml.parse_cash_bank_ledgers(masters_xml)
        if not ledgers:
            return 0
        base = config['backend_url'].rstrip('/')
        async with httpx.AsyncClient(verify=_SSL, timeout=30.0, headers={"User-Agent": USER_AGENT}) as http:
            await http.post(f"{base}/tally/deposit-ledgers", json={
                "business_id": config['business_id'],
                "agent_token": config['agent_token'],
                "ledgers": ledgers})
        return len(ledgers)
    except Exception as e:
        log_and_print(f"Deposit-ledger push failed (continuing): {e}", is_error=True)
        return 0


async def _push_stock_items(config: dict) -> int:
    """Send the shop's stock items to the backend so customers' orders can be
    matched to them. Heavy read, so only for Order Desk shops, on a slow beat."""
    xml = await fetch_and_parse(config, tally_xml.build_stock_items_query(config['company_name']))
    items = tally_xml.parse_stock_items(xml)
    if not items:
        return 0
    base = config['backend_url'].rstrip('/')
    async with httpx.AsyncClient(verify=_SSL, timeout=120.0, headers={"User-Agent": USER_AGENT}) as http:
        r = await http.post(f"{base}/tally/stock-items", json={
            "business_id": config['business_id'], "agent_token": config['agent_token'],
            "items": items})
        r.raise_for_status()
        return int(r.json().get("stored") or 0)


async def run_orders_drain(config: dict) -> tuple[int, bool]:
    """Write every owner-confirmed order into Tally as a Sales Order, exactly
    like receipts: claim (each order is handed out once), post, check that
    Tally accepted it, report. Returns (posted, order_desk_enabled)."""
    base = config['backend_url'].rstrip('/')
    company = config['company_name']
    posted = 0
    async with httpx.AsyncClient(verify=_SSL, timeout=60.0, headers={"User-Agent": USER_AGENT}) as http:
        r = await http.post(f"{base}/tally/orders/claim", json={
            "business_id": config['business_id'], "agent_token": config['agent_token'],
            "can_bill": True})
        if r.status_code != 200:
            return 0, False                     # an older backend: Order Desk not there
        body = r.json()
        for od in body.get("orders", []):
            ok, voucher_id, err = False, None, None
            try:
                if od.get('kind') == 'invoice':
                    # A bill made on the phone: a Sales Invoice carrying exactly
                    # the bill the owner approved. Optional (kept out of the
                    # accounts until he makes it regular in Tally) unless the
                    # shop has turned that off.
                    xml = tally_xml.build_sales_invoice_import(
                        company, od['party_ledger'], od['date'], od['lines'], od.get('bill') or {},
                        sales_ledger=config.get('sales_ledger') or 'Sales',
                        godown=config.get('godown') or 'Main Location',
                        reference=od.get('order_no') or '',
                        voucher_type=config.get('sales_voucher_type') or 'Sales',
                        optional=bool(config.get('bills_as_optional', True)))
                else:
                    xml = tally_xml.build_sales_order_import(
                        company, od['party_ledger'], od['date'], od['lines'],
                        sales_ledger=config.get('sales_ledger') or 'Sales',
                        godown=config.get('godown') or 'Main Location',
                        order_no=od.get('order_no') or '')
                text = tally_xml.sanitize_xml(
                    await post_to_tally(config['tally_host'], config['tally_port'], xml))
                ok = tally_xml.import_succeeded(text)
                if ok:
                    voucher_id = tally_xml.parse_import_voucher_id(text)
                else:
                    err = ("Tally did not accept the " + ("bill" if od.get('kind') == 'invoice' else "order")
                           + ". Check the party, the item names and the sales ledger, then confirm it again.")
            except Exception as e:                              # noqa: BLE001
                err = str(e)[:300]
            try:
                await http.post(f"{base}/tally/orders/report", json={
                    "business_id": config['business_id'], "agent_token": config['agent_token'],
                    "id": od['id'], "ok": ok, "voucher_id": voucher_id, "error": err})
            except Exception as e:                              # noqa: BLE001
                log_and_print(f"Order report failed for {od.get('id')}: {e}", is_error=True)
            if ok:
                posted += 1
        return posted, bool(body.get("enabled"))


async def run_receipts_drain(config: dict, push_ledgers: bool = False) -> int:
    """Post every owner-confirmed receipt into Tally. Returns how many posted.
    Each failure is reported (not raised) so one bad receipt never blocks the
    rest, and the owner sees the exact reason in the app."""
    base = config['backend_url'].rstrip('/')
    company = config['company_name']
    if push_ledgers:
        await _push_deposit_ledgers(config)
    posted = 0
    async with httpx.AsyncClient(verify=_SSL, timeout=60.0, headers={"User-Agent": USER_AGENT}) as http:
        # CLAIM (not just read): each confirmed receipt flips to 'posting' and is
        # returned once, so a lost report can never make us post it to Tally twice.
        r = await http.post(f"{base}/tally/receipts/claim", json={
            "business_id": config['business_id'], "agent_token": config['agent_token']})
        if r.status_code != 200:
            return 0
        receipts = r.json().get("receipts", [])
        if not receipts:
            return 0
        # One Tally read of all outstanding bills, reused for every receipt.
        bills_xml = await fetch_and_parse(config, tally_xml.build_bills_query(company))
        for rc in receipts:
            ok, voucher_id, err, alloc_out = False, None, None, None
            try:
                open_bills = tally_xml.parse_party_open_bills(bills_xml, rc['party_ledger'])
                allocs, on_account = tally_xml.allocate_fifo(open_bills, rc['amount'])
                if not allocs and on_account <= 0:
                    err = "Nothing to record for this party."
                else:
                    date_str = (rc.get('receipt_date') or '').replace('-', '')
                    xml = tally_xml.build_receipt_import(
                        company, rc['party_ledger'], rc.get('deposit_ledger') or 'Cash',
                        date_str, [(ref, str(a)) for ref, a in allocs],
                        on_account=str(on_account) if on_account > 0 else 0)
                    resp = await post_to_tally(config['tally_host'], config['tally_port'], xml)
                    text = tally_xml.sanitize_xml(resp)
                    ok = tally_xml.import_succeeded(text)
                    if ok:
                        voucher_id = tally_xml.parse_import_voucher_id(text)
                        alloc_out = [{"ref": ref, "amount": float(a)} for ref, a in allocs]
                        if on_account > 0:
                            alloc_out.append({"ref": "On Account", "amount": float(on_account)})
                    else:
                        err = ("Tally did not accept the receipt. Check the party and "
                               "deposit account names, then try again.")
            except Exception as e:                              # noqa: BLE001
                err = str(e)[:300]
            try:
                await http.post(f"{base}/tally/receipts/report", json={
                    "business_id": config['business_id'], "agent_token": config['agent_token'],
                    "id": rc['id'], "ok": ok, "voucher_id": voucher_id,
                    "error": err, "allocation": alloc_out})
            except Exception as e:
                log_and_print(f"Receipt report failed for {rc.get('id')}: {e}", is_error=True)
            if ok:
                posted += 1
                log_and_print(f"Receipt posted to Tally: {rc.get('party_display') or rc.get('party_ledger')} "
                              f"Rs {rc.get('amount')}")
            elif err:
                log_and_print(f"Receipt NOT posted ({rc.get('party_display') or rc.get('party_ledger')}): {err}",
                              is_error=True)
    return posted


async def check_company(config: dict):
    """Warn early if the configured company is not loaded in Tally."""
    try:
        xml = await fetch_and_parse(config, tally_xml.build_company_list_query())
        companies = tally_xml.parse_companies(xml)
        if companies and config['company_name'] not in companies:
            log_and_print(
                f"WARNING: '{config['company_name']}' not in Tally's open companies: {companies}. "
                f"Open it in Tally or fix 'company_name' in config.json.", is_error=True)
        elif companies:
            log_and_print(f"Company OK: {config['company_name']} (of {len(companies)} open)")
    except Exception as e:
        log_and_print(f"Could not verify company list (continuing): {e}", is_error=True)

async def fetch_debtor_groups(config: dict, company: str):
    """(debtor_groups, group_parent) for THIS company, rename-proof.

    Tally lets a shop RENAME a reserved primary group, so matching the literal
    string "Sundry Debtors" silently returned ZERO customers for such a company
    while every sync still reported success. We now resolve the root by its
    RESERVEDNAME (which keeps the original English label after a rename) and
    only then fall back to the display name."""
    groups_xml = await fetch_and_parse(config, tally_xml.build_groups_query(company))
    group_parent = tally_xml.parse_groups(groups_xml)
    reserved = tally_xml.parse_group_reserved(groups_xml)
    return tally_xml.debtor_group_names(group_parent, reserved), group_parent


async def run_import(config: dict):
    log_and_print("Starting Initial Outstanding Import (no TDL needed)...")
    company = config['company_name']

    # 1. Group tree -> which groups hold customers (street/route subgroups)
    debtor_groups, group_parent = await fetch_debtor_groups(config, company)
    log_and_print(f"Found {len(debtor_groups)} customer groups under Sundry Debtors.")

    # 2. All ledgers -> debtors with balances + phone numbers
    masters_xml = await fetch_masters(config, company, debtor_groups)
    debtors = tally_xml.parse_masters(masters_xml, debtor_groups)

    # Credit terms: Tally's per-ledger BillCreditPeriod wins; else the
    # shop-wide default from config.json (e.g. a 45-days trade), else the
    # backend default (30).
    shop_default = config.get('default_credit_days')
    if shop_default:
        for d in debtors:
            if d.get('credit_days') is None:
                d['credit_days'] = int(shop_default)

    with_phone = sum(1 for d in debtors if d['whatsapp_number'])
    with_terms = sum(1 for d in debtors if d.get('credit_days'))
    owing_now = sum(1 for d in debtors if d.get('current_outstanding', 0) > 0)
    ob = sum(1 for d in debtors if d['opening_balance'] > 0)
    log_and_print(
        f"Extracted {len(debtors)} customers ({ob} with FY-opening balance, "
        f"{owing_now} owing today, {with_phone} with WhatsApp numbers, {with_terms} with credit terms).")
    log_and_print("Note: run --sync after import to bring in this FY's bills and payments.")

    if not debtors:
        log_and_print("No debtors found - is the right company open in Tally?", is_error=True)
        return

    payload = {
        "business_id": config['business_id'],
        "agent_token": config['agent_token'],
        "company_name": company,
        "debtors": debtors,
    }

    try:
        result = await send_to_backend(config['backend_url'], '/tally/import', config['agent_token'], payload)
        log_and_print(f"Backend result: {result}")
    except Exception as e:
        log_and_print(f"Failed to push to backend: {e}", is_error=True)

def _fy_start(today: date) -> date:
    """April 1 of the current Indian financial year."""
    year = today.year if today.month >= 4 else today.year - 1
    return date(year, 4, 1)


async def run_sync(config: dict):
    company = config['company_name']
    today = date.today()

    # Sync window: FY start .. today by default. 'sync_from_date'
    # (YYYY-MM-DD) in config.json overrides - needed for companies whose
    # books belong to an earlier financial year.
    from_cfg = str(config.get('sync_from_date', '') or '').replace('-', '')
    from_str = from_cfg if len(from_cfg) == 8 else _fy_start(today).strftime('%Y%m%d')
    start = datetime.strptime(from_str, '%Y%m%d').date()
    log_and_print(f"Starting sync via Voucher Register ({from_str}..{today:%Y%m%d}, idempotent)...")

    # Fetch month-by-month: big wholesalers book thousands of vouchers a
    # month and a full-FY export times Tally out.
    sales, receipts = [], []
    chunk_start = start
    while chunk_start <= today:
        last_day = calendar.monthrange(chunk_start.year, chunk_start.month)[1]
        chunk_end = min(date(chunk_start.year, chunk_start.month, last_day), today)
        try:
            xml = await fetch_and_parse(
                config,
                tally_xml.build_voucher_register_query(
                    company, chunk_start.strftime('%Y%m%d'), chunk_end.strftime('%Y%m%d')))
            r = tally_xml.parse_vouchers(xml)
            sales.extend(r['sales'])
            receipts.extend(r['receipts'])
            log_and_print(f"  {chunk_start:%b %Y}: {len(r['sales'])} sales, {len(r['receipts'])} receipts")
        except Exception as e:
            log_and_print(f"  {chunk_start:%b %Y}: fetch failed ({e}) - continuing", is_error=True)
        chunk_start = chunk_end + timedelta(days=1)

    log_and_print(f"Extracted {len(sales)} Sales and {len(receipts)} Receipts total.")

    if not sales and not receipts:
        log_and_print(
            "0 vouchers in this window. If this company's books are from an "
            "earlier FY, set \"sync_from_date\": \"YYYY-MM-DD\" in config.json.",
            is_error=True)
        return

    vouchers = _vouchers_payload(sales, receipts)

    payload = {
        "business_id": config['business_id'],
        "agent_token": config['agent_token'],
        "company_name": company,
        "sync_date": today.isoformat(),
        "vouchers": vouchers,
    }

    try:
        result = await send_to_backend(config['backend_url'], '/tally/sync', config['agent_token'], payload)
        log_and_print(f"Backend result: {result}")
    except Exception as e:
        log_and_print(f"Failed to push daily sync to backend: {e}", is_error=True)

    # Authoritative accuracy pass: overwrite outstanding with Tally's bill-wise
    # net figures + real dates (must run AFTER the voucher replay above).
    await run_apply_outstanding(config)


def _vouchers_payload(sales: list, receipts: list) -> list:
    """Map parsed vouchers to the backend's TallySyncPayload shape."""
    vouchers = []
    for vtype, records in (("Sales", sales), ("Receipt", receipts)):
        for r in records:
            number = r.get('number') or ''
            if vtype == "Sales" and not number:
                # Sales dedup keys on voucher number - skip unnumbered ones
                log_and_print(f"Skipping unnumbered Sales voucher for {r.get('party')}", is_error=True)
                continue
            if vtype == "Receipt" and not number:
                number = f"RCPT-{r.get('party', '')[:20]}-{r.get('date', '')}"
            voucher = {
                "voucher_number": number,
                "voucher_type": vtype,
                "party_name": r['party'],
                "amount": r['amount'],
                "date": r['date'],
            }
            # Sales item lines (Rate Book). Omitted entirely when Tally gave
            # none, so an older backend that does not know the field is unaffected.
            if vtype == "Sales" and r.get('lines'):
                voucher["lines"] = r['lines']
            if vtype == "Sales" and r.get('charges'):
                voucher["charges"] = r['charges']     # taxes, coolie, rounding
            vouchers.append(voucher)
    return vouchers


async def run_watch(config: dict):
    """Live LOCAL mode, TALLY-FRIENDLY.

    Tally's HTTP server is single-threaded and wedges if polled too often, so we
    do NOT poll it on a fast timer. Instead we WATCH the PDF pickup folder (a
    cheap directory listing, zero Tally load) every few seconds. The moment a new
    bill PDF appears - i.e. the moment 'Send to ASVA' is pressed in Tally - we do
    ONE Tally read for that bill and send it to the party. So Tally is touched
    only (a) when a bill is actually sent to ASVA, and (b) on a slow background
    beat that keeps payments + the 'connected' status fresh.
    """
    # Cheap folder check (seconds) - this NEVER touches Tally, so it can be fast.
    folder_poll = max(3, int(config.get('folder_poll_seconds', 8) or 8))
    # Slow background Tally read (payments + heartbeat). Kept LONG on purpose so
    # Tally is never hammered; the folder watch above gives instant bill sending.
    sync_every = max(60, int(config.get('watch_interval_seconds', 300) or 300))
    outstanding_every = int(config.get('outstanding_every_seconds', 300) or 300)
    company = config['company_name']
    # Make sure the Tally PDF pickup folder exists (Tally exports/prints bills here).
    pdf_dir = config.get('bill_pdf_dir') or DEFAULT_BILL_PDF_DIR
    if pdf_dir:
        try:
            os.makedirs(pdf_dir, exist_ok=True)
        except Exception as e:
            log_and_print(f"Could not create bill_pdf_dir {pdf_dir}: {e}", is_error=True)

    def _pending_pdfs() -> set:
        """PDFs waiting in the pickup folder (the /sent subfolder is a directory,
        so it is skipped). Pure filesystem - no Tally involved."""
        if not pdf_dir or not os.path.isdir(pdf_dir):
            return set()
        try:
            return {f for f in os.listdir(pdf_dir) if f.lower().endswith('.pdf')}
        except Exception:
            return set()

    log_and_print(f"WATCH MODE (local, Tally-friendly): folder checked every {folder_poll}s "
                  f"-> send the instant a bill PDF appears; background Tally read every "
                  f"{sync_every}s. Ctrl+C to stop.")

    seen = _pending_pdfs()
    last_sync = 0.0          # monotonic time of the last Tally read (0 = never)
    last_outstanding = 0.0
    last_receipts = 0.0      # confirmed-receipt drain (cheap; hits Tally only if any)
    last_ledgers = 0.0       # deposit-ledger cache push (heavy read; slow cadence)
    receipts_every = max(15, int(config.get('receipts_every_seconds', 25) or 25))
    ledgers_every = max(1800, int(config.get('deposit_ledgers_every_seconds', 21600) or 21600))
    order_desk_on = False    # learned from the backend; reads stock items only when on
    failures = 0

    # ── Tally readiness gate (three stages + cooldown) ───────────────────────
    # Why three stages: Tally answers the tiny COMPANY-LIST report while its
    # company data is still loading into memory. Trusting that alone (and a short
    # 20s warm-up) is what still let a big export hit a half-loaded Tally and
    # close it with a Memory Access Violation. So a heavy read now needs:
    #   1. Tally answering at all,
    #   2. OUR company in its open list, and a longer warm-up to settle,
    #   3. a SMALL REAL-DATA read (the group tree) that returns promptly - the
    #      thing the company-list report cannot prove.
    # Any heavy failure = assume we just killed Tally: back off completely for a
    # cooldown, then restart the whole warm-up from scratch.
    warmup_s = max(0, int(config.get('tally_warmup_seconds', 90) or 90))
    cooldown_s = max(0, int(config.get('tally_cooldown_seconds', 180) or 180))
    _ready_since = None      # monotonic time Tally+company first looked ready
    _wait_noted = False      # so "waiting for Tally" is logged once, not every tick
    _canary_ok = False       # stage 3 passed; re-proved after every dropout
    _last_fail = None        # monotonic time a heavy read failed (Tally may be dead)
    _rollover_hint = None    # an open company that looks like our FY rollover

    def _note_tally_failure() -> None:
        """A heavy read blew up - treat Tally as dead/restarting and stand down."""
        nonlocal _last_fail, _ready_since, _canary_ok
        _last_fail = asyncio.get_event_loop().time()
        _ready_since = None
        _canary_ok = False

    async def _tally_ready() -> bool:
        """Company-list probe + warm-up + a small real-data canary. NEVER runs a
        heavy export, so it cannot itself crash a loading Tally; it only decides
        when the big reads are safe."""
        nonlocal _ready_since, _canary_ok
        now = asyncio.get_event_loop().time()
        if cooldown_active(_last_fail, now, cooldown_s):
            return False                          # standing down after a crash
        try:
            xml = await fetch_and_parse(config, tally_xml.build_company_list_query(), timeout=6.0)
            open_co = tally_xml.parse_companies(xml)
        except Exception:
            open_co = None                       # Tally not answering yet
            _canary_ok = False
        # FY rollover: Tally is up but OUR company is gone, and exactly one open
        # company shares its base name. Never stall silently on that - it is the
        # predictable April outage.
        _rollover_hint = fy_rollover_candidate(company, open_co) if open_co else None
        ok, _ready_since = readiness_decision(open_co, company, _ready_since, now, warmup_s)
        if not ok:
            _canary_ok = False
            return False
        if _canary_ok:
            return True                           # already proved this streak
        # Stage 3: the canary. A small, real read of the company's master data.
        # If Tally is still loading this is slow or empty - so we keep waiting
        # instead of firing a multi-MB export at it.
        try:
            gx = await fetch_and_parse(config, tally_xml.build_groups_query(company), timeout=12.0)
            _canary_ok = bool(tally_xml.parse_groups(gx))
        except Exception:
            _canary_ok = False
        if not _canary_ok:
            log_and_print("Tally is up but still loading its data - holding off the big read.")
        return _canary_ok

    while True:
        emit_alive()
        stamp = datetime.now().strftime('%H:%M:%S')
        now_mono = asyncio.get_event_loop().time()

        current = _pending_pdfs()
        new_pdf = bool(current - seen)   # a bill was just sent to ASVA
        due_sync = (last_sync == 0.0) or (now_mono - last_sync >= sync_every)
        due_out0 = (last_outstanding == 0.0) or (now_mono - last_outstanding >= outstanding_every)
        due_ledg0 = (last_ledgers == 0.0) or (now_mono - last_ledgers >= ledgers_every)

        # ONE tiny readiness probe per tick, only when a heavy Tally read is due.
        # Every heavy block below is gated on tally_ok, so a still-loading Tally
        # (opened after ASVA) is never hit with a big export = no memory crash.
        due_rcpt0 = (now_mono - last_receipts >= receipts_every)
        heavy_due = new_pdf or due_sync or due_out0 or due_ledg0 or due_rcpt0
        tally_ok = (await _tally_ready()) if heavy_due else False
        if heavy_due and not tally_ok:
            if not _wait_noted:
                if _rollover_hint:
                    log_and_print(
                        f"[{stamp}] Tally is open but '{company}' is not - it looks like your "
                        f"books rolled over to '{_rollover_hint}'. ASVA is NOT syncing until "
                        f"this is confirmed. Switch ASVA to it in the app, or run: "
                        f'agent --set-company "{_rollover_hint}"', is_error=True)
                else:
                    log_and_print(f"[{stamp}] Waiting for Tally to open and finish loading before reading...")
                _wait_noted = True
        elif tally_ok:
            _wait_noted = False

        # Read Tally + deliver ONLY on a new PDF (button press) or the slow beat.
        # Never on the fast folder tick, so Tally is never hammered.
        if (new_pdf or due_sync) and tally_ok:
            try:
                if new_pdf:
                    log_and_print(f"[{stamp}] New bill PDF detected - sending to the party now.")
                # A freshly-exported PDF may be for a bill dated a few weeks back
                # (owner exporting an older invoice), so widen the voucher lookup
                # to 30 days on a button press; the routine beat stays light.
                d, t = (30, 90.0) if new_pdf else (10, 45.0)
                new_bills, payments = await _deliver_new_bills(config, company, pdf_dir, stamp,
                                                               days=d, timeout=t)
                if due_sync and not new_pdf:
                    log_and_print(f"[{stamp}] Tally checked - {new_bills} new bill(s) sent, {payments} payment(s).")
                last_sync = asyncio.get_event_loop().time()
                failures = 0
            except KeyboardInterrupt:
                raise
            except Exception as e:
                failures += 1
                _note_tally_failure()
                log_and_print(f"[{stamp}] Send/sync failed ({e}).", is_error=True)
                if failures in (5, 50):
                    log_and_print("Tally or backend unreachable for a while - check they are running.", is_error=True)
            seen = _pending_pdfs()   # delivered PDFs have moved to /sent

        # Heavy bill-wise outstanding refresh on its own slow cadence or on Reload.
        # Only touch Tally (including the Reload-flag check, which consumes it) when
        # Tally is confirmed ready, so a Reload press is not lost while Tally loads.
        try:
            forced = False
            reconcile = False
            if tally_ok and not due_out0:
                pr = await check_pending_refresh(config)
                forced = pr["requested"]
                reconcile = pr["reconcile"]
            if tally_ok and (due_out0 or forced):
                if reconcile:
                    log_and_print(f"[{stamp}] Clean-up pressed - refreshing and archiving parties removed from Tally.")
                elif forced:
                    log_and_print(f"[{stamp}] Reload pressed - refreshing outstanding now.")
                await run_apply_outstanding(config, reconcile=reconcile)
                now2 = asyncio.get_event_loop().time()
                last_outstanding = now2
                if forced:
                    # A manual Reload just read Tally. Push the automatic beats out a
                    # full interval so the 5-minute sync and the Reload never hit
                    # Tally back-to-back (frequent reads are what crash it). The next
                    # auto-sync happens ~sync_every AFTER the Reload's data landed.
                    last_sync = now2
                    last_receipts = now2
        except KeyboardInterrupt:
            raise
        except Exception as e:
            _note_tally_failure()
            log_and_print(f"[{stamp}] Outstanding refresh failed ({e}) - bills/heartbeat unaffected.", is_error=True)

        # Deposit-ledger cache (Cash/bank names for the confirm popup): heavy read,
        # so once at start and then on a long beat. Gated on Tally readiness.
        try:
            if due_ledg0 and tally_ok:
                n = await _push_deposit_ledgers(config)
                if n:
                    log_and_print(f"[{stamp}] Deposit accounts synced ({n}).")
                last_ledgers = asyncio.get_event_loop().time()
        except Exception as e:
            _note_tally_failure()
            log_and_print(f"[{stamp}] Deposit-ledger sync failed ({e}) - non-fatal.", is_error=True)

        # Confirmed-receipt drain: cheap backend check every ~25s; touches Tally
        # only when the owner has confirmed a payment to post.
        try:
            if due_rcpt0 and tally_ok:
                n = await run_receipts_drain(config)
                if n:
                    log_and_print(f"[{stamp}] Posted {n} confirmed receipt(s) to Tally.")
                last_receipts = asyncio.get_event_loop().time()
        except KeyboardInterrupt:
            raise
        except Exception as e:
            _note_tally_failure()
            log_and_print(f"[{stamp}] Receipt drain failed ({e}) - will retry.", is_error=True)

        # Order Desk: confirmed orders into Tally as Sales Orders, on the receipt
        # beat; and the stock-item list, when Order Desk is first switched on and
        # then on the slow ledger beat. Shops without Order Desk read nothing extra.
        try:
            if due_rcpt0 and tally_ok:
                n, now_on = await run_orders_drain(config)
                if n:
                    log_and_print(f"[{stamp}] Wrote {n} confirmed order(s) into Tally.")
                if now_on and (not order_desk_on or due_ledg0):
                    k = await _push_stock_items(config)
                    if k:
                        log_and_print(f"[{stamp}] Items synced for orders ({k}).")
                order_desk_on = now_on
        except KeyboardInterrupt:
            raise
        except Exception as e:
            _note_tally_failure()
            log_and_print(f"[{stamp}] Order drain failed ({e}) - will retry.", is_error=True)

        await asyncio.sleep(folder_poll)


async def _deliver_new_bills(config: dict, company: str, pdf_dir: str, stamp: str,
                             days: int = 10, timeout: float = 45.0) -> tuple[int, int]:
    """One light watch tick: read the last `days` days of vouchers from Tally,
    attach any exported PDFs, and POST to /tally/sync. Posts on EVERY tick even
    with zero vouchers, because the backend stamps the 'Tally connected'
    heartbeat on every /sync call - so the dashboard status reflects reality as
    long as this loop is alive. Returns (new_bills, payments).

    `days` defaults to 10 (up from 3) so a bill exported while the watcher was
    briefly off, or one dated a few days back, is still picked up on the routine
    beat. The new-PDF path widens it further (see run_watch). A short timeout
    keeps the light check from ever hanging the tick; the heavy refresh keeps the
    full 180s."""
    today = date.today()
    frm = (today - timedelta(days=max(1, days))).strftime('%Y%m%d')
    xml = await fetch_and_parse(
        config, tally_xml.build_voucher_register_query(company, frm, today.strftime('%Y%m%d')),
        timeout=timeout)
    r = tally_xml.parse_vouchers(xml)
    vouchers = _vouchers_payload(r['sales'], r['receipts'])
    _attach_tally_pdfs(vouchers, pdf_dir)
    pdf_srcs = {}
    for v in vouchers:
        src = v.pop('_pdf_src', None)   # keep it OUT of the wire payload
        if src:
            pdf_srcs[v.get('voucher_number')] = src

    # ALWAYS post (even 0 vouchers) so the heartbeat stays fresh every tick.
    payload = {
        "business_id": config['business_id'],
        "agent_token": config['agent_token'],
        "company_name": company,
        "sync_date": today.isoformat(),
        "vouchers": vouchers,
    }
    result = await send_to_backend(config['backend_url'], '/tally/sync', config['agent_token'], payload)
    new_bills = result.get('new_bills', 0)
    payments = result.get('receipts_processed', 0)

    # Tell the owner exactly what happened to each exported bill, and never let a
    # PDF sit in the folder silently: delivered PDFs move to /sent, and PDFs we
    # could NOT send (no number, party not in ASVA, too old) move to /skipped WITH
    # the reason logged - so 'I exported it but nothing sent' is always explained.
    delivered = set(result.get('delivered') or [])
    skipped = {s.get('voucher'): s.get('reason') for s in (result.get('pdf_skipped') or [])}

    def _move(vnum: str, subdir: str) -> None:
        src = pdf_srcs.get(vnum)
        if not (src and pdf_dir and os.path.exists(src)):
            return
        dest_dir = os.path.join(pdf_dir, subdir)
        try:
            os.makedirs(dest_dir, exist_ok=True)
            shutil.move(src, os.path.join(dest_dir, os.path.basename(src)))
        except Exception as e:
            log_and_print(f"Could not move PDF for {vnum}: {e}", is_error=True)

    for vnum in delivered:
        log_and_print(f"Bill {vnum} sent on WhatsApp.")
        _move(vnum, 'sent')
    for vnum, reason in skipped.items():
        log_and_print(f"Bill {vnum} was NOT sent: {reason}", is_error=True)
        _move(vnum, 'skipped')
    # Anything still in the folder did not match a voucher in this batch (an
    # older bill, or one exported after its sync). The owner exported it on
    # purpose, so send it rather than leave it sitting there.
    try:
        await deliver_leftover_pdfs(config, pdf_dir)
    except Exception as e:
        log_and_print(f"Leftover bill PDFs could not be checked: {e}", is_error=True)
    return new_bills, payments


async def run_check_outstanding(config: dict):
    """PREVIEW: pull Tally's bill-by-bill OUTSTANDING and print per-party
    totals, so we can confirm the amounts match Tally before wiring this
    authoritative source into the dashboard. Changes nothing."""
    company = config['company_name']
    today = date.today()
    log_and_print("Fetching bill-by-bill outstanding from Tally (PREVIEW - nothing will change)...")

    debtor_groups, group_parent = await fetch_debtor_groups(config, company)
    masters_xml = await fetch_masters(config, company, debtor_groups)
    debtors = tally_xml.parse_masters(masters_xml, debtor_groups)
    debtor_names = {d['name'] for d in debtors}
    ledger_close = {d['name']: d.get('current_outstanding', 0) for d in debtors}

    bills_xml = await fetch_and_parse(config, tally_xml.build_bills_query(company))
    bills = tally_xml.parse_bills(bills_xml, debtor_names)

    if not bills:
        log_and_print(
            "No bill-by-bill data came back. The ledgers may not 'maintain balances "
            "bill-by-bill'. Tell me - we can fall back to each ledger's ClosingBalance "
            "(accurate total, but no per-bill dates).", is_error=True)
        return

    from collections import defaultdict
    by_party: dict = defaultdict(list)
    for b in bills:
        by_party[b['party']].append(b)

    total = sum(b['amount'] for b in bills)
    ledger_total = sum(v for v in ledger_close.values() if v and v > 0)
    log_and_print(f"Got {len(bills)} open bills across {len(by_party)} parties.")
    log_and_print(f"TOTAL outstanding (bill-wise) = {total:,.0f}   |   ledger ClosingBalance total = {ledger_total:,.0f}")
    log_and_print("Top 15 parties (bill-wise total; flag if it disagrees with ledger closing):")
    ranked = sorted(by_party.items(), key=lambda kv: sum(x['amount'] for x in kv[1]), reverse=True)
    for party, bl in ranked[:15]:
        s = sum(x['amount'] for x in bl)
        close = ledger_close.get(party, 0)
        flag = "" if abs(s - close) < 1 else f"   << ledger says {close:,.0f}"
        log_and_print(f"  {party[:36]:36} {s:>12,.0f}  ({len(bl)} bills){flag}")
    p, bl = ranked[0]
    log_and_print(f"Sample bills for '{p}':")
    for x in sorted(bl, key=lambda z: z['bill_date'] or '')[:8]:
        try:
            od = (today - datetime.strptime(x['due_date'], '%Y-%m-%d').date()).days if x['due_date'] else '?'
        except ValueError:
            od = '?'
        log_and_print(f"    ref={str(x['bill_ref'])[:16]:16} date={x['bill_date']} "
                      f"amt={x['amount']:>10,.0f} credit={x['credit_days']} overdue={od}d")
    log_and_print("PREVIEW done - nothing changed. Verify PINEMA/MAHALAKSHMI totals match Tally, then we wire it in.")


async def run_apply_outstanding(config: dict, reconcile: bool = False):
    """Push Tally's bill-by-bill outstanding to the backend as the source of
    truth for amounts + dates (fixes receipt-capture drift). Runs at the end
    of --sync and via --refresh-outstanding. reconcile=True also asks the backend
    to archive parties no longer in Tally (owner pressed 'Clean up')."""
    company = config['company_name']
    emit_progress(1, 4, "Reading customer list from Tally")
    debtor_groups, group_parent = await fetch_debtor_groups(config, company)
    emit_progress(2, 4, "Reading customers from Tally")
    masters_xml = await fetch_masters(config, company, debtor_groups)
    debtors = tally_xml.parse_masters(masters_xml, debtor_groups)
    debtor_names = sorted({d['name'] for d in debtors})

    # ── Tally answered, but it holds no customers we can see ──────────────
    # Almost always the customer group is named something other than Sundry
    # Debtors. Returning quietly here is what let a shop sit at "0 parties /
    # All clear" for days, so tell the backend explicitly: it flags the
    # business and the owner's dashboard stops claiming everything is fine.
    if not debtors:
        tops = ", ".join(tally_xml.top_level_groups(group_parent)[:12]) or "none"
        log_and_print(
            "Tally answered but ASVA found NO customers. The customer group is "
            f"probably not called 'Sundry Debtors'. Top-level groups here: {tops}",
            is_error=True)
        try:
            await send_to_backend(
                config['backend_url'], '/tally/outstandings', config['agent_token'],
                {"business_id": config['business_id'],
                 "agent_token": config['agent_token'],
                 "company_name": company,
                 "bills": [], "all_parties": [], "parties": [],
                 "ledger_balances": {}, "contacts": [], "reconcile": False})
        except Exception as e:
            log_and_print(f"Could not report the empty customer list: {e}", is_error=True)
        emit_progress(4, 4, "Done")
        return

    # Ledger ClosingBalance per party = Tally's authoritative "owes today" total.
    # The backend uses this as the source of truth for the amount and only keeps
    # the bill-wise breakdown when it reconciles. Parties whose ledgers don't
    # 'maintain balances bill-by-bill' (zero bills) are still correct via this.
    ledger_balances = {
        d['name']: round(float(d.get('current_outstanding') or 0), 2)
        for d in debtors if (d.get('current_outstanding') or 0) > 0
    }

    emit_progress(3, 4, "Reading outstanding bills from Tally")
    bills_xml = await fetch_and_parse(config, tally_xml.build_bills_query(company))
    bills = tally_xml.parse_bills(bills_xml, set(debtor_names))
    if not bills and not ledger_balances:
        emit_progress(4, 4, "Done")
        log_and_print("No outstanding data from Tally - nothing refreshed.", is_error=True)
        return

    payload = {
        "business_id": config['business_id'],
        "agent_token": config['agent_token'],
        "company_name": company,
        "bills": [{
            "party_name": b['party'], "bill_ref": b['bill_ref'],
            "bill_date": b['bill_date'], "due_date": b['due_date'], "amount": b['amount'],
        } for b in bills],
        "all_parties": debtor_names,
        "reconcile": bool(reconcile),
        "ledger_balances": ledger_balances,
        # Keep customer numbers current in the backend (source of truth = Tally).
        # Reuses the masters we already fetched above - no extra Tally read.
        "contacts": [
            {"name": d["name"], "whatsapp_number": d.get("whatsapp_number"),
             "tally_guid": d.get("tally_guid")}
            for d in debtors if d.get("whatsapp_number")
        ],
        # Full debtor list so the backend can AUTO-CREATE parties added in Tally
        # after the one-time import (name, number, credit terms, group), and match
        # by tally_guid so a renamed/edited party updates the SAME customer instead
        # of forking into a duplicate. Without this, a new customer + their bill
        # never appear in ASVA.
        "parties": [
            {"name": d["name"], "whatsapp_number": d.get("whatsapp_number"),
             "credit_days": d.get("credit_days"), "tally_group": d.get("tally_group"),
             "tally_guid": d.get("tally_guid")}
            for d in debtors
        ],
    }
    emit_progress(4, 4, "Saving to ASVA")
    log_and_print(f"Refreshing outstanding from Tally: {len(bills)} bills, "
                  f"{len(ledger_balances)} parties owing (ledger totals authoritative)...")
    try:
        result = await send_to_backend(config['backend_url'], '/tally/outstandings', config['agent_token'], payload)
        log_and_print(f"Outstanding refreshed: {result}")
    except Exception as e:
        log_and_print(f"Failed to refresh outstanding: {e}", is_error=True)


async def auto_discover_tally(config: dict) -> tuple[str, int]:
    """Attempts to auto-detect a running Tally instance.
    Falls back to config if none found.
    """
    log_and_print("Attempting to auto-discover Tally...")

    endpoints_to_try = [
        (config.get('tally_host', '127.0.0.1'), config.get('tally_port', 9000)),
        ('127.0.0.1', 9000),
        ('localhost', 9000),
        ('127.0.0.1', 9001),
        ('127.0.0.1', 9009)
    ]

    ping_payload = tally_xml.build_company_list_query()

    async with httpx.AsyncClient(verify=_SSL, timeout=3.0) as client:
        for host, port in endpoints_to_try:
            url = f"http://{host}:{port}"
            try:
                resp = await client.post(url, data=ping_payload, headers={"Content-Type": "text/xml"})
                if resp.status_code == 200 and b"ENVELOPE" in resp.content:
                    log_and_print(f"SUCCESS: Tally found at {host}:{port}")
                    return host, port
            except (httpx.ConnectError, httpx.TimeoutException):
                continue

    log_and_print("WARNING: Could not auto-discover Tally. Falling back to config.json.", is_error=True)
    return config['tally_host'], config['tally_port']

async def run_watch_all(companies: list):
    """Watch every connected company. One company = the original run_watch
    (zero behaviour change). Several = one shared cycle that checks each
    company IN TURN - Tally's single-threaded HTTP server must never see
    parallel requests."""
    if len(companies) == 1:
        await run_watch(companies[0])
        return

    interval = int(companies[0].get('watch_interval_seconds', 60) or 60)
    outstanding_every = int(companies[0].get('outstanding_every_seconds', 300) or 300)
    last_out = {c['company_name']: 0.0 for c in companies}
    pdf_dir = companies[0].get('bill_pdf_dir') or DEFAULT_BILL_PDF_DIR
    if pdf_dir:
        try:
            os.makedirs(pdf_dir, exist_ok=True)
        except Exception as e:
            log_and_print(f"Could not create bill_pdf_dir {pdf_dir}: {e}", is_error=True)
    names = ", ".join(c['company_name'] for c in companies)
    log_and_print(f"WATCH MODE ({len(companies)} companies: {names}) - tick every {interval}s.")

    while True:
        for cfg in companies:
            emit_alive()
            company = cfg['company_name']
            stamp = datetime.now().strftime('%H:%M:%S')
            # STEP 1 (fast): deliver new bills + heartbeat, isolated per company.
            try:
                nb, pm = await _deliver_new_bills(cfg, company, pdf_dir, stamp)
                log_and_print(f"[{stamp}] {company}: checked - {nb} new bill(s), {pm} payment(s).")
            except KeyboardInterrupt:
                raise
            except Exception as e:
                log_and_print(f"[{stamp}] {company}: bill check failed ({e}) - next company.",
                              is_error=True)
            # STEP 2 (on cadence, isolated): heavy outstanding refresh.
            try:
                now_mono = asyncio.get_event_loop().time()
                due = (last_out[company] == 0.0
                       or now_mono - last_out[company] >= outstanding_every)
                forced = False
                reconcile = False
                if not due:
                    pr = await check_pending_refresh(cfg)
                    forced = pr["requested"]
                    reconcile = pr["reconcile"]
                if due or forced:
                    if reconcile:
                        log_and_print(f"[{stamp}] {company}: Clean-up pressed - refreshing and archiving removed parties.")
                    elif forced:
                        log_and_print(f"[{stamp}] {company}: Reload pressed - refreshing now.")
                    await run_apply_outstanding(cfg, reconcile=reconcile)
                    last_out[company] = asyncio.get_event_loop().time()
            except KeyboardInterrupt:
                raise
            except Exception as e:
                log_and_print(f"[{stamp}] {company}: outstanding refresh failed ({e}).",
                              is_error=True)
        await asyncio.sleep(interval)


async def run_list_companies(config: dict):
    """Print the companies currently OPEN in Tally, marking the ones this
    agent already serves. This is what the owner uses to decide what to add."""
    xml = await fetch_and_parse(config, tally_xml.build_company_list_query())
    open_companies = tally_xml.parse_companies(xml)
    served = {c['company_name'] for c in company_entries(config)}
    if not open_companies:
        log_and_print("No companies reported by Tally - is Tally open?", is_error=True)
        return
    log_and_print(f"Companies open in Tally ({len(open_companies)}):")
    for name in open_companies:
        mark = " [connected to ASVA]" if name in served else ""
        log_and_print(f"  - {name}{mark}")
    log_and_print('Add one with:  agent --add-company "EXACT NAME"')


async def run_add_company(config: dict, name: str):
    """Register another Tally company under this customer's account: the
    backend creates its own isolated business (own data, own token), and the
    credentials are saved into config.json. Idempotent."""
    name = (name or "").strip()
    if not name:
        log_and_print("Company name required: --add-company \"EXACT NAME\"", is_error=True)
        return
    served = {c['company_name'] for c in company_entries(config)}
    if name in served:
        log_and_print(f"'{name}' is already connected to ASVA.")
        return
    # Verify against Tally's open companies (typo protection = data accuracy).
    try:
        xml = await fetch_and_parse(config, tally_xml.build_company_list_query())
        open_companies = tally_xml.parse_companies(xml)
        if open_companies and name not in open_companies:
            log_and_print(f"'{name}' is not open in Tally. Open companies: {open_companies}", is_error=True)
            log_and_print("Open it in Tally (or fix the spelling) and try again.", is_error=True)
            return
    except Exception as e:
        log_and_print(f"Could not verify against Tally ({e}) - continuing.", is_error=True)

    base = config['backend_url'].rstrip('/')
    async with httpx.AsyncClient(verify=_SSL, timeout=60.0, headers={"User-Agent": USER_AGENT}) as client:
        resp = await client.post(f"{base}/tally/companies/register", json={
            "account_token": config['agent_token'],
            "company_name": name,
        })
        resp.raise_for_status()
        data = resp.json()

    raw = load_config()
    raw.setdefault('companies', [])
    raw['companies'].append({
        "company_name": data['company_name'],
        "business_id": data['business_id'],
        "agent_token": data['agent_token'],
    })
    save_config(raw)
    log_and_print(f"Connected '{name}' to ASVA (its own separate data). Saved to config.json.")
    log_and_print("Now run:  agent --import-masters   (one-time, brings its debtors in)")


# ── Setup-wizard commands ────────────────────────────────────────────────
# Each prints exactly one JSON line on stdout and exits, so the desktop wizard
# can drive setup without reimplementing Tally's XML quirks in JavaScript.

def _emit(obj: dict, failed: bool = False) -> None:
    import json as _json
    print(_json.dumps(obj))
    if failed:
        sys.exit(1)


def _cli_pair(code: str, backend: str | None) -> None:
    """Redeem a one-time setup code and write config.json."""
    from pair import DEFAULT_BACKEND, PairError, pair_and_write
    try:
        cfg = pair_and_write(code, backend_url=backend or DEFAULT_BACKEND)
    except PairError as e:
        return _emit({"ok": False, "error": str(e)}, failed=True)
    _emit({"ok": True, "business_id": cfg["business_id"],
           "business_name": cfg.get("business_name", ""),
           "company_name": cfg.get("company_name", "")})


def _cli_list_companies(host, port) -> None:
    """Companies open in Tally, so the owner taps theirs instead of typing it."""
    from pair import PairError, list_tally_companies
    try:
        names = list_tally_companies(host or "localhost", int(port or 9000))
    except PairError as e:
        return _emit({"ok": False, "error": str(e)}, failed=True)
    except Exception:
        return _emit({"ok": False, "error": "Could not read companies from Tally."},
                     failed=True)
    _emit({"ok": True, "companies": names})


def _cli_set_company(name: str) -> None:
    """Persist the chosen Tally company without disturbing anything else."""
    import json as _json
    import os as _os
    from pair import default_config_path
    path = default_config_path()
    cfg = {}
    if _os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                cfg = _json.load(f) or {}
        except Exception:
            cfg = {}
    cfg["company_name"] = name
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        _json.dump(cfg, f, ensure_ascii=False, indent=2)
    _os.replace(tmp, path)
    _emit({"ok": True, "company_name": name})


def _cli_diagnose() -> None:
    """Self-diagnosis for the setup wizard / dashboard. Prints ONE JSON line:
    {ok, checks:[{name, ok, detail}]}. Each red check carries a plain-language
    fix, so the owner (or the operator, remotely) can see exactly what is wrong
    instead of guessing. This is the tool that turns 'it doesn't work' into 'the
    server is unreachable' or 'Tally is closed'."""
    import json as _json
    import os as _os
    from urllib import error as _er
    from urllib import request as _rq
    try:
        from pair import DEFAULT_BACKEND, USER_AGENT, default_config_path
    except ImportError:
        from tally_agent.pair import DEFAULT_BACKEND, USER_AGENT, default_config_path

    checks = []

    def add(name, ok, detail=""):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    def _get(url, timeout=12):
        return _rq.urlopen(_rq.Request(url, headers={"User-Agent": USER_AGENT}), timeout=timeout)

    # 1. Paired?
    cfg = {}
    path = default_config_path()
    if _os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                cfg = _json.load(f) or {}
        except Exception:
            cfg = {}
    paired = bool(cfg.get("agent_token") and cfg.get("business_id"))
    add("Set up (paired to your shop)", paired,
        "" if paired else "Not set up yet - enter your setup code.")

    backend = (cfg.get("backend_url") or DEFAULT_BACKEND).rstrip("/")
    token = cfg.get("agent_token") or ""
    company = cfg.get("company_name") or ""
    tally_host = cfg.get("tally_host") or "localhost"
    tally_port = int(cfg.get("tally_port") or 9000)

    # 2. Server reachable? (names the two field failures: firewall block / offline)
    server_ok = False
    try:
        server_ok = _get(f"{backend}/health").status == 200
        add("ASVA server reachable", server_ok,
            "" if server_ok else "The server answered but is not healthy.")
    except _er.HTTPError as e:
        low = b""
        try:
            low = e.read()
        except Exception:
            pass
        low = low.decode("utf-8", "replace").lower()
        if e.code == 403 or "1010" in low:
            add("ASVA server reachable", False,
                "Blocked by the firewall (bot check). Ask your ASVA contact to allow the app.")
        elif "1033" in low or e.code >= 520:
            add("ASVA server reachable", False,
                "Server is offline or restarting. Try again in a minute.")
        else:
            add("ASVA server reachable", False, f"Server said {e.code}.")
    except Exception:
        add("ASVA server reachable", False,
            "No internet on this computer, or the server address is wrong.")

    # 3. Token accepted?
    if paired and server_ok:
        try:
            ok = _get(f"{backend}/license/status?token={token}").status == 200
            add("Your shop is recognised", ok,
                "" if ok else "Re-pair with a fresh code.")
        except _er.HTTPError as e:
            add("Your shop is recognised", False,
                "Token not accepted - re-pair with a fresh code." if e.code == 401
                else f"Server said {e.code}.")
        except Exception:
            add("Your shop is recognised", False, "Could not check right now.")

    # 4. Tally open + right company?
    try:
        try:
            from tally_agent import tally_xml
        except ImportError:
            import tally_xml
        body = tally_xml.build_company_list_query().encode("utf-8")
        req = _rq.Request(f"http://{tally_host}:{tally_port}", data=body,
                          headers={"Content-Type": "text/xml"}, method="POST")
        raw = _rq.urlopen(req, timeout=12).read()
        companies = tally_xml.parse_companies(tally_xml.sanitize_xml(raw))
        add("TallyPrime is open", True, "")
        if company:
            match = company in companies
            add("Your company is loaded", match, "" if match else
                f"'{company}' is not open. Open now: {', '.join(companies) or 'none'}.")
    except Exception:
        add("TallyPrime is open", False,
            "Open TallyPrime and turn on its HTTP server (port 9000).")

    # 5. Shop WhatsApp linked?
    try:
        wa = str(cfg.get("shop_wa_url") or "http://localhost:3001").rstrip("/")
        d = _json.loads(_rq.urlopen(_rq.Request(f"{wa}/api/wa/status"), timeout=8)
                        .read().decode("utf-8", "replace"))
        ready = bool(d.get("ready"))
        add("Shop WhatsApp connected", ready,
            "" if ready else "Scan the QR to link your shop's WhatsApp.")
    except Exception:
        add("Shop WhatsApp connected", False, "WhatsApp is not running yet.")

    _emit({"ok": all(c["ok"] for c in checks), "checks": checks})


def main():
    parser = argparse.ArgumentParser(description="Tally Sync Agent")
    parser.add_argument('--import-masters', action='store_true', help='Run one-time import of all debtors')
    parser.add_argument('--sync', action='store_true', help='Run daily sync of Day Book')
    parser.add_argument('--watch', action='store_true', help='Live mode: push new bills to WhatsApp within ~2 minutes')
    parser.add_argument('--check-outstanding', action='store_true', help='PREVIEW bill-by-bill outstanding from Tally (changes nothing)')
    parser.add_argument('--refresh-outstanding', action='store_true', help='Apply Tally bill-by-bill outstanding as the source of truth (accurate amounts + dates)')
    parser.add_argument('--companies', action='store_true', help='List companies open in Tally (and which are connected to ASVA)')
    parser.add_argument('--add-company', metavar='NAME', help='Connect another Tally company to ASVA (its own separate data)')
    # --- Setup wizard commands (machine-readable JSON on stdout) ---
    parser.add_argument('--pair', metavar='CODE', help='Connect this install to its business with a one-time setup code')
    parser.add_argument('--list-companies-json', action='store_true', help='Print Tally companies as JSON (setup wizard)')
    parser.add_argument('--set-company', metavar='NAME', help='Save the chosen Tally company (setup wizard)')
    parser.add_argument('--drain-outbox', action='store_true', help='Deliver queued customer sends from this shop\'s WhatsApp (thin client)')
    parser.add_argument('--drain-receipts', action='store_true', help='Post owner-confirmed payments into Tally right now (one-shot)')
    parser.add_argument('--diagnose', action='store_true', help='Check server/Tally/WhatsApp connectivity and print JSON (setup wizard / doctor)')
    parser.add_argument('--backend', metavar='URL', help='Server URL to pair against')
    parser.add_argument('--tally-host', default='localhost')
    parser.add_argument('--tally-port', default=9000)

    args = parser.parse_args()

    # Setup commands run BEFORE load_config(): a fresh install has no config
    # yet, which is the entire point of pairing. They print one JSON line so
    # the wizard can show the owner a clean message instead of a traceback.
    if args.pair:
        return _cli_pair(args.pair, args.backend)
    if args.list_companies_json:
        return _cli_list_companies(args.tally_host, args.tally_port)
    if args.set_company:
        return _cli_set_company(args.set_company)
    if args.diagnose:
        return _cli_diagnose()

    if not (args.import_masters or args.sync or args.watch or args.check_outstanding
            or args.refresh_outstanding or args.companies or args.add_company
            or args.drain_outbox or args.drain_receipts):
        print("Please specify --import-masters, --sync, --watch, --check-outstanding, "
              "--refresh-outstanding, --companies, --add-company \"NAME\", --drain-outbox "
              "or --drain-receipts")
        sys.exit(1)

    config = load_config()

    # The outbox drainer needs only the backend + token + local WhatsApp, not
    # Tally - so it skips Tally discovery and runs on its own (its own process).
    if args.drain_outbox:
        try:
            asyncio.run(run_drain_outbox(config))
        except KeyboardInterrupt:
            log_and_print("Outbox drainer stopped.")
        return

    # Auto-discover host and port
    host, port = asyncio.run(auto_discover_tally(config))
    config['tally_host'] = host
    config['tally_port'] = port

    log_and_print(f"Connecting to Tally at {config['tally_host']}:{config['tally_port']}")
    log_and_print(f"Backend URL: {config['backend_url']}")

    if args.companies:
        asyncio.run(run_list_companies(config))
        return
    if args.add_company:
        asyncio.run(run_add_company(config, args.add_company))
        return

    # Every data action runs for EVERY connected company, one after another
    # (Tally's HTTP server is single-threaded - never talk to it in parallel).
    companies = company_entries(config)
    if len(companies) > 1:
        log_and_print(f"Serving {len(companies)} companies: "
                      + ", ".join(c['company_name'] for c in companies))

    for cfg in companies:
        log_and_print(f"Company: {cfg['company_name']}")
        asyncio.run(check_company(cfg))
        if args.check_outstanding:
            asyncio.run(run_check_outstanding(cfg))
        if args.refresh_outstanding:
            asyncio.run(run_apply_outstanding(cfg))
        if args.import_masters:
            asyncio.run(run_import(cfg))
        if args.sync:
            asyncio.run(run_sync(cfg))
        if args.drain_receipts:
            n = asyncio.run(run_receipts_drain(cfg, push_ledgers=True))
            log_and_print(f"Confirmed receipts posted to Tally: {n}")

    if args.watch:
        try:
            asyncio.run(run_watch_all(companies))
        except KeyboardInterrupt:
            log_and_print("Watch stopped.")

if __name__ == "__main__":
    main()
