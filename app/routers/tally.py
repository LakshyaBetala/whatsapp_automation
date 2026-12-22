import logging
import secrets
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import List, Optional
from fastapi import APIRouter, HTTPException, status, BackgroundTasks
from pydantic import BaseModel
from app.db import require_db
from app.routers.bills import _generate_and_deliver
from app.services import bill_notices, ratebook

log = logging.getLogger(__name__)
router = APIRouter(prefix="/tally", tags=["tally"])

class TallyDebtor(BaseModel):
    name: str
    opening_balance: float
    tally_group: str = ""
    whatsapp_number: Optional[str] = None  # agent extracts from Tally ledger/address
    email: Optional[str] = None            # Tally ledger E-Mail, for e-mail reminders
    credit_days: Optional[int] = None      # Tally BillCreditPeriod or shop default
    tally_guid: Optional[str] = None       # Tally's stable ledger id (rename-proof)


def _sync_emails(db, biz, debtors, ledger_to_id, errors) -> None:
    """Copy each party's Tally e-mail onto clients.email when it changed.
    Separate from the client insert so a database without the email column
    (migration 072 not run) loses only this step, never the sync."""
    wanted = {ledger_to_id[d.name]: d.email.strip().lower() for d in debtors
              if d.email and ledger_to_id.get(d.name)}
    if not wanted:
        return
    try:
        have = {c["id"]: c.get("email") for c in _fetch_all(lambda: db.table("clients")
                .select("id, email").eq("business_id", biz))}
    except Exception:
        return  # no email column yet
    for cid, email in wanted.items():
        if cid in have and have[cid] != email:
            try:
                db.table("clients").update({"email": email}).eq("id", cid).execute()
            except Exception as e:
                errors.append(f"email update failed: {e}")
                return


def _normalize_phone(raw: Optional[str]) -> Optional[str]:
    """Normalise to '91XXXXXXXXXX' or None if not a valid Indian mobile."""
    if not raw:
        return None
    digits = "".join(ch for ch in str(raw) if ch.isdigit())
    if len(digits) == 10 and digits[0] in "6789":
        return "91" + digits
    if len(digits) == 12 and digits.startswith("91") and digits[2] in "6789":
        return digits
    return None

class TallyImportPayload(BaseModel):
    business_id: uuid.UUID
    agent_token: str
    company_name: str
    debtors: list[TallyDebtor]

class TallyVoucherLine(BaseModel):
    """One item line of a sales invoice (Rate Book, migration 069).
    amount = billed_qty x rate x (1 - discount/100); qty may exceed billed_qty
    on a free-goods scheme."""
    item: str
    qty: Optional[float] = None
    billed_qty: Optional[float] = None
    unit: Optional[str] = None
    rate: Optional[float] = None          # list price, same for every customer
    discount: Optional[float] = None      # this customer's % off it
    amount: Optional[float] = None

class TallyVoucher(BaseModel):
    voucher_number: str
    voucher_type: str  # Sales or Receipt
    party_name: str
    amount: float
    date: str  # YYYY-MM-DD
    pdf_base64: Optional[str] = None   # Tally's own exported invoice PDF (agent attaches for new bills)
    # Sales item lines. Absent from every agent built before migration 069, so
    # it must stay optional - an old exe keeps syncing with no rate book.
    lines: Optional[list[TallyVoucherLine]] = None
    # The invoice's other ledger lines: {"CGST": 2349.2, "Coolie Expenses": 69}.
    charges: Optional[dict[str, float]] = None

class TallySyncPayload(BaseModel):
    business_id: uuid.UUID
    agent_token: str
    company_name: str
    sync_date: str  # YYYY-MM-DD
    vouchers: list[TallyVoucher]

def _fy_start(today: Optional[date] = None) -> date:
    """April 1 of the current Indian financial year."""
    d = today or date.today()
    year = d.year if d.month >= 4 else d.year - 1
    return date(year, 4, 1)


def _fetch_all(query_fn, page_size: int = 1000) -> list:
    """Page through a PostgREST query (Supabase caps responses at ~1000 rows).

    query_fn() must return a fresh query builder each call (filters applied,
    no range) - we add .range() per page.
    """
    rows: list = []
    start = 0
    while True:
        resp = query_fn().range(start, start + page_size - 1).execute()
        batch = resp.data or []
        rows.extend(batch)
        if len(batch) < page_size:
            return rows
        start += page_size


def _chunked(items: list, size: int = 200):
    for i in range(0, len(items), size):
        yield items[i:i + size]


def _sync_company_name(db, business_id, company_name: str) -> None:
    """The company name on the dashboard comes FROM TALLY, never hard-coded:
    whatever name the agent reports is written through to the business row.
    Best-effort - a rename must never fail a sync."""
    name = (company_name or "").strip()
    if not name:
        return
    try:
        r = (db.table("businesses").select("business_name")
             .eq("id", str(business_id)).limit(1).execute())
        if r.data and (r.data[0].get("business_name") or "") != name:
            db.table("businesses").update(
                {"business_name": name, "tally_company_name": name}
            ).eq("id", str(business_id)).execute()
            log.info("Business %s renamed from Tally: %s", business_id, name)
    except Exception:
        log.exception("Company-name sync failed (continuing)")


def _resolve_client(db, clients_by_ledger: dict, clients_by_guid: dict,
                    name: str, guid: Optional[str]):
    """Find the client for a Tally party by its stable GUID first, then by name.

    This is the permanent duplicate fix: Tally's GUID never changes when a shop
    renames a party or edits their number, so:
      1. GUID match -> the SAME client, even under a new name; propagate the
         rename onto the row (name + tally_ledger_name) so bills still match.
      2. No GUID match but name matches -> a legacy row from before GUIDs were
         stored; backfill the GUID so every future rename matches by GUID.
      3. Neither -> None (the caller creates a fresh client).
    Keeps both lookup maps consistent so later bill matching (by ledger name)
    sees the updated name. Returns the client dict or None."""
    guid = (guid or "").strip() or None
    name = (name or "").strip()
    if guid and guid in clients_by_guid:
        c = clients_by_guid[guid]
        if name and c.get("tally_ledger_name") != name:
            old = c.get("tally_ledger_name")
            try:
                db.table("clients").update(
                    {"tally_ledger_name": name, "name": name}).eq("id", c["id"]).execute()
            except Exception:
                log.exception("client rename update failed for %s", c["id"])
            if old and clients_by_ledger.get(old) is c:
                clients_by_ledger.pop(old, None)
            c["tally_ledger_name"] = name
            c["name"] = name
            clients_by_ledger[name] = c
        return c
    c = clients_by_ledger.get(name)
    if c and guid and not c.get("tally_guid"):
        try:
            db.table("clients").update({"tally_guid": guid}).eq("id", c["id"]).execute()
            c["tally_guid"] = guid
            clients_by_guid[guid] = c
        except Exception:
            log.exception("client guid backfill failed for %s", c["id"])
    return c


def _norm_ledger_key(s: Optional[str]) -> str:
    """Whitespace-collapsed, case-folded ledger name for a tolerant match."""
    return " ".join((s or "").split()).casefold()


def _lump_dates(bill_rows, prior, fy):
    """The honest (invoice_date, due_date) for a party's lump balance bill.

    A lump dated at FY start makes old debt look new: a Dec-2025 due showed as
    "172 days" (days since 1-Apr) instead of its real age, and that wrong date
    then drives the reminder cadence, the Today chase ranking and the DSO buckets.
    So prefer, in order:
      1. the party's own bill-wise rows - we have their real dates even when the
         amounts do not reconcile to the ledger total (which is why we lump);
      2. the oldest open bill we already hold for them - this is what carries a
         party's true age through an FY rollover (same business, new books);
      3. FY start, only when nothing at all is known.
    bill_rows entries are (vnum, ref, amount, invoice_date, due_date).
    Pure - unit tested.
    """
    if bill_rows:
        oldest = min(bill_rows, key=lambda r: str(r[3]))
        return oldest[3], oldest[4]
    if prior:
        return prior[0], prior[1]
    return fy, fy


def _make_outstanding_resolver(clients_by_ledger: dict, clients_by_guid: dict, parties):
    """Build the party matcher used by the AUTHORITATIVE outstanding refresh.

    Returns a ``resolve(name) -> client|None`` that lands on the RIGHT client even
    when the Tally name was renamed (matched on the stable GUID) or differs only by
    case / extra spaces (normalised fallback). Without this a renamed or
    space-changed party was SKIPPED, its bills FROZE at the last-synced amount (a
    payment never reduced them) and a duplicate row was spawned - the "stuck on the
    old balance" bug. Collisions (two ledgers that normalise the same) are marked
    ambiguous and never guessed - correctness over convenience. Pure + unit-tested;
    mirrors the fallback sync_daybook already uses for receipts.
    """
    clients_by_norm: dict = {}
    for _k, _c in clients_by_ledger.items():
        _nk = _norm_ledger_key(_k)
        clients_by_norm[_nk] = None if _nk in clients_by_norm else _c
    # name -> stable GUID from the full party list Tally sent, so a renamed party
    # (new name, same GUID) still resolves to its existing client row.
    name_to_guid = {}
    for p in (parties or []):
        nm = (getattr(p, "name", None) or "").strip()
        g = (getattr(p, "tally_guid", None) or "").strip()
        if nm and g:
            name_to_guid[nm] = g

    def resolve(nm: str):
        nm = (nm or "").strip()
        c = clients_by_ledger.get(nm)
        if c:
            return c
        g = name_to_guid.get(nm)
        if g and g in clients_by_guid:
            return clients_by_guid[g]
        return clients_by_norm.get(_norm_ledger_key(nm))

    return resolve


def _flag_setup_problem(db, business_id: str, problem: str) -> None:
    """Record a setup problem on the business (best-effort, never fails a sync).

    Surfaced on the owner's dashboard and in the Command Center so a shop that
    is technically 'online' but importing nothing can never read as healthy."""
    try:
        db.table("businesses").update({
            "setup_problem": problem[:400],
            "setup_problem_at": _dt_now_iso(),
        }).eq("id", business_id).execute()
    except Exception:
        log.exception("could not flag setup problem for business %s", business_id)


def _clear_setup_problem(db, business_id: str) -> None:
    """Clear the flag once real data flows again (best-effort)."""
    try:
        db.table("businesses").update({
            "setup_problem": None, "setup_problem_at": None,
        }).eq("id", business_id).execute()
    except Exception:
        log.debug("could not clear setup problem for business %s", business_id,
                  exc_info=True)


def _dt_now_iso() -> str:
    import datetime as _d
    return _d.datetime.now(_d.timezone.utc).isoformat()


def _verify_token(business_id: uuid.UUID, agent_token: str):
    db = require_db()
    resp = db.table("businesses").select("agent_token").eq("id", str(business_id)).execute()
    if not resp.data:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Business not found")
    stored = resp.data[0].get("agent_token") or ""
    if not secrets.compare_digest(str(stored), str(agent_token or "")):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid agent_token")
    return db


def due_from_terms(invoice_date: str, credit_days, fallback_days: int) -> str:
    """The due date for a bill whose credit period Tally did not report.

    Tally carries BILLCREDITPERIOD on the LEDGER, not on every bill, so the
    bill-wise outstanding export almost always omits it. Falling back to the
    bill date - what we used to do - silently stamped a 0-day term on every
    open bill of every party, and that term then drove the due date, the
    overdue count, the whole reminder cadence and the chase ranking. One shop
    read 222 days overdue on a bill that was 162, never sent a single pre-due
    reminder, and chased one party 5 days before its money was even due.

    The party's own credit_days is the honest answer; the shop's default (the
    owner's setting, else its trade-category norm) backs it up. Returns the
    invoice date unchanged if it will not parse, because a due date we cannot
    compute must become neither a crash nor a guess.
    """
    try:
        cd = int(credit_days or fallback_days)
    except (TypeError, ValueError):
        cd = fallback_days
    if cd <= 0:
        cd = fallback_days
    try:
        return (date.fromisoformat(str(invoice_date)[:10]) + timedelta(days=cd)).isoformat()
    except (TypeError, ValueError):
        return invoice_date


def _biz_default_credit_days(db, business_id) -> int:
    """The shop's fallback credit period (trade category / explicit override) for
    parties with no Tally BillCreditPeriod. Best-effort -> 30."""
    from app.models import resolve_default_credit_days
    try:
        r = (db.table("businesses").select("category, default_credit_days")
             .eq("id", str(business_id)).limit(1).execute()).data
        return resolve_default_credit_days(r[0] if r else None)
    except Exception:
        return 30

@router.get("/pending-refresh")
def pending_refresh(business_id: uuid.UUID, agent_token: str):
    """Agent polls this each watch tick. Returns whether the owner pressed
    'Reload data' (an override that forces an immediate outstanding refresh
    instead of waiting for the 5-min auto cycle). Cleared by /outstandings."""
    db = _verify_token(business_id, agent_token)
    req = False
    reconcile = False
    try:
        r = (db.table("businesses").select("refresh_requested_at, reconcile_requested_at")
             .eq("id", str(business_id)).limit(1).execute())
        if r.data:
            req = bool(r.data[0].get("refresh_requested_at"))
            reconcile = bool(r.data[0].get("reconcile_requested_at"))
    except Exception:
        # reconcile_requested_at missing (migration 049 not applied) - retry the
        # basic column so a normal Reload still works on an un-migrated DB.
        try:
            r = (db.table("businesses").select("refresh_requested_at")
                 .eq("id", str(business_id)).limit(1).execute())
            req = bool(r.data and r.data[0].get("refresh_requested_at"))
        except Exception:
            req = False
    # A reconcile is ALSO a refresh (it runs the same outstanding push, just with
    # the archive step turned on), so surface both.
    return {"requested": req or reconcile, "reconcile": reconcile}


# ── Payment-entry pipeline (PAID -> queue -> confirm -> Tally) ────────────────
class DepositLedgersPayload(BaseModel):
    business_id: uuid.UUID
    agent_token: str
    ledgers: List[str] = []


@router.post("/deposit-ledgers")
def push_deposit_ledgers(payload: DepositLedgersPayload):
    """The agent reports the shop's Cash/Bank ledger names (read from Tally) so
    the confirm popup can offer the owner their own deposit accounts."""
    db = _verify_token(payload.business_id, payload.agent_token)
    from app.services import receipts_queue as rq
    rq.set_deposit_ledgers(db, str(payload.business_id), payload.ledgers)
    return {"stored": len(payload.ledgers or [])}


def _receipt_out(rows: list) -> dict:
    return {"receipts": [{
        "id": r["id"],
        "party_ledger": r["party_ledger"],
        "party_display": r.get("party_display"),
        "amount": float(r["amount"]),
        "deposit_ledger": r.get("deposit_ledger") or "Cash",
        "receipt_date": str(r.get("receipt_date") or "")[:10],
    } for r in rows]}


@router.get("/receipts/confirmed")
def receipts_confirmed(business_id: uuid.UUID, agent_token: str):
    """Read-only peek at owner-approved receipts (does NOT claim them)."""
    db = _verify_token(business_id, agent_token)
    from app.services import receipts_queue as rq
    return _receipt_out(rq.list_confirmed(db, str(business_id)))


class ClaimPayload(BaseModel):
    business_id: uuid.UUID
    agent_token: str
    # The desktop app can write Sales Invoices (phone bills). Every agent built
    # before that leaves it out and is handed orders only: it would otherwise
    # write a bill as a Sales Order and report it posted.
    can_bill: bool = False


@router.post("/receipts/claim")
def receipts_claim(payload: ClaimPayload):
    """The agent CLAIMS confirmed receipts for posting: they flip confirmed ->
    posting and are returned once. A claimed (posting) receipt is never handed out
    again, so a lost report never causes a double post into Tally. The agent then
    posts each and reports posted/failed."""
    db = _verify_token(payload.business_id, payload.agent_token)
    from app.services import receipts_queue as rq
    return _receipt_out(rq.claim_confirmed(db, str(payload.business_id)))


class ReceiptReportPayload(BaseModel):
    business_id: uuid.UUID
    agent_token: str
    id: str
    ok: bool
    voucher_id: Optional[str] = None
    error: Optional[str] = None
    allocation: Optional[list] = None


@router.post("/receipts/report")
def receipts_report(payload: ReceiptReportPayload):
    """The agent reports the outcome of writing a confirmed receipt into Tally.
    Success -> 'posted' (keeps the voucher id + allocation for revert/audit);
    failure -> 'failed' (with the error surfaced to the owner in the app)."""
    db = _verify_token(payload.business_id, payload.agent_token)
    from app.services import receipts_queue as rq
    if payload.ok:
        rq.mark(db, payload.id, "posted", voucher_id=payload.voucher_id,
                allocation=payload.allocation)
    else:
        rq.mark(db, payload.id, "failed", error=payload.error or "Tally rejected the entry")
    return {"recorded": True}


# ── Order Desk (app/services/orders.py) ──────────────────────────────────
class StockItemIn(BaseModel):
    name: str
    unit: Optional[str] = None
    stock: Optional[float] = None
    rate: Optional[float] = None
    group: Optional[str] = None     # Tally stock group, usually the brand


class StockItemsPayload(BaseModel):
    business_id: uuid.UUID
    agent_token: str
    items: list[StockItemIn]


@router.post("/stock-items")
def push_stock_items(payload: StockItemsPayload):
    """The agent sends the shop's full stock-item list from Tally. It replaces
    the Tally-sourced list; items no longer in Tally are switched off, and the
    shop's learned words for each item are kept."""
    db = _verify_token(payload.business_id, payload.agent_token)
    from app.services import order_match, orders
    if len(payload.items) > order_match.MAX_ITEMS:
        raise HTTPException(status_code=413, detail="Too many items")
    n = orders.store_items(db, str(payload.business_id),
                           [i.model_dump() for i in payload.items], source="tally")
    return {"stored": n}


@router.post("/orders/claim")
def orders_claim(payload: ClaimPayload):
    """The agent CLAIMS confirmed orders to write into Tally as Sales Orders,
    exactly like receipts: each is handed out once. `enabled` tells the agent
    whether to keep this shop's item list fresh at all."""
    db = _verify_token(payload.business_id, payload.agent_token)
    from app.services import orders
    bid = str(payload.business_id)
    f = orders.flags(db, bid)
    rows = orders.claim_confirmed(db, bid, can_bill=payload.can_bill) if f["tally_write"] else []
    from app.services import team        # a salesman picks items from the same list
    return {"enabled": f["enabled"] or bool(team.salesmen(db, bid)), "orders": [orders.for_agent(r) for r in rows]}


class OrderReportPayload(BaseModel):
    business_id: uuid.UUID
    agent_token: str
    id: str
    ok: bool
    voucher_id: Optional[str] = None
    error: Optional[str] = None


@router.post("/orders/report")
def orders_report(payload: OrderReportPayload):
    db = _verify_token(payload.business_id, payload.agent_token)
    from app.services import orders
    orders.report(db, str(payload.business_id), payload.id, payload.ok,
                  voucher_id=payload.voucher_id, error=payload.error)
    return {"recorded": True}


class RegisterCompanyPayload(BaseModel):
    account_token: str      # agent_token of the customer's PRIMARY company
    company_name: str       # the Tally company to add


@router.post("/companies/register")
def register_company(payload: RegisterCompanyPayload):
    """Add another Tally company under an existing customer account.

    Each Tally company gets its OWN businesses row = its own fully isolated
    data (bills/clients/messages scoped by business_id). Owner contact, plan
    and payment settings are inherited from the primary company; the bot and
    digest answer the owner from the OLDEST (primary) company. Idempotent:
    re-registering the same company returns its existing credentials.
    """
    import secrets
    db = require_db()
    acct = (db.table("businesses").select(
        "id, owner_name, business_name, whatsapp_number, plan, msg_language, "
        "upi_vpa, upi_vpa_2, upi_vpa_3, discount_pct, reminder_hour, "
        "plan_expires_on, timezone, account_id")
        .eq("agent_token", payload.account_token).order("created_at")
        .limit(1).execute())
    if not acct.data:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail="Invalid account token")
    src = acct.data[0]
    name = (payload.company_name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="company_name required")
    if name == (src.get("business_name") or ""):
        raise HTTPException(status_code=400,
                            detail="That is already the primary company")

    existing = (db.table("businesses").select("id, agent_token")
                .eq("whatsapp_number", src["whatsapp_number"])
                .eq("business_name", name).limit(1).execute())
    if existing.data:
        return {"business_id": existing.data[0]["id"],
                "agent_token": existing.data[0]["agent_token"],
                "company_name": name, "created": False}

    new_token = secrets.token_urlsafe(32)
    row = db.table("businesses").insert({
        "owner_name": src.get("owner_name") or name,
        "business_name": name,
        "tally_company_name": name,
        "whatsapp_number": src["whatsapp_number"],
        "plan": src.get("plan") or "starter",
        "msg_language": src.get("msg_language"),
        "upi_vpa": src.get("upi_vpa"),
        "upi_vpa_2": src.get("upi_vpa_2"),
        "upi_vpa_3": src.get("upi_vpa_3"),
        "discount_pct": src.get("discount_pct"),
        "reminder_hour": src.get("reminder_hour"),
        # Its OWN subscription. One company = one business = one subscription, so
        # a second company must NOT inherit the primary's paid-until date (that
        # was a straight revenue leak: unlimited free companies under one payment).
        # The operator activates it in the Command Center, which IS "buy another
        # subscription". During the free pilot every business is active anyway.
        "plan_expires_on": None,
        # Explicit account link, so "this owner's companies" no longer depends on
        # matching a phone number that can change.
        "account_id": src.get("account_id") or src["id"],
        "timezone": src.get("timezone") or "Asia/Kolkata",
        "agent_token": new_token,
        "onboarding_status": "active",
    }).execute()
    log.info("Registered sibling company '%s' under %s", name, src["id"])
    return {"business_id": row.data[0]["id"], "agent_token": new_token,
            "company_name": name, "created": True}


@router.post("/import")
async def import_outstanding(payload: TallyImportPayload):
    """Bulk import of debtors. Batched: ~6 Supabase round-trips for a
    1,000-debtor shop instead of ~2,000 (Tokyo latency made the per-row
    version time out the agent)."""
    db = _verify_token(payload.business_id, payload.agent_token)
    biz = str(payload.business_id)
    biz_cd = _biz_default_credit_days(db, biz)   # trade-category fallback credit period
    _sync_company_name(db, biz, payload.company_name)

    from app.services import tally_freshness as _fresh
    _fresh.stamp_sync(db, biz)   # the figures are current as of now
    clients_created = 0
    credit_balances = 0
    zero_balances = 0
    phones_added = 0
    errors = []

    # Start of the current Indian financial year (Apr 1)
    fy_start = _fy_start()

    # ── Prefetch existing state (2 paged queries) ─────────────────────
    all_clients = _fetch_all(lambda: db.table("clients")
                             .select("id, tally_ledger_name, whatsapp_number, credit_days, tally_guid")
                             .eq("business_id", biz))
    existing_clients = {
        c["tally_ledger_name"]: c for c in all_clients if c.get("tally_ledger_name")
    }
    clients_by_guid = {c["tally_guid"]: c for c in all_clients if c.get("tally_guid")}
    existing_obs = {
        b["tally_voucher_number"]
        for b in _fetch_all(lambda: db.table("bills")
                            .select("tally_voucher_number")
                            .eq("business_id", biz)
                            .eq("is_opening_balance", True))
    }

    # ── Classify debtors; per-row updates only for real backfills ─────
    new_rows = []
    ledger_to_id = {name: c["id"] for name, c in existing_clients.items()}
    for debtor in payload.debtors:
        try:
            phone = _normalize_phone(debtor.whatsapp_number)
            credit_days = debtor.credit_days if debtor.credit_days and 1 <= debtor.credit_days <= 365 else None
            if debtor.opening_balance < 0:
                credit_balances += 1
            elif debtor.opening_balance == 0:
                zero_balances += 1

            # Match by stable GUID first (rename-proof), then name; backfills the
            # GUID onto legacy rows and propagates a Tally rename to the same row.
            existing = _resolve_client(db, existing_clients, clients_by_guid,
                                       debtor.name, debtor.tally_guid)
            if existing is None:
                row = {
                    "business_id": biz,
                    "name": debtor.name,
                    "tally_ledger_name": debtor.name,
                    "tally_group": debtor.tally_group,
                    "whatsapp_number": phone,
                    "tally_guid": (debtor.tally_guid or "").strip() or None,
                    # OFF, deliberately. Every owner who actually opened ASVA
                    # had used it to switch ASVA off - 915 of 1,043 parties at
                    # one shop. Importing the book no longer means chasing it;
                    # the owner picks who to chase (services/shortlist.py).
                    "reminders_enabled": False,
                }
                # Tally credit period wins; else the shop's trade-category default
                # (never leave it null - due dates must be category-correct).
                row["credit_days"] = credit_days or biz_cd
                new_rows.append(row)
                if phone:
                    phones_added += 1
            else:
                updates = {}
                # Tally is the source of truth for the customer's number: set it
                # if we have none, OR if it changed in Tally (the shop corrected
                # or updated the mobile). Only overwrite when Tally actually has a
                # number, so a blank Tally field never wipes an existing one.
                if phone and phone != existing.get("whatsapp_number"):
                    updates["whatsapp_number"] = phone
                    phones_added += 1
                # Adopt Tally credit terms only while the client still has an
                # untouched fallback (null or the trade-category default) - a real
                # Tally period or a manual edit always wins.
                if credit_days and existing.get("credit_days") in (None, biz_cd) and credit_days != existing.get("credit_days"):
                    updates["credit_days"] = credit_days
                if updates:
                    db.table("clients").update(updates).eq("id", existing["id"]).execute()
        except Exception as e:
            errors.append(f"Error processing debtor {debtor.name}: {str(e)}")

    # ── Bulk insert new clients (chunked) ─────────────────────────────
    for chunk in _chunked(new_rows):
        try:
            resp = db.table("clients").insert(chunk).execute()
            for c in resp.data or []:
                ledger_to_id[c["tally_ledger_name"]] = c["id"]
            clients_created += len(resp.data or [])
        except Exception as e:
            errors.append(f"Bulk client insert failed for {len(chunk)} rows: {str(e)}")

    # Renames applied above may have re-keyed existing_clients; make sure the
    # OB lookup below can find every party by its current name.
    ledger_to_id.update({name: c["id"] for name, c in existing_clients.items()})
    _sync_emails(db, biz, payload.debtors, ledger_to_id, errors)

    # ── Bulk insert opening-balance bills (chunked) ───────────────────
    ob_rows = []
    payload_claimed: set = set()
    for debtor in payload.debtors:
        if debtor.opening_balance <= 0:
            continue
        client_id = ledger_to_id.get(debtor.name)
        if not client_id:
            continue
        v_num = f"OB-{debtor.name[:20]}"
        if v_num in payload_claimed:
            # Two debtors share the first 20 chars - full name disambiguates
            v_num = f"OB-{debtor.name}"
        payload_claimed.add(v_num)
        if v_num in existing_obs:
            continue
        existing_obs.add(v_num)
        ob_rows.append({
            "business_id": biz,
            "client_id": client_id,
            "invoice_number": v_num,
            "tally_voucher_number": v_num,
            "amount": debtor.opening_balance,
            "paid_amount": 0.0,
            "invoice_date": fy_start.isoformat(),
            "due_date": fy_start.isoformat(),  # already outstanding - due immediately
            "status": "pending",
            "is_opening_balance": True,
        })
    for chunk in _chunked(ob_rows):
        try:
            db.table("bills").insert(chunk).execute()
        except Exception as e:
            errors.append(f"Bulk OB-bill insert failed for {len(chunk)} rows: {str(e)}")

    # First time a shop's data lands, welcome the owner (once). Best-effort - a
    # failed welcome must never fail the import.
    try:
        from app.services import assistant
        await assistant.welcome_owner_if_new(db, biz)
    except Exception:
        log.warning("first-sync welcome skipped", exc_info=True)

    return {
        "clients_created": clients_created,
        "credit_balances": credit_balances,
        "zero_balances": zero_balances,
        "phones_added": phones_added,
        "errors": errors
    }

@router.post("/sync")
async def sync_daybook(payload: TallySyncPayload, background_tasks: BackgroundTasks):
    """Apply the FY voucher dump. Batched prefetch (3 paged queries)
    instead of 2 lookups per voucher - Tokyo latency budget."""
    db = _verify_token(payload.business_id, payload.agent_token)
    biz = str(payload.business_id)
    biz_cd = _biz_default_credit_days(db, biz)   # trade-category fallback credit period
    _sync_company_name(db, biz, payload.company_name)
    # Liveness for the ops health monitor: the watcher posts here every ~60s.
    from app.services import license as _lic
    _lic.stamp_last_seen(db, biz)
    # Distinct from last_seen, which the desktop heartbeat also stamps: this is
    # the only thing that says the FIGURES are current.
    from app.services import tally_freshness as _fresh
    _fresh.stamp_sync(db, biz)

    sales_processed = 0
    new_bills = 0
    receipts_processed = 0
    rate_lines = 0    # Rate Book item lines stored this sync (migration 069)
    unmatched_parties = []
    errors = []
    from app.services import plans
    by_mail = plans.mail_reach(db, biz)   # e-mail plan: an address is enough, no WhatsApp number needed
    delivered = []   # voucher numbers actually sent - the agent cleans these PDFs up
    pdf_skipped = []  # exported PDFs we did NOT send + the reason (owner feedback)

    # ── Prefetch: clients, existing bills, applied receipts ──────────
    clients_by_ledger = {
        c["tally_ledger_name"]: c
        for c in _fetch_all(lambda: db.table("clients")
                            .select("id, tally_ledger_name, whatsapp_number, credit_days")
                            .eq("business_id", biz))
        if c.get("tally_ledger_name")
    }
    # A voucher's party name must match a client's ledger name to record its bill
    # or receipt. Exact match can fail on a stray space or a case change, which
    # SILENTLY DROPPED a real Tally payment (it never reached the party page and
    # the bill never updated). So also keep a whitespace/case-normalised lookup as
    # a fallback. Collisions (two ledgers that normalise the same) are marked
    # ambiguous and NOT guessed - correctness over convenience.
    def _norm_ledger(s: str) -> str:
        return " ".join((s or "").split()).casefold()
    clients_by_ledger_norm: dict = {}
    for _k, _c in clients_by_ledger.items():
        _nk = _norm_ledger(_k)
        clients_by_ledger_norm[_nk] = None if _nk in clients_by_ledger_norm else _c
    bills_by_voucher = {
        b["tally_voucher_number"]: b
        for b in _fetch_all(lambda: db.table("bills")
                            .select("id, tally_voucher_number, amount, pdf_url")
                            .eq("business_id", biz))
        if b.get("tally_voucher_number")
    }
    applied_receipts = {
        (r["tally_voucher_number"], str(r["receipt_date"]))
        for r in _fetch_all(lambda: db.table("tally_receipts")
                            .select("tally_voucher_number, receipt_date")
                            .eq("business_id", biz))
    }

    for v in payload.vouchers:
        try:
            # Match party (prefetched): exact ledger name first, then a
            # whitespace/case-normalised fallback so a real payment is never
            # silently dropped over a trivial name difference.
            client = clients_by_ledger.get(v.party_name)
            if not client:
                client = clients_by_ledger_norm.get(_norm_ledger(v.party_name))
            if not client:
                unmatched_parties.append(v.party_name)
                if v.pdf_base64:
                    pdf_skipped.append({"voucher": v.voucher_number,
                                        "reason": f"customer '{v.party_name}' is not in ASVA yet - "
                                                  f"press Reload data, then re-export the bill"})
                continue
            client_id = client["id"]

            if v.voucher_type.lower() == "sales":
                existing_bill = bills_by_voucher.get(v.voucher_number)
                invoice_date = date.fromisoformat(v.date)
                is_new_bill = not existing_bill
                if not existing_bill:
                    # New bill insert - due_date = invoice_date + client credit period
                    # (Tally BillCreditPeriod, else the shop's trade-category default).
                    credit_days = client.get("credit_days") or biz_cd
                    due_date = invoice_date + timedelta(days=credit_days)
                    inserted_bill = db.table("bills").insert({
                        "business_id": biz,
                        "client_id": client_id,
                        "invoice_number": v.voucher_number,
                        "tally_voucher_number": v.voucher_number,
                        "amount": v.amount,
                        "paid_amount": 0.0,
                        "invoice_date": invoice_date.isoformat(),
                        "due_date": due_date.isoformat(),
                        "status": "pending",
                        "is_opening_balance": False
                    }).execute()
                    bill_row = inserted_bill.data[0]
                    bills_by_voucher[v.voucher_number] = bill_row
                    sales_processed += 1
                    new_bills += 1
                else:
                    bill_row = existing_bill
                    # Update only when the amount actually changed (rare)
                    if float(existing_bill.get("amount") or 0) != float(v.amount):
                        db.table("bills").update({
                            "amount": v.amount,
                            "invoice_date": v.date
                        }).eq("id", existing_bill["id"]).execute()
                    sales_processed += 1

                # Rate Book (migration 069): the item lines of this invoice, so
                # the shop can be asked later what this party paid for this item.
                # Upserted on (bill, item), so the FY replay never duplicates.
                # Older agents send no lines at all and simply skip this.
                if v.lines:
                    rate_lines += ratebook.store_lines(
                        db, biz, bill_row["id"], client_id, v.date, v.lines)
                if v.charges:
                    ratebook.store_charges(db, biz, bill_row, v.charges)

                # Deliver to the customer ONLY when the owner exported this bill
                # from Tally: their TDL drops the exact Tally PDF into the pickup
                # folder, the agent attaches it as pdf_base64, and we send. No
                # exported PDF => the bill is recorded but NOTHING is sent, so the
                # owner controls exactly which bills go out. pdf_url is the
                # "already delivered" marker (set just before send), so a bill is
                # never re-sent even across the outstanding-reconcile. The first
                # sync replays the whole FY, so skip anything older than a few
                # days to avoid blasting historic invoices at onboarding.
                # Deliver if the bill is recent. 10-day window (was 3) so a bill
                # exported while the watcher was down/offline still goes out when
                # it recovers - but old FY invoices at first onboarding don't.
                # pdf_url doubles as the "already delivered" marker.
                # A PDF is attached ONLY when the owner physically exported this
                # bill into the pickup folder - always a deliberate act - so we
                # deliver it whenever it can go, and tell the owner the exact
                # reason when it can't (no number / too old / already sent). The
                # 35-day window (was 10) keeps the whole FY replay from blasting
                # historic invoices at first onboarding while still letting a bill
                # the owner exported weeks ago go out.
                already_sent = bool(bill_row.get("pdf_url"))
                fresh = invoice_date >= date.today() - timedelta(days=35)
                if v.pdf_base64 and already_sent:
                    pass  # sent before - silent, not a problem to report
                elif v.pdf_base64 and not (client.get("whatsapp_number") or client_id in by_mail):
                    pdf_skipped.append({"voucher": v.voucher_number,
                                        "reason": "this customer has no WhatsApp number in Tally - "
                                                  "add their mobile in Tally, then re-export"})
                elif v.pdf_base64 and not fresh:
                    pdf_skipped.append({"voucher": v.voucher_number,
                                        "reason": "bill is older than 35 days - not sent automatically"})
                elif v.pdf_base64 and not already_sent and fresh:
                    # Upload to Storage for the dashboard link (best-effort), but
                    # DELIVER using the base64 we already hold - so a storage
                    # hiccup can never stop the send. Mark delivered BEFORE the
                    # background send so a slow send can't double-fire next tick.
                    url = None
                    try:
                        from app.services import pdf as pdf_service
                        url = await pdf_service.upload_pdf_base64(
                            bill_row["id"], v.voucher_number, v.pdf_base64)
                    except Exception as e:
                        log.warning("Tally PDF storage upload failed for %s (delivering anyway): %s",
                                    v.voucher_number, e)
                    marker = url or "sent"
                    db.table("bills").update({"pdf_url": marker}).eq("id", bill_row["id"]).execute()
                    bill_row["pdf_url"] = marker
                    background_tasks.add_task(
                        _generate_and_deliver, bill_row["id"], v.pdf_base64,
                        f"Invoice_{v.voucher_number}.pdf")
                    delivered.append(v.voucher_number)
                elif (not v.pdf_base64 and is_new_bill and (client.get("whatsapp_number") or client_id in by_mail)
                      and bill_notices.is_fresh(invoice_date, date.today())):
                    # No exported PDF (the usual case): the bill still reaches the
                    # customer as a short text 5-10 minutes after this sync, merged
                    # with their other new bills (bill_notices). Fresh bills only, so
                    # the first sync's full-year replay messages nobody.
                    bill_notices.schedule(db, biz, client_id, bill_row["id"])

            elif v.voucher_type.lower() == "receipt":
                # Idempotency: every sync sends the full FY (Tally ignores
                # date filters over HTTP) - apply each receipt exactly once.
                if (v.voucher_number, v.date) in applied_receipts:
                    continue
                applied_receipts.add((v.voucher_number, v.date))
                db.table("tally_receipts").insert({
                    "business_id": biz,
                    "tally_voucher_number": v.voucher_number,
                    "party_name": v.party_name,
                    "amount": v.amount,
                    "receipt_date": v.date,
                    "client_id": client_id,   # link by id (rename-proof), migration 038
                }).execute()
                # Money arrived: close any "tapped Pay" the customer left open
                # on the pay page (Expected list). Best-effort, never fatal.
                try:
                    from app.services import pay_signals
                    pay_signals.resolve_for_receipt(db, biz, client_id, v.amount, "tally")
                except Exception:
                    log.debug("pay signal resolve skipped", exc_info=True)

                # Find oldest open TALLY bills. WhatsApp-made bills (source
                # photo/manual) are excluded: a Tally receipt is money Tally
                # recorded against Tally bills - letting it pay off a WhatsApp
                # bill would corrupt both balances. Those are settled via the
                # dashboard's record-payment or the owner's PAID command.
                open_bills_resp = db.table("bills").select("id, amount, paid_amount, status").eq("client_id", client_id).eq("source", "tally").in_("status", ["pending", "partial", "overdue"]).order("invoice_date").execute()

                remaining_payment = v.amount
                for b in open_bills_resp.data:
                    if remaining_payment <= 0:
                        break

                    bill_due = b["amount"] - b["paid_amount"]
                    if bill_due <= 0:
                        continue

                    pay_amt = min(remaining_payment, bill_due)
                    new_paid = b["paid_amount"] + pay_amt
                    new_status = "paid" if new_paid >= b["amount"] else "partial"

                    bill_update = {"paid_amount": new_paid, "status": new_status}
                    if new_status == "paid":
                        # True settlement date = the receipt's own date (the day the
                        # money came), NOT now() - so days-to-pay is honest. Only
                        # stamped when the bill is FULLY cleared (migration 039).
                        bill_update["settled_at"] = str(v.date)
                    db.table("bills").update(bill_update).eq("id", b["id"]).execute()

                    remaining_payment -= pay_amt

                receipts_processed += 1

        except Exception as e:
            errors.append(f"Error processing {v.voucher_type} {v.voucher_number}: {str(e)}")

    # Log to tally_syncs (schema: sync_type enum, records_synced, success, error)
    try:
        # Unmatched parties (CASH, internal accounts) are informational -
        # only real errors mark the sync as failed.
        error_list = sorted(set(unmatched_parties)) + errors
        db.table("tally_syncs").insert({
            "business_id": str(payload.business_id),
            "sync_type": "poll",
            "records_synced": sales_processed + receipts_processed,
            "success": len(errors) == 0,
            "error": "; ".join(error_list)[:2000] if error_list else None,
        }).execute()
    except Exception as e:
        log.error(f"Failed to write to tally_syncs: {e}")

    return {
        "sales_processed": sales_processed,
        "new_bills": new_bills,
        "receipts_processed": receipts_processed,
        "rate_lines": rate_lines,
        "unmatched_parties": unmatched_parties,
        "delivered": delivered,
        "pdf_skipped": pdf_skipped,
        "errors": errors
    }


class TallyOpenBill(BaseModel):
    party_name: str
    bill_ref: str = ""
    bill_date: Optional[str] = None   # YYYY-MM-DD
    due_date: Optional[str] = None    # YYYY-MM-DD
    amount: float                     # Tally's NET outstanding for this bill


class TallyContact(BaseModel):
    name: str                              # tally ledger name
    whatsapp_number: Optional[str] = None  # agent-extracted number (field/alias/address)
    tally_guid: Optional[str] = None       # stable ledger id (rename-proof)


class TallyParty(BaseModel):
    """A Sundry-Debtor ledger, sent on every refresh so the backend can create
    parties added in Tally AFTER the one-time import."""
    name: str
    whatsapp_number: Optional[str] = None
    credit_days: Optional[int] = None
    tally_group: Optional[str] = None
    tally_guid: Optional[str] = None       # stable ledger id (rename-proof)


def _sync_contacts(db, biz: str, contacts: list, clients_by_ledger: dict) -> int:
    """Keep customer WhatsApp numbers in step with Tally (the source of truth).
    Runs every refresh but is cheap: only the few clients whose number actually
    changed get written. Update-only - never creates clients here."""
    updated = 0
    for ct in contacts or []:
        phone = _normalize_phone(ct.whatsapp_number)
        if not phone:
            continue
        c = clients_by_ledger.get(ct.name)
        if c and phone != c.get("whatsapp_number"):
            try:
                db.table("clients").update({"whatsapp_number": phone}).eq("id", c["id"]).execute()
                c["whatsapp_number"] = phone
                updated += 1
            except Exception:
                log.exception("contact number sync failed for %s", ct.name)
    if updated:
        log.info("Synced %d customer WhatsApp number(s) from Tally", updated)
    return updated


class TallyOutstandingsPayload(BaseModel):
    business_id: uuid.UUID
    agent_token: str
    company_name: str
    bills: list[TallyOpenBill]
    all_parties: list[str] = []       # every debtor ledger (to clear fully-paid ones)
    reconcile: bool = False           # true = also archive clients no longer in Tally
    contacts: list[TallyContact] = [] # {name, whatsapp_number} - keeps numbers current
    parties: list[TallyParty] = []    # full debtor details -> auto-create new ones
    # Ledger ClosingBalance per party (Tally's authoritative "what they owe
    # today" total). This is the source of truth for the amount; the bill-wise
    # list above only breaks it into aged bills WHEN it reconciles. Sending
    # this fixes parties whose ledgers don't 'maintain balances bill-by-bill'
    # (they return zero bills, so without this they'd wrongly show as cleared).
    ledger_balances: dict[str, float] = {}


def _run_reconcile(db, biz: str, all_clients: list, all_parties: list, parties: list) -> int:
    """Archive Tally-sourced clients that are NO LONGER in Tally's debtor list
    (deleted in Tally). SOFT and reversible: sets archived_at + excluded (so it is
    guaranteed no reminders even if a display filter is missed) and turns reminders
    off - but never deletes a row, so all bills/history survive and INCLUDE / a
    reappearance restores it. NON-Tally (manually added) parties are never touched.
    Aborts if Tally sent a suspiciously short list, so a partial export can't wipe
    the fleet. Returns how many were archived."""
    def _n(s):
        return " ".join((s or "").split()).casefold()

    live_names = {_n(x) for x in (all_parties or []) if x}
    live_guids = {(getattr(p, "tally_guid", "") or "").strip() for p in (parties or [])}
    live_guids.discard("")

    tally_clients = [c for c in all_clients if (c.get("tally_ledger_name") or "").strip()]
    if not tally_clients:
        return 0
    present = [c for c in tally_clients
               if _n(c.get("tally_ledger_name")) in live_names
               or (c.get("tally_guid") or "").strip() in live_guids]
    # SAFETY: if we can account for fewer than half the Tally parties we know, the
    # export is suspect (Tally still loading, wrong company, partial read) - do
    # NOTHING rather than risk archiving live parties.
    if len(present) < 0.5 * len(tally_clients):
        log.warning("reconcile ABORTED for %s: only %d/%d parties present (looks partial)",
                    biz, len(present), len(tally_clients))
        return 0

    present_ids = {c["id"] for c in present}
    missing_ids = [c["id"] for c in tally_clients if c["id"] not in present_ids]
    now = datetime.now(timezone.utc).isoformat()
    archived = 0
    for chunk in _chunked(missing_ids):
        try:
            db.table("clients").update(
                {"archived_at": now, "excluded": True, "reminders_enabled": False}
            ).in_("id", chunk).execute()
            archived += len(chunk)
        except Exception:
            log.exception("reconcile archive chunk failed for %s", biz)
    # A party that had been archived but is BACK in Tally is restored.
    back_ids = [c["id"] for c in present if c.get("archived_at")]
    for chunk in _chunked(back_ids):
        try:
            db.table("clients").update(
                {"archived_at": None, "excluded": False}
            ).in_("id", chunk).execute()
        except Exception:
            log.exception("reconcile restore chunk failed for %s", biz)
    log.info("reconcile %s: archived %d, restored %d", biz, archived, len(back_ids))
    return archived


class ExportedBillPayload(BaseModel):
    """One PDF the agent found sitting in the pickup folder."""
    business_id: uuid.UUID
    agent_token: str
    voucher_number: str
    pdf_base64: str


@router.post("/bill-pdf")
def deliver_exported_bill(payload: ExportedBillPayload,
                                background_tasks: BackgroundTasks):
    """Send a bill the owner exported, whoever matched it and however old it is.

    The sync only delivers PDFs whose voucher is in that same batch and under
    35 days old. Anything else used to sit in the folder with no explanation.
    Dropping a PDF into the folder is a deliberate act by the owner, so here the
    age does not matter and a previous send does not block a re-send; the agent
    moves the file out of the folder afterwards, so nothing can loop.
    """
    db = _verify_token(payload.business_id, payload.agent_token)
    biz = str(payload.business_id)
    vnum = (payload.voucher_number or "").strip()
    if not vnum:
        return {"sent": False, "reason": "no bill number in the file name"}

    rows = (db.table("bills")
            .select("id, client_id, invoice_number, tally_voucher_number, invoice_date")
            .eq("business_id", biz).eq("tally_voucher_number", vnum)
            .limit(1).execute()).data
    if not rows:
        rows = (db.table("bills")
                .select("id, client_id, invoice_number, tally_voucher_number, invoice_date")
                .eq("business_id", biz).eq("invoice_number", vnum)
                .limit(1).execute()).data
    if not rows:
        return {"sent": False,
                "reason": "this bill is not in ASVA yet - press Tally refresh, then re-export"}
    bill = rows[0]

    cl = (db.table("clients").select("id, name, whatsapp_number")
          .eq("id", bill["client_id"]).limit(1).execute()).data
    client = cl[0] if cl else None
    if not client:
        return {"sent": False, "reason": "the customer for this bill is not in ASVA"}
    if not client.get("whatsapp_number"):
        return {"sent": False,
                "reason": "this customer has no WhatsApp number - add their mobile, then re-export"}

    # Mark before sending, so a slow send cannot be started twice by two ticks.
    try:
        db.table("bills").update({"pdf_url": "sent"}).eq("id", bill["id"]).execute()
    except Exception:
        pass
    background_tasks.add_task(_generate_and_deliver, bill["id"], payload.pdf_base64,
                              f"Invoice_{vnum}.pdf")
    log.info("exported bill %s queued for %s", vnum, client.get("name"))
    return {"sent": True, "party": client.get("name") or ""}


@router.post("/outstandings")
def import_outstandings(payload: TallyOutstandingsPayload, background_tasks: BackgroundTasks):
    """Make Tally's bill-by-bill OUTSTANDING the source of truth.

    Each open bill is upserted (keyed by tally_voucher_number = TB-<client>-<ref>)
    with Tally's NET amount and real dates, so overdue days and amounts are
    exact. Bills a debtor no longer owes are marked paid. When a bill's net
    DROPS between refreshes a payment happened, so the customer gets a
    'received X, remaining Y' confirmation. Runs every sync cycle.
    """
    from collections import defaultdict
    db = _verify_token(payload.business_id, payload.agent_token)
    biz = str(payload.business_id)
    from app.services import tally_freshness as _fresh
    _fresh.stamp_sync(db, biz)   # the figures are current as of now
    _sync_company_name(db, biz, payload.company_name)
    fy = _fy_start().isoformat()

    biz_row = db.table("businesses").select("plan").eq("id", biz).limit(1).execute()
    plan_name = biz_row.data[0]["plan"] if biz_row.data else "starter"

    # ── A refresh that finds NO customers is a broken setup, not a quiet day ──
    # A shop whose Tally groups customers under a renamed reserved group (or
    # outside the Sundry Debtors tree) sends an EMPTY party list on every cycle.
    # That used to log records_synced=0 / success=true / error=null, so the sync
    # looked clean and the owner's dashboard said "All clear" on a shop that had
    # never imported a single party. Flag it loudly, server-side, so it surfaces
    # even for agents too old to report the problem themselves.
    if not payload.parties and not payload.all_parties:
        _flag_setup_problem(
            db, biz,
            "Tally answered but ASVA could not find any customers in it. This "
            "usually means the customer group is named something other than "
            "Sundry Debtors. Nothing has been changed.")
        try:
            db.table("tally_syncs").insert({
                "business_id": biz, "sync_type": "poll", "records_synced": 0,
                "success": False,
                "error": "no debtor parties returned by the agent - "
                         "customer group not found in Tally",
            }).execute()
        except Exception:
            log.exception("failed to log the empty-parties diagnostic")
        return {"ok": False, "reason": "no_parties",
                "detail": "No customers found in Tally. Check the customer group name."}

    # Parties are flowing again -> clear any stale setup problem.
    _clear_setup_problem(db, biz)

    _all_clients = _fetch_all(lambda: db.table("clients")
                              .select("id, tally_ledger_name, name, whatsapp_number, language, tally_guid, archived_at")
                              .eq("business_id", biz))
    clients_by_ledger = {
        c["tally_ledger_name"]: c for c in _all_clients if c.get("tally_ledger_name")
    }
    clients_by_guid = {c["tally_guid"]: c for c in _all_clients if c.get("tally_guid")}
    clients_by_id = {c["id"]: c for c in clients_by_ledger.values()}

    # ── Auto-create parties added in Tally AFTER the one-time import ──────
    # Previously only /tally/import (one-time) created clients, so a NEW customer
    # and their bill never appeared in ASVA. Now every refresh sends the full
    # Sundry-Debtor list (payload.parties); any not already known is created here,
    # then its bills flow through the normal upsert below (and /tally/sync delivers
    # the new bill on its next tick).
    created_parties = 0
    if payload.parties:
        biz_cd = _biz_default_credit_days(db, biz)   # trade-category fallback (never null)
        new_rows = []
        for p in payload.parties:
            if not p.name:
                continue
            # Resolve by GUID first: this propagates a Tally rename onto the SAME
            # client and backfills the GUID onto legacy rows - so a renamed party
            # is NEVER re-created as a duplicate. Only genuinely new parties fall
            # through to creation.
            existing = _resolve_client(db, clients_by_ledger, clients_by_guid,
                                       p.name, p.tally_guid)
            if existing is not None:
                continue
            cd = p.credit_days if (p.credit_days and 1 <= p.credit_days <= 365) else None
            row = {
                "business_id": biz,
                "name": p.name,
                "tally_ledger_name": p.name,
                "tally_group": p.tally_group,
                "whatsapp_number": _normalize_phone(p.whatsapp_number),
                "tally_guid": (p.tally_guid or "").strip() or None,
                # A party that appeared in Tally today was not picked by the
                # owner, so it is not chased. Same reason as the import path.
                "reminders_enabled": False,
                # clients.credit_days is NOT NULL: always fall back to the shop's
                # trade-category default so a new party with no Tally credit period
                # never fails the whole insert chunk (was: omitted -> constraint
                # violation -> no new parties created for that shop).
                "credit_days": cd or biz_cd,
            }
            new_rows.append(row)
        for chunk in _chunked(new_rows, 200):
            try:
                res = db.table("clients").insert(chunk).execute()
                for c in (res.data or []):
                    if c.get("tally_ledger_name"):
                        clients_by_ledger[c["tally_ledger_name"]] = c
                        clients_by_id[c["id"]] = c
                        if c.get("tally_guid"):
                            clients_by_guid[c["tally_guid"]] = c
                        created_parties += 1
            except Exception:
                log.exception("auto-create of new Tally parties failed (business %s)", biz)
        if created_parties:
            log.info("Auto-created %d new party(ies) from Tally refresh", created_parties)

    # Refresh customer numbers from Tally before anything else (cheap, targeted).
    _sync_contacts(db, biz, payload.contacts, clients_by_ledger)

    # Built AFTER auto-create so it also sees parties just created/renamed this run.
    _resolve = _make_outstanding_resolver(clients_by_ledger, clients_by_guid, payload.parties)

    incoming = defaultdict(list)
    for b in payload.bills:
        c = _resolve(b.party_name)
        if c:
            incoming[c["id"]].append(b)

    # Ledger ClosingBalance per client_id = Tally's authoritative total owed.
    ledger_bal: dict[str, float] = {}
    for name, amt in (payload.ledger_balances or {}).items():
        c = _resolve(name)
        if c:
            ledger_bal[c["id"]] = round(float(amt or 0), 2)
    # Only trust ledger balances as the source of truth if the agent actually
    # sent them (older agents don't); otherwise fall back to bill-wise only.
    use_ledger = bool(payload.ledger_balances)

    target_ids = set(incoming.keys())
    for name in payload.all_parties:
        c = _resolve(name)
        if c:
            target_ids.add(c["id"])
    target_ids.update(ledger_bal.keys())

    # Existing open bills BEFORE upsert (for payment detection + reconcile).
    existing_bills: list = []
    for chunk in _chunked(list(target_ids), 100):
        existing_bills.extend(_fetch_all(lambda c=chunk: db.table("bills")
                              .select("id, client_id, tally_voucher_number, amount, "
                                      "invoice_date, due_date")
                              .eq("business_id", biz)
                              .in_("client_id", c)
                              .in_("status", ["pending", "partial", "overdue"])))
    old_amount = {e["tally_voucher_number"]: float(e.get("amount") or 0)
                  for e in existing_bills if e.get("tally_voucher_number")}
    # Oldest open bill we ALREADY hold per party. A lump dated at FY start makes an
    # old debt look new (a Dec-2025 due showed as "172 days" = days since 1-Apr),
    # which then drives the cadence, the chase ranking and the DSO buckets from the
    # wrong date. Keeping the oldest date we know preserves a party's TRUE age
    # across every refresh AND across an FY rollover (same business, new books).
    oldest_prior: dict = {}
    for e in existing_bills:
        _cid, _inv = e.get("client_id"), e.get("invoice_date")
        if not _cid or not _inv:
            continue
        _cur = oldest_prior.get(_cid)
        if _cur is None or str(_inv)[:10] < _cur[0]:
            oldest_prior[_cid] = (str(_inv)[:10], str(e.get("due_date") or _inv)[:10])

    # Build rows + snapshot + detect drops (payments).
    #
    # Per party the rule is: the LEDGER closing balance is the true total.
    #   - ledger says 0 (or party absent)  -> no rows; existing bills reconcile
    #     to 'paid' below (nothing owed).
    #   - bill-wise list reconciles to the ledger total (within Rs 1) -> keep the
    #     aged bills (accurate dates/overdue).
    #   - otherwise (no bill-wise data, or it doesn't add up: the ledger doesn't
    #     'maintain balances bill-by-bill', has advances, on-account receipts,
    #     etc.) -> ONE lump balance bill for the exact ledger total, due FY start.
    # This guarantees every party's dashboard total == Tally to the rupee.
    rows = []
    snap = defaultdict(set)
    seen: dict = {}
    payments: list = []              # (client_id, paid_delta, remaining)

    def _emit(cid, vnum, invoice_number, amount, inv, due, opening=None):
        rows.append({
            "business_id": biz, "client_id": cid,
            "invoice_number": (invoice_number or vnum)[:60],
            "tally_voucher_number": vnum,
            "amount": round(float(amount), 2), "paid_amount": 0.0,
            "invoice_date": inv, "due_date": due or inv,
            "status": "pending",
            # A lump IS a carried-forward balance, not a dated invoice, so it is
            # always flagged opening - which also stops a credit-terms change from
            # shifting a due date we never really knew.
            "is_opening_balance": (inv < fy) if opening is None else bool(opening),
        })
        snap[cid].add(vnum)
        prev = old_amount.get(vnum)
        na = round(float(amount), 2)
        if prev is not None and na < prev - 0.99:
            payments.append((cid, round(prev - na, 2), na))

    def _terms_due(inv: str, cid: str) -> str:
        """This party's due date for a bill Tally gave no credit period for."""
        return due_from_terms(inv, (clients_by_id.get(cid) or {}).get("credit_days"), biz_cd)

    for cid in target_ids:
        bl = incoming.get(cid, [])
        lb = ledger_bal.get(cid, 0.0)

        if use_ledger and lb <= 0:
            continue  # owes nothing per Tally's ledger -> reconcile away below

        bill_rows = []
        for b in sorted(bl, key=lambda x: ((x.bill_ref or ""), str(x.bill_date or ""), x.amount)):
            ref = (b.bill_ref or "").strip() or (b.bill_date or "x")
            base = f"TB-{cid}-{ref}"[:112]
            n = seen.get(base, 0)
            seen[base] = n + 1
            vnum = base if n == 0 else f"{base}#{n + 1}"
            inv = b.bill_date or fy
            bill_rows.append((vnum, ref[:60], round(float(b.amount), 2), inv,
                              b.due_date or _terms_due(inv, cid)))
        bill_sum = round(sum(r[2] for r in bill_rows), 2)

        reconciles = bill_rows and (not use_ledger or abs(bill_sum - lb) <= 1.0)
        if reconciles:
            for vnum, ref, amt, inv, due in bill_rows:
                _emit(cid, vnum, ref, amt, inv, due)
        elif use_ledger:
            # Lump the exact ledger total so the party's dashboard matches Tally.
            # DATE IT HONESTLY. Dating every lump at FY start understated the age of
            # real debt (a Dec-2025 bill read as "172 days" = days since 1-Apr) and
            # fed the cadence, chase ranking and DSO the wrong date. Use the oldest
            # date we genuinely know: this party's own bill-wise rows first (we have
            # their dates even when the amounts do not reconcile), then the oldest
            # open bill we already hold (this is what carries true age through an FY
            # rollover), and only then fall back to FY start.
            l_inv, l_due = _lump_dates(bill_rows, oldest_prior.get(cid), fy)
            _emit(cid, f"LB-{cid}", "Balance", lb, l_inv, l_due, opening=True)
        # else: old agent + no bill-wise data -> nothing to write for this party

    errors: list = []
    upserted = 0
    for chunk in _chunked(rows, 200):
        try:
            db.table("bills").upsert(chunk, on_conflict="business_id,tally_voucher_number").execute()
            upserted += len(chunk)
        except Exception as e:
            errors.append(f"upsert {len(chunk)} bills failed: {e}")

    # Reconcile: bills Tally no longer lists (paid off / old lumps) -> paid.
    stale = [e["id"] for e in existing_bills
             if e.get("tally_voucher_number") not in snap.get(e["client_id"], set())]
    marked_paid = 0
    # Partial-fetch safety: if the agent's party list came back far shorter than the
    # shop's known client base, the masters/bills fetch was PARTIAL (a Tally HTTP
    # hiccup / an aborted big export). Marking every unreported bill 'paid' would
    # then wrongly wipe real debts, so skip the mass mark-paid this cycle (the
    # amounts we DID receive are still upserted above). The next clean refresh
    # reconciles correctly. Mirrors the reconcile/archive 50% guard.
    reported_parties = len(payload.all_parties or [])
    known_clients = len([c for c in _all_clients
                         if c.get("tally_ledger_name") and not c.get("archived_at")])
    fetch_complete = (not use_ledger) or known_clients == 0 \
        or reported_parties >= 0.5 * known_clients
    if not fetch_complete:
        msg = (f"skipped mark-paid: only {reported_parties} parties reported vs "
               f"{known_clients} known active - looks like a partial Tally fetch")
        errors.append(msg)
        log.warning("outstandings partial-fetch guard tripped for business %s: %s", biz, msg)
    else:
        for idchunk in _chunked(stale, 200):
            try:
                db.table("bills").update({"status": "paid"}).in_("id", idchunk).execute()
                marked_paid += len(idchunk)
            except Exception as e:
                errors.append(f"mark-paid {len(idchunk)} failed: {e}")

    # Payments detected via Tally update the ledger SILENTLY. We deliberately do
    # NOT message the customer "received Rs X" - that fired on every refresh a
    # balance moved and felt like spam ("paid Rs 500" to everyone, repeatedly).
    # The owner records the receipt in Tally; the dashboard reflects it. The only
    # payment-related customer message is the "Thank you" reply when THEY send PAID.
    confirmations = 0

    # Stamp the sync so the dashboard's "last synced" is fresh every cycle (the
    # /sync endpoint only logs when there are vouchers; this runs every refresh).
    try:
        db.table("tally_syncs").insert({
            "business_id": biz, "sync_type": "poll",
            "records_synced": upserted, "success": len(errors) == 0,
            "error": "; ".join(errors)[:2000] if errors else None,
        }).execute()
    except Exception as e:
        log.error("Failed to log outstandings sync: %s", e)

    # Reconcile (explicit, confirmed action): archive parties deleted in Tally.
    # Runs on the SAME full-party push, only when the owner asked for a clean-up.
    archived_parties = 0
    if payload.reconcile:
        try:
            archived_parties = _run_reconcile(db, biz, _all_clients,
                                              payload.all_parties, payload.parties)
        except Exception:
            log.exception("reconcile failed for %s (data untouched)", biz)

    # Clear the pending manual "Reload data" / "Clean up" requests now that fresh
    # data is in.
    try:
        clear = {"refresh_requested_at": None}
        if payload.reconcile:
            clear["reconcile_requested_at"] = None
        db.table("businesses").update(clear).eq("id", biz).execute()
    except Exception:
        pass  # column may not exist yet (migration not applied) - non-fatal

    return {
        "parties": len(target_ids),
        "archived_parties": archived_parties,
        "new_parties": created_parties,
        "bills_upserted": upserted,
        "bills_marked_paid": marked_paid,
        "payments_detected": len(payments),
        "confirmations_sent": confirmations,
        "errors": errors,
    }
