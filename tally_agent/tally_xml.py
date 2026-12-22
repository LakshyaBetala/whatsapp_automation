"""Tally XML queries and parsers - no TDL files required.

Everything works over plain HTTP against a stock TallyPrime acting as
server (F1 > Settings > Connectivity). Verified live against
TallyPrime with multiple companies loaded:

  - Collections are scoped per company via SVCURRENTCOMPANY (mandatory
    when >1 company is open - otherwise Tally answers for whichever
    company happens to be active).
  - Ledger ClosingBalance sign: NEGATIVE = customer owes (debit).
  - Voucher collections IGNORE SVFROMDATE/SVTODATE over HTTP and return
    the company's active financial year. Sync therefore sends the whole
    FY and relies on backend idempotency (sales dedup by voucher number,
    receipts dedup by the tally_receipts table).
  - Sales voucher Amount is negative, Receipt positive - use abs().
  - Responses arrive in UTF-16 (BOM) or UTF-8 depending on query type.
"""
import xml.etree.ElementTree as ET
import re
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional, Set
from xml.sax.saxutils import escape


# ── Decoding / cleanup ────────────────────────────────────────────────

def sanitize_xml(raw_bytes: bytes) -> str:
    """Safely decode and sanitize Tally XML.

    Tally mixes encodings per query type: UTF-16 (with BOM) for some
    reports, UTF-8/ASCII for collection exports. Decoding UTF-8 bytes as
    UTF-16 "succeeds" with garbage, so the BOM / leading '<' must decide.
    """
    if raw_bytes[:2] in (b'\xff\xfe', b'\xfe\xff'):
        text = raw_bytes.decode('utf-16', errors='ignore')
    elif raw_bytes[:3] == b'\xef\xbb\xbf':
        text = raw_bytes.decode('utf-8-sig', errors='ignore')
    elif raw_bytes[:1] == b'<' or raw_bytes[:64].lstrip()[:1] == b'<':
        # Plain XML with no BOM - UTF-8 first, cp1252 fallback
        try:
            text = raw_bytes.decode('utf-8')
        except UnicodeDecodeError:
            text = raw_bytes.decode('windows-1252', errors='ignore')
    else:
        for encoding in ('utf-16', 'utf-8', 'windows-1252'):
            try:
                text = raw_bytes.decode(encoding)
                break
            except Exception:
                continue
        else:
            text = raw_bytes.decode('utf-8', errors='ignore')

    # Drop anything before the first '<' (stray BOM remnants / whitespace)
    lt = text.find('<')
    if lt > 0:
        text = text[lt:]

    text = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', text)
    text = re.sub(r'&#x[0-9A-Fa-f]+;', '', text)
    text = re.sub(r'&#\d+;', '', text)
    return text


def parse_tally_date(date_str: str) -> Optional[str]:
    """'YYYYMMDD' -> 'YYYY-MM-DD' (Tally's voucher DATE format)."""
    if not date_str or len(date_str) != 8:
        return None
    try:
        dt = datetime.strptime(date_str, '%Y%m%d')
        return dt.strftime('%Y-%m-%d')
    except ValueError:
        return None


def _to_float(raw: Optional[str]) -> float:
    try:
        return float((raw or '0').replace(',', '').strip() or 0)
    except ValueError:
        return 0.0


# Inventory entries write the quantity and the rate with the unit attached:
# ACTUALQTY '16 ptks', RATE '351.00/ptks'. Verified live against RISHAB TRADING
# COMPANY - the same shop writes PCS, NOS, ptks and roll for similar goods, so
# the unit is kept as the shop typed it and never normalised here.
_QTY_UNIT = re.compile(r'^\s*(-?[\d,]*\.?\d+)\s*(.*)$')


def parse_qty(raw: Optional[str]) -> tuple:
    """'16 ptks' -> (16.0, 'ptks'). (None, None) when there is no number."""
    m = _QTY_UNIT.match(raw or '')
    if not m:
        return None, None
    try:
        qty = float(m.group(1).replace(',', ''))
    except ValueError:
        return None, None
    unit = m.group(2).strip() or None
    return qty, (unit[:20] if unit else None)


def parse_rate(raw: Optional[str]) -> Optional[float]:
    """'351.00/ptks' -> 351.0. None when Tally left the rate empty."""
    head = (raw or '').split('/')[0].replace(',', '').strip()
    if not head:
        return None
    try:
        return float(head)
    except ValueError:
        return None


# ── Phone extraction ──────────────────────────────────────────────────

def extract_indian_mobile(text: Optional[str]) -> Optional[str]:
    """Pull the first Indian mobile number out of free text.

    Handles '98765 43210', '+91-9876543210', '09876543210', numbers buried
    in an address line, etc. Returns normalised '91XXXXXXXXXX' or None.
    Mobile numbers start 6-9; 6-digit pincodes and house numbers don't match.
    """
    if not text:
        return None
    cleaned = re.sub(r'[\s\-\(\)\.\/]', '', text)
    # Leftmost match = the FIRST number in reading order. We deliberately do NOT
    # require a non-digit boundary after it: when two numbers are typed back to
    # back (e.g. "9876543210/9123456789") that boundary rule would skip to the
    # LAST one - we want the first.
    m = re.search(r'(?:\+?91|0)?([6-9]\d{9})', cleaned)
    if not m:
        return None
    return '91' + m.group(1)


def parse_credit_days(raw: Optional[str]) -> Optional[int]:
    """'45 Days' / '45' -> 45. Tolerates junk ('13-Jan-2021' etc.) -> None."""
    if not raw:
        return None
    m = re.fullmatch(r'\s*(\d{1,3})\s*(?:Days?)?\s*', raw, re.IGNORECASE)
    if not m:
        return None
    days = int(m.group(1))
    return days if 0 < days <= 365 else None


def _alias_texts(ledger: ET.Element):
    """Alias / mailing-name strings for a ledger. A ledger's aliases are the
    extra <NAME> entries under <LANGUAGENAME.LIST> (the first NAME is the primary
    name). Many shops type the customer's mobile as the alias instead of in the
    contact field, so we must look here too. Also covers MAILINGNAME and any
    tag literally containing 'ALIAS'."""
    for lang in ledger.iter('LANGUAGENAME.LIST'):
        for nm in lang.iter('NAME'):
            if nm.text:
                yield nm.text
    for el in ledger.iter('MAILINGNAME'):
        if el.text:
            yield el.text
    for el in ledger.iter():
        if 'ALIAS' in el.tag.upper() and el.text:
            yield el.text


def _phone_from_ledger(ledger: ET.Element) -> Optional[str]:
    """Best number for a LEDGER element, in the priority the shop expects:
      1. the WhatsApp number field (LedgerWhatsApp) - if the owner set one, that
         is deliberately the number to message,
      2. the primary Mobile field (LedgerMobile),
      3. other dedicated contact fields (Phone / Contact),
      4. the ledger ALIAS / mailing name (some shops type the number there),
      5. the address lines (first number wins),
      6. otherwise no number.
    Covers every place a shop might have typed the customer's number."""
    # 1. dedicated WhatsApp field, then 2. mobile, then 3. phone/contact/fax.
    # LedgerFax is included because a real mobile is sometimes typed into the fax
    # slot (verified on a live shop: the party's only 10-digit mobile sat in
    # LedgerFax while LedgerMobile held a truncated 9-digit typo). extract_indian_mobile
    # still only accepts a genuine 6-9 mobile, so a real fax/landline is ignored.
    for tag in ('LEDGERWHATSAPP', 'LEDGERMOBILE', 'LEDGERPHONE', 'LEDGERCONTACT', 'LEDGERFAX'):
        phone = extract_indian_mobile(ledger.findtext(tag, ''))
        if phone:
            return phone
    # 4. alias / mailing name
    for txt in _alias_texts(ledger):
        phone = extract_indian_mobile(txt)
        if phone:
            return phone
    # 5. address lines - first number in reading order
    for addr in ledger.iter('ADDRESS'):
        phone = extract_indian_mobile(addr.text or '')
        if phone:
            return phone
    return None


_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")


def _email_from_ledger(ledger: ET.Element) -> Optional[str]:
    """The party's e-mail from the ledger's E-Mail field (Tally tag EMAIL).
    Shops sometimes type two, split by comma or semicolon - the first valid one wins."""
    m = _EMAIL_RE.search(ledger.findtext('EMAIL', '') or '')
    return m.group(0).lower() if m else None


# ── Query builders (inline TDL collections - no .tdl files needed) ────

def _collection_query(objtype: str, methods: List[str], company: str = "") -> str:
    sv_company = f'<SVCURRENTCOMPANY>{escape(company)}</SVCURRENTCOMPANY>' if company else ''
    native = ''.join(f'<NATIVEMETHOD>{m}</NATIVEMETHOD>' for m in methods)
    return f'''<ENVELOPE>
    <HEADER>
      <VERSION>1</VERSION>
      <TALLYREQUEST>Export</TALLYREQUEST>
      <TYPE>COLLECTION</TYPE>
      <ID>SaaS{objtype}s</ID>
    </HEADER>
    <BODY>
      <DESC>
        <STATICVARIABLES>
          <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
          {sv_company}
        </STATICVARIABLES>
        <TDL>
          <TDLMESSAGE>
            <COLLECTION NAME="SaaS{objtype}s" ISMODIFY="No">
              <TYPE>{objtype}</TYPE>
              {native}
            </COLLECTION>
          </TDLMESSAGE>
        </TDL>
      </DESC>
    </BODY>
  </ENVELOPE>'''


def build_groups_query(company: str = "") -> str:
    """All account groups (name + parent + reserved name).

    Used to find every subgroup under Sundry Debtors (shops group customers by
    street/route). RESERVEDNAME is fetched because Tally lets a shop RENAME a
    reserved primary group: a company whose debtors sit under "Party A/c" or
    "Debtors" still carries RESERVEDNAME "Sundry Debtors", so matching on the
    reserved name finds the real root where matching the display name cannot.
    (A shop with a renamed group otherwise reported ZERO debtors forever while
    every sync looked successful.)"""
    return _collection_query('Group', ['Name', 'Parent', 'ReservedName'], company)


_MASTERS_FIELDS = [
    'Name', 'Parent', 'OpeningBalance', 'ClosingBalance',
    'LedgerWhatsApp', 'LedgerMobile', 'LedgerPhone', 'LedgerContact', 'LedgerFax', 'Address',
    'BillCreditPeriod', 'GUID', 'Email',
]


def build_masters_query(company: str = "") -> str:
    """All ledgers with balances + contact + credit-period fields in one shot.

    GUID is Tally's own stable per-ledger id: it never changes when the shop
    renames the party or edits their number, so ASVA matches on it to update the
    SAME customer instead of creating a duplicate (the 'Thilak vs Thialk' bug).

    Note: this fetches EVERY ledger (debtors, creditors, cash, tax, expenses...).
    On a big company that full export is what trips TallyPrime's Memory Access
    Violation and closes Tally. build_masters_query_for_groups (below) scopes the
    export to the debtor groups only, in small batches, to avoid that - the agent
    uses the chunked path and falls back to this single query if it yields nothing.
    """
    return _collection_query('Ledger', _MASTERS_FIELDS, company)


def build_masters_query_for_groups(groups, company: str = "") -> str:
    """Masters query scoped to ledgers whose PARENT is one of `groups` (a batch of
    Sundry Debtors subgroups). Same fields as build_masters_query, but a much
    smaller result set - fetching debtors group-batch by group-batch keeps every
    response tiny so a large shop never hits Tally's Memory Access Violation.
    Returns the same LEDGER shape parse_masters expects."""
    sv_company = f'<SVCURRENTCOMPANY>{escape(company)}</SVCURRENTCOMPANY>' if company else ''
    native = ''.join(f'<NATIVEMETHOD>{m}</NATIVEMETHOD>' for m in _MASTERS_FIELDS)
    cond = ' OR '.join(f'$Parent = "{escape(g)}"' for g in groups) or '$$IsEmpty:$Name'
    return f'''<ENVELOPE>
    <HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>COLLECTION</TYPE><ID>SaaSLedgers</ID></HEADER>
    <BODY><DESC>
      <STATICVARIABLES><SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>{sv_company}</STATICVARIABLES>
      <TDL><TDLMESSAGE>
        <COLLECTION NAME="SaaSLedgers" ISMODIFY="No"><TYPE>Ledger</TYPE>{native}<FILTER>GrpFilter</FILTER></COLLECTION>
        <SYSTEM TYPE="Formula" NAME="GrpFilter">{cond}</SYSTEM>
      </TDLMESSAGE></TDL>
    </DESC></BODY>
  </ENVELOPE>'''


def merge_ledger_collections(xml_parts: List[str]) -> str:
    """Merge several COLLECTION responses' <LEDGER>..</LEDGER> blocks into one
    envelope that parse_masters can consume unchanged. Used to reassemble the
    group-batched masters fetch into a single masters document."""
    blocks: List[str] = []
    for x in (xml_parts or []):
        blocks.extend(re.findall(r'<LEDGER[ >].*?</LEDGER>', x or '', re.S))
    return ('<ENVELOPE><BODY><DATA><COLLECTION>'
            + ''.join(blocks) + '</COLLECTION></DATA></BODY></ENVELOPE>')


def build_vouchers_query(company: str = "") -> str:
    """All vouchers of the CURRENT-DATE window (collection queries ignore
    date filters). Kept for diagnostics - sync uses the Voucher Register."""
    return _collection_query('Voucher', [
        'Date', 'VoucherTypeName', 'VoucherNumber', 'PartyLedgerName', 'Amount',
    ], company)


def build_voucher_register_query(company: str, from_date: str, to_date: str) -> str:
    """Voucher Register report WITH working date filters.

    Unlike collections and Day Book, this report honours SVFROMDATE/
    SVTODATE (the TYPE="Date" attribute matters) - verified against
    archived-FY companies whose books are far from today's date.
    Dates are 'YYYYMMDD'.
    """
    sv_company = f'<SVCURRENTCOMPANY>{escape(company)}</SVCURRENTCOMPANY>' if company else ''
    return f'''<ENVELOPE>
    <HEADER>
      <VERSION>1</VERSION>
      <TALLYREQUEST>EXPORT</TALLYREQUEST>
      <TYPE>DATA</TYPE>
      <ID>Voucher Register</ID>
    </HEADER>
    <BODY>
      <DESC>
        <STATICVARIABLES>
          <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
          {sv_company}
          <SVFROMDATE TYPE="Date">{from_date}</SVFROMDATE>
          <SVTODATE TYPE="Date">{to_date}</SVTODATE>
        </STATICVARIABLES>
      </DESC>
    </BODY>
  </ENVELOPE>'''


# ── Receipt WRITE (payment entry) - Import Data ───────────────────────
# Verified against RISHAB TRADING COMPANY's own receipts: the party ledger is
# CREDITED (ISDEEMEDPOSITIVE=No, positive amount) with BILLALLOCATIONS of
# BILLTYPE="Agst Ref" against specific bill numbers, and a Cash/Bank ledger is
# DEBITED (ISDEEMEDPOSITIVE=Yes, negative amount). This builder produces exactly
# that shape - one receipt for one party, allocated across its open bills.

def allocate_fifo(open_bills: List[Dict[str, Any]], amount) -> tuple:
    """Split `amount` across `open_bills` (oldest first), filling each up to its
    outstanding before moving on. Mirrors the backend's allocator exactly so the
    popup preview and the posted voucher agree.

    open_bills: [{"ref", "outstanding"}, ...] oldest first. Returns
    (allocations, on_account) where allocations = [(ref, Decimal amount)] and
    on_account = leftover (an advance) when the payment exceeds total owed.
    """
    from decimal import Decimal, ROUND_HALF_UP
    def _money(x):
        try:
            return Decimal(str(x if x is not None else 0)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP)
        except Exception:
            return Decimal("0.00")
    remaining = _money(amount)
    allocs = []
    for b in open_bills:
        if remaining <= 0:
            break
        out = _money(b.get("outstanding"))
        if out <= 0:
            continue
        take = min(remaining, out)
        if take <= 0:
            continue
        allocs.append((str(b.get("ref") or ""), take))
        remaining -= take
    return allocs, remaining


def parse_import_voucher_id(response_text: str) -> Optional[str]:
    """The created voucher's id from a Tally import RESPONSE (LASTVCHID), so a
    wrong entry can be located and reverted. None when Tally didn't return one."""
    m = re.search(r'<LASTVCHID>\s*(\d+)\s*</LASTVCHID>', response_text or "", re.IGNORECASE)
    return m.group(1) if m and m.group(1) != "0" else None


def build_receipt_import(company: str, party_ledger: str, deposit_ledger: str,
                         date_yyyymmdd: str, allocations: List[tuple],
                         narration: str = "Payment received (entered by ASVA)",
                         on_account=0) -> str:
    """Build a Tally 'Import Data' envelope that CREATES a Receipt voucher.

    allocations: list of (bill_ref, amount) - the open bills this payment clears,
    oldest first (FIFO). Amounts in rupees. Non-positive lines are dropped. The
    voucher credits `party_ledger` against those bills (and, when the payment
    exceeds the open bills, an 'On Acc' advance line for the surplus) and debits
    `deposit_ledger` (CASH or a bank) for the full total. Returns the XML string;
    POSTing it is the caller's job (so a dry-run can inspect it without touching
    Tally). A pure advance (no open bills) posts a single On Acc line.
    """
    from decimal import Decimal
    allocs = [(str(ref), Decimal(str(amt))) for ref, amt in allocations
              if Decimal(str(amt)) > 0]
    adv = Decimal(str(on_account or 0))
    if not allocs and adv <= 0:
        raise ValueError("receipt needs at least one positive allocation or advance")
    total = sum((a for _, a in allocs), Decimal(0)) + (adv if adv > 0 else Decimal(0))
    party_bills = ''.join(
        f'<BILLALLOCATIONS.LIST>'
        f'<NAME>{escape(ref)}</NAME>'
        f'<BILLTYPE>Agst Ref</BILLTYPE>'
        f'<AMOUNT>{a:.2f}</AMOUNT>'
        f'</BILLALLOCATIONS.LIST>'
        for ref, a in allocs)
    if adv > 0:
        # Surplus over the open bills: book it as an on-account advance so the
        # receipt total always equals the money actually received.
        party_bills += (
            f'<BILLALLOCATIONS.LIST>'
            f'<NAME>Advance</NAME>'
            f'<BILLTYPE>On Acc</BILLTYPE>'
            f'<AMOUNT>{adv:.2f}</AMOUNT>'
            f'</BILLALLOCATIONS.LIST>')
    sv_company = f'<SVCURRENTCOMPANY>{escape(company)}</SVCURRENTCOMPANY>' if company else ''
    return f'''<ENVELOPE>
  <HEADER><TALLYREQUEST>Import Data</TALLYREQUEST></HEADER>
  <BODY>
    <IMPORTDATA>
      <REQUESTDESC>
        <REPORTNAME>Vouchers</REPORTNAME>
        <STATICVARIABLES>
          <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
          {sv_company}
        </STATICVARIABLES>
      </REQUESTDESC>
      <REQUESTDATA>
        <TALLYMESSAGE xmlns:UDF="TallyUDF">
          <VOUCHER VCHTYPE="Receipt" ACTION="Create" OBJVIEW="Accounting Voucher View">
            <DATE>{date_yyyymmdd}</DATE>
            <EFFECTIVEDATE>{date_yyyymmdd}</EFFECTIVEDATE>
            <VOUCHERTYPENAME>Receipt</VOUCHERTYPENAME>
            <PARTYLEDGERNAME>{escape(party_ledger)}</PARTYLEDGERNAME>
            <NARRATION>{escape(narration)}</NARRATION>
            <ALLLEDGERENTRIES.LIST>
              <LEDGERNAME>{escape(party_ledger)}</LEDGERNAME>
              <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>
              <AMOUNT>{total:.2f}</AMOUNT>
              {party_bills}
            </ALLLEDGERENTRIES.LIST>
            <ALLLEDGERENTRIES.LIST>
              <LEDGERNAME>{escape(deposit_ledger)}</LEDGERNAME>
              <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>
              <AMOUNT>-{total:.2f}</AMOUNT>
            </ALLLEDGERENTRIES.LIST>
          </VOUCHER>
        </TALLYMESSAGE>
      </REQUESTDATA>
    </IMPORTDATA>
  </BODY>
</ENVELOPE>'''


def build_bills_query(company: str = "") -> str:
    """All outstanding bills (bill-wise). Each BILL carries NAME (the Agst Ref),
    PARENT (the party ledger), BILLDATE, and CLOSINGBALANCE (NEGATIVE = still
    owed) - verified live against RISHAB's books."""
    return _collection_query('Bills', ['Name', 'BillDate', 'ClosingBalance', 'Parent'], company)


def parse_party_open_bills(bills_xml: str, party_ledger: str) -> List[Dict[str, Any]]:
    """A party's OPEN bills (still owed), oldest first, from a Bills response.

    A bill belongs to a party via <PARENT>; it is open when CLOSINGBALANCE < 0
    (negative = owed, same sign convention as ledgers). Returns
    [{"ref", "date" (YYYY-MM-DD), "outstanding" (positive float)}] so a receipt
    can be allocated FIFO with the exact Agst Ref names Tally expects.
    """
    try:
        root = ET.fromstring(bills_xml)
    except ET.ParseError:
        return []
    target = (party_ledger or '').strip()
    out = []
    for b in root.iter('BILL'):
        if (b.findtext('PARENT') or '').strip() != target:
            continue
        closing = _to_float(b.findtext('CLOSINGBALANCE'))
        if closing >= 0:                      # 0 or positive = settled / advance
            continue
        raw_date = (b.findtext('BILLDATE') or '').strip()
        out.append({
            'ref': (b.get('NAME') or b.findtext('NAME') or '').strip(),
            'date': parse_tally_date(raw_date) or raw_date,
            'outstanding': round(-closing, 2),   # flip sign: owed -> positive
        })
    out.sort(key=lambda x: x['date'] or '')      # oldest first (FIFO)
    return out


def build_bills_query(company: str = "") -> str:
    """Outstanding bills (Bills Receivable) with party + date + balance. Gives the
    EXACT Agst Ref bill numbers Tally expects, so a receipt allocates against real
    references (not ASVA's guess). A bill's ClosingBalance is negative when the
    customer still owes it."""
    return _collection_query('Bills', ['BillDate', 'ClosingBalance', 'Parent'], company)


def parse_party_open_bills(bills_xml: str, party_ledger: str) -> List[Dict[str, Any]]:
    """From a Bills collection response, the OPEN (still-owed) bills of one party,
    oldest first. Only negative-closing bills (customer owes) of the exact party
    are returned, with the sign flipped to a positive 'outstanding'. Used to drive
    FIFO receipt allocation against Tally's own bill references."""
    try:
        root = ET.fromstring(bills_xml)
    except ET.ParseError:
        return []
    target = (party_ledger or '').strip().upper()
    out: List[Dict[str, Any]] = []
    for bill in root.iter('BILL'):
        if (bill.findtext('PARENT') or '').strip().upper() != target:
            continue
        closing = _to_float(bill.findtext('CLOSINGBALANCE'))
        if closing >= 0:                       # >=0 means nothing owed on this bill
            continue
        ref = (bill.get('NAME') or bill.findtext('NAME') or '').strip()
        if not ref:
            continue
        out.append({
            'ref': ref,
            'date': parse_tally_date((bill.findtext('BILLDATE') or '').strip()),
            'outstanding': abs(closing),
        })
    out.sort(key=lambda b: b['date'] or '')     # oldest first (FIFO)
    return out


def parse_cash_bank_ledgers(masters_xml: str) -> List[str]:
    """From a masters (Ledger collection) response, the deposit accounts a
    receipt may debit: every ledger under Cash-in-Hand or Bank Accounts. CASH-type
    first, then banks alphabetically. This is per-shop (never hardcoded), so each
    owner's popup shows their own accounts."""
    try:
        root = ET.fromstring(masters_xml)
    except ET.ParseError:
        return []
    cash, banks = [], []
    for led in root.iter('LEDGER'):
        name = (led.get('NAME') or led.findtext('NAME') or '').strip()
        parent = (led.findtext('PARENT') or '').upper()
        if not name:
            continue
        if 'CASH' in parent:
            cash.append(name)
        elif 'BANK' in parent:
            banks.append(name)
    # de-dup keeping order, CASH group first then sorted banks
    seen = set()
    out = []
    for n in cash + sorted(banks):
        if n not in seen:
            seen.add(n); out.append(n)
    return out


# ── Order Desk: stock items in, Sales Orders out ─────────────────────────
# NOT YET VERIFIED against a live Tally (unlike everything above). The field
# names follow Tally's documented stock-item and voucher structure; check them
# with one real company before switching Sales Order writing on for a shop
# (docs/PLAN-2026-11-21-order-desk.md, "the spike").

def build_stock_items_query(company: str = "") -> str:
    """Every stock item: name, base unit, closing quantity and standard selling
    price. Prices by price level are not read yet; the owner sees the standard
    price and can change it on the order card."""
    return _collection_query(
        'StockItem', ['Name', 'Parent', 'BaseUnits', 'ClosingBalance', 'StandardPriceList'],
        company)


def _first_number(raw: Optional[str]) -> Optional[float]:
    m = re.search(r'-?\d[\d,]*(?:\.\d+)?', raw or '')
    return float(m.group(0).replace(',', '')) if m else None


def parse_stock_items(xml_text: str) -> List[Dict[str, Any]]:
    """[{name, unit, stock, rate}] from the stock-item collection. Closing
    balance arrives as text like ' 140 box'; the rate as '1850.00/box'. The last
    standard price in the list is the newest one."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    out: List[Dict[str, Any]] = []
    for it in root.iter('STOCKITEM'):
        name = _elem_name(it)
        if not name:
            continue
        rate = None
        for pl in it.iter('STANDARDPRICELIST.LIST'):
            r = _first_number(pl.findtext('RATE'))
            if r is not None:
                rate = abs(r)
        out.append({
            'name': name,
            'unit': (it.findtext('BASEUNITS', '') or '').strip() or None,
            'stock': _first_number(it.findtext('CLOSINGBALANCE')),
            'rate': rate,
            # The stock group, usually the brand ("Tie Closure", "Himlite").
            # Discounts are agreed per customer per group: measured on the test
            # shop, 61 of 68 customer+group pairs carried one fixed discount.
            'group': ((it.findtext('PARENT', '') or '').strip()[:120] or None),
        })
    return out


_MONTHS = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')


def _tally_day(yyyymmdd: str) -> str:
    """'20261128' -> '28-Nov-2026', the form Tally writes order due dates in.
    English month names always: strftime('%b') follows the PC's locale, and a
    shop PC set to Hindi or Tamil would write a month Tally cannot read."""
    d = datetime.strptime(yyyymmdd, '%Y%m%d')
    return f"{d.day:02d}-{_MONTHS[d.month - 1]}-{d.year}"


def _money(x):
    from decimal import Decimal, ROUND_HALF_UP
    return Decimal(str(x)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def _inventory_entries(lines, sales_ledger: str, godown: str,
                       order_no: Optional[str] = None, due: Optional[str] = None) -> tuple:
    """The item lines of a Sales Order or Sales Invoice: (xml list, total).
    amount = qty x list rate x (1 - discount/100), rounded once, as Tally does.
    order_no/due given = an order line (ORDERNO + ORDERDUEDATE, which a Sales
    Order cannot do without); left out = an invoice line."""
    from decimal import Decimal
    entries, total = [], Decimal(0)
    for ln in lines:
        qty = Decimal(str(ln['qty']))
        if qty <= 0 or not ln.get('item_name'):
            raise ValueError('every line needs an item and a quantity above 0')
        rate = _money(ln['rate'])
        disc = Decimal(str(ln.get('discount') or 0))
        if not Decimal(0) <= disc <= Decimal(100):
            raise ValueError('a discount must be between 0 and 100')
        amt = _money(qty * rate * (Decimal(100) - disc) / Decimal(100))
        total += amt
        unit = escape(str(ln.get('unit') or '').strip())
        q = f"{qty.normalize():f} {unit}".strip()
        r = f"{rate}/{unit}" if unit else f"{rate}"
        d = f'<DISCOUNT>{disc.normalize():f}</DISCOUNT>' if disc else ''
        order = (f'<ORDERNO>{escape(order_no)}</ORDERNO>'
                 f'<ORDERDUEDATE P="{due}">{due}</ORDERDUEDATE>') if due else ''
        entries.append(
            f'<ALLINVENTORYENTRIES.LIST>'
            f'<STOCKITEMNAME>{escape(ln["item_name"])}</STOCKITEMNAME>'
            f'<ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>'
            f'<RATE>{r}</RATE>{d}<AMOUNT>{amt}</AMOUNT>'
            f'<ACTUALQTY>{q}</ACTUALQTY><BILLEDQTY>{q}</BILLEDQTY>'
            f'<BATCHALLOCATIONS.LIST><GODOWNNAME>{escape(godown)}</GODOWNNAME>'
            f'{order}<AMOUNT>{amt}</AMOUNT>'
            f'<ACTUALQTY>{q}</ACTUALQTY><BILLEDQTY>{q}</BILLEDQTY></BATCHALLOCATIONS.LIST>'
            f'<ACCOUNTINGALLOCATIONS.LIST><LEDGERNAME>{escape(sales_ledger)}</LEDGERNAME>'
            f'<ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE><AMOUNT>{amt}</AMOUNT>'
            f'</ACCOUNTINGALLOCATIONS.LIST>'
            f'</ALLINVENTORYENTRIES.LIST>')
    if not entries:
        raise ValueError('an order needs at least one line')
    return entries, total


def build_sales_order_import(company: str, party_ledger: str, date_yyyymmdd: str,
                             lines: List[Dict[str, Any]], sales_ledger: str = 'Sales',
                             order_no: str = '', godown: str = 'Main Location',
                             narration: str = 'Order taken on WhatsApp (entered by ASVA)',
                             due_yyyymmdd: str = '') -> str:
    """An 'Import Data' envelope that CREATES a Sales Order voucher.

    lines: [{item_name, qty, unit, rate, discount?}] - unit must be the item's
    base unit in Tally; rate is the list rate and discount the customer's % off
    it, as on the shop's own invoices: amount = qty x rate x (1 - discount/100).
    The party is debited the total; each line credits `sales_ledger`.
    'Main Location' is the godown every Tally company starts with.

    Every line carries an ORDERDUEDATE (default: the order date). Without it
    TallyPrime refuses the whole order with one bare EXCEPTION and no message:
    found by posting to the test shop on 2026-11-28, where an order without it
    was refused and the same order with it was accepted, stored with the list
    rate, the 50% discount and the discounted amount, and then deleted."""
    from decimal import Decimal, ROUND_HALF_UP
    due = escape(_tally_day(due_yyyymmdd or date_yyyymmdd))

    entries, total = _inventory_entries(lines, sales_ledger, godown, order_no, due)
    sv_company = f'<SVCURRENTCOMPANY>{escape(company)}</SVCURRENTCOMPANY>' if company else ''
    return f'''<ENVELOPE>
  <HEADER><TALLYREQUEST>Import Data</TALLYREQUEST></HEADER>
  <BODY>
    <IMPORTDATA>
      <REQUESTDESC>
        <REPORTNAME>Vouchers</REPORTNAME>
        <STATICVARIABLES>
          <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
          {sv_company}
        </STATICVARIABLES>
      </REQUESTDESC>
      <REQUESTDATA>
        <TALLYMESSAGE xmlns:UDF="TallyUDF">
          <VOUCHER VCHTYPE="Sales Order" ACTION="Create" OBJVIEW="Invoice Voucher View">
            <DATE>{date_yyyymmdd}</DATE>
            <EFFECTIVEDATE>{date_yyyymmdd}</EFFECTIVEDATE>
            <VOUCHERTYPENAME>Sales Order</VOUCHERTYPENAME>
            <REFERENCE>{escape(order_no)}</REFERENCE>
            <PARTYLEDGERNAME>{escape(party_ledger)}</PARTYLEDGERNAME>
            <PERSISTEDVIEW>Invoice Voucher View</PERSISTEDVIEW>
            <ISINVOICE>Yes</ISINVOICE>
            <NARRATION>{escape(narration)}</NARRATION>
            <LEDGERENTRIES.LIST>
              <LEDGERNAME>{escape(party_ledger)}</LEDGERNAME>
              <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>
              <AMOUNT>-{total}</AMOUNT>
            </LEDGERENTRIES.LIST>
            {''.join(entries)}
          </VOUCHER>
        </TALLYMESSAGE>
      </REQUESTDATA>
    </IMPORTDATA>
  </BODY>
</ENVELOPE>'''


def _ledger_entry(name: str, amount) -> str:
    """One ledger line on a sales voucher. A positive amount is added to the
    bill (a credit: GST, coolie, rounding up); a negative one is taken off
    (rounding down), which Tally writes as a debit."""
    amt = _money(amount)
    debit = amt < 0
    return (f'<LEDGERENTRIES.LIST><LEDGERNAME>{escape(str(name))}</LEDGERNAME>'
            f'<ISDEEMEDPOSITIVE>{"Yes" if debit else "No"}</ISDEEMEDPOSITIVE>'
            f'<AMOUNT>{amt}</AMOUNT></LEDGERENTRIES.LIST>')


def build_sales_invoice_import(company: str, party_ledger: str, date_yyyymmdd: str,
                               lines: List[Dict[str, Any]], bill: Dict[str, Any],
                               sales_ledger: str = 'Sales', godown: str = 'Main Location',
                               reference: str = '', voucher_type: str = 'Sales',
                               optional: bool = True,
                               narration: str = 'Bill made on the phone (entered by ASVA)') -> str:
    """An 'Import Data' envelope that CREATES a Sales Invoice: a bill made on the
    phone, carrying exactly the bill the owner approved there (`bill`, frozen
    on the order: taxes, charges, rounding, total).

    The item lines are built the same way as a Sales Order's; the bill's ledger
    lines are added as they are. If the two do not add up to the approved total
    to the paisa, nothing is written (ValueError): Tally refuses a voucher that
    does not balance with one bare exception, and a bill that differs from the
    one on the owner's screen must never reach his books.

    optional=True writes it as an Optional voucher: visible in Tally, but kept
    out of the accounts and GST until the owner makes it regular there. That is
    the default while phone bills are new; set bills_as_optional to false in
    the desktop app's config once the shop trusts them."""
    from decimal import Decimal
    entries, items_total = _inventory_entries(lines, sales_ledger, godown)
    if items_total != _money(bill.get('taxable', 0)):
        raise ValueError(f"the items add up to {items_total}, the approved bill says "
                         f"{_money(bill.get('taxable', 0))}")
    extra = [(t['ledger'], t['amount']) for t in bill.get('taxes') or []]
    extra += [(c['ledger'], c['amount']) for c in bill.get('charges') or []]
    if bill.get('round'):
        extra.append((bill['round']['ledger'], bill['round']['amount']))
    extra = [(n, a) for n, a in extra if n and _money(a) != 0]
    total = items_total + sum((_money(a) for _, a in extra), Decimal(0))
    if total != _money(bill.get('total', 0)) or total <= 0:
        raise ValueError(f"the bill adds up to {total}, the approved total is "
                         f"{_money(bill.get('total', 0))}")
    sv_company = f'<SVCURRENTCOMPANY>{escape(company)}</SVCURRENTCOMPANY>' if company else ''
    vt = escape(voucher_type)
    return f'''<ENVELOPE>
  <HEADER><TALLYREQUEST>Import Data</TALLYREQUEST></HEADER>
  <BODY>
    <IMPORTDATA>
      <REQUESTDESC>
        <REPORTNAME>Vouchers</REPORTNAME>
        <STATICVARIABLES>
          <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
          {sv_company}
        </STATICVARIABLES>
      </REQUESTDESC>
      <REQUESTDATA>
        <TALLYMESSAGE xmlns:UDF="TallyUDF">
          <VOUCHER VCHTYPE="{vt}" ACTION="Create" OBJVIEW="Invoice Voucher View">
            <DATE>{date_yyyymmdd}</DATE>
            <EFFECTIVEDATE>{date_yyyymmdd}</EFFECTIVEDATE>
            <VOUCHERTYPENAME>{vt}</VOUCHERTYPENAME>
            <REFERENCE>{escape(reference)}</REFERENCE>
            <PARTYLEDGERNAME>{escape(party_ledger)}</PARTYLEDGERNAME>
            <BASICBUYERNAME>{escape(party_ledger)}</BASICBUYERNAME>
            <PERSISTEDVIEW>Invoice Voucher View</PERSISTEDVIEW>
            <VCHENTRYMODE>Item Invoice</VCHENTRYMODE>
            <ISINVOICE>Yes</ISINVOICE>
            <ISOPTIONAL>{"Yes" if optional else "No"}</ISOPTIONAL>
            <NARRATION>{escape(narration)}</NARRATION>
            <LEDGERENTRIES.LIST>
              <LEDGERNAME>{escape(party_ledger)}</LEDGERNAME>
              <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>
              <AMOUNT>-{total}</AMOUNT>
            </LEDGERENTRIES.LIST>
            {''.join(_ledger_entry(n, a) for n, a in extra)}
            {''.join(entries)}
          </VOUCHER>
        </TALLYMESSAGE>
      </REQUESTDATA>
    </IMPORTDATA>
  </BODY>
</ENVELOPE>'''


def import_succeeded(response_text: str) -> bool:
    """Did a Tally Import response report success? Tally returns a
    <RESPONSE> with <CREATED>/<ALTERED> counts and <EXCEPTIONS>/<ERRORS>.
    Success = at least one created/altered and zero errors/exceptions."""
    def _num(tag: str) -> int:
        m = re.search(rf'<{tag}>\s*(\d+)\s*</{tag}>', response_text, re.IGNORECASE)
        return int(m.group(1)) if m else 0
    created = _num('CREATED') + _num('ALTERED')
    errors = _num('ERRORS') + _num('EXCEPTIONS') + _num('LINEERROR')
    # A <LINEERROR> often carries a text MESSAGE ("Could not find Ledger ...")
    # rather than a count, so the digit-based _num above misses it. Treat any
    # non-empty LINEERROR text as a failure so a rejected voucher is never
    # reported to the owner as posted.
    if re.search(r'<LINEERROR>\s*\S', response_text or '', re.IGNORECASE):
        errors += 1
    return created >= 1 and errors == 0


def build_company_list_query() -> str:
    return _collection_query('Company', ['Name'])


def build_bills_query(company: str = "") -> str:
    """Bill-by-bill OUTSTANDING - Tally's own net figure per open bill.

    This is the authoritative source of what each party owes (net of every
    payment, however it was booked) plus each bill's real date - so overdue
    days and amounts are exact, instead of the fragile
    opening+sales-receipts re-derivation. Requires the party ledgers to
    'maintain balances bill-by-bill' (the norm for wholesale debtors).
    """
    return _collection_query('Bills', [
        'Name', 'Parent', 'BillDate', 'ClosingBalance', 'BillCreditPeriod', 'BillType',
    ], company)


# ── Parsers ───────────────────────────────────────────────────────────

def _elem_name(elem: ET.Element) -> str:
    return (elem.attrib.get('NAME', '') or elem.findtext('NAME', '') or '').strip()


def parse_companies(xml_text: str) -> List[str]:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    return [n for n in (_elem_name(c) for c in root.iter('COMPANY')) if n]


def parse_group_reserved(xml_text: str) -> Dict[str, str]:
    """Group name -> RESERVEDNAME (empty for a user-created group).

    Only Tally's built-in groups carry a reserved name, and it keeps the ORIGINAL
    English label after the shop renames the group. That makes it the only
    rename-proof way to identify the Sundry Debtors root."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return {}
    out: Dict[str, str] = {}
    for g in root.iter('GROUP'):
        name = _elem_name(g)
        if name:
            out[name] = (g.findtext('RESERVEDNAME', '') or '').strip()
    return out


def parse_groups(xml_text: str) -> Dict[str, str]:
    """Group name -> parent group name."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return {}
    out: Dict[str, str] = {}
    for g in root.iter('GROUP'):
        name = _elem_name(g)
        if name:
            out[name] = (g.findtext('PARENT', '') or '').strip()
    return out


DEBTOR_RESERVED = 'sundry debtors'


def debtor_root_names(group_parent: Dict[str, str],
                      reserved: Optional[Dict[str, str]] = None) -> Set[str]:
    """The group(s) that ARE the Sundry Debtors root in THIS company.

    Resolution order, most reliable first:
      1. RESERVEDNAME == 'Sundry Debtors'  - survives a rename ("Party A/c").
      2. the literal display name           - older agents / no reserved name.
      3. the literal string as a last resort so behaviour never gets worse.
    """
    roots: Set[str] = set()
    for g, rn in (reserved or {}).items():
        if (rn or '').strip().lower() == DEBTOR_RESERVED:
            roots.add(g)
    if not roots:
        roots = {g for g in group_parent if g.strip().lower() == DEBTOR_RESERVED}
    if not roots:
        roots = {'Sundry Debtors'}
    return roots


def debtor_group_names(group_parent: Dict[str, str],
                       reserved: Optional[Dict[str, str]] = None) -> Set[str]:
    """Every group that descends from the Sundry Debtors root (plus the root).

    `reserved` (group -> RESERVEDNAME, from parse_group_reserved) makes this
    rename-proof; without it the behaviour is exactly as before."""
    roots = debtor_root_names(group_parent, reserved)
    lowered_roots = {r.strip().lower() for r in roots}

    def under(g: str) -> bool:
        seen = set()
        while g and g not in seen:
            if g.strip().lower() in lowered_roots:
                return True
            seen.add(g)
            g = group_parent.get(g, '')
        return False

    result = {g for g in group_parent if under(g)}
    result |= roots
    return result


def top_level_groups(group_parent: Dict[str, str]) -> List[str]:
    """Groups with no parent - what this company actually uses at the top.

    Reported when the debtor walk finds nothing, so the operator can SEE the
    shop's real chart of accounts instead of guessing at it remotely."""
    return sorted(g for g, parent in group_parent.items() if not (parent or '').strip())


def parse_masters(xml_text: str, debtor_groups: Set[str]) -> List[Dict[str, Any]]:
    """Debtor ledgers with balances, group and phone.

    Sign convention OUT of here: positive = customer owes (Tally stores
    debit balances as negative, so we flip).

    opening_balance is the FY-START balance (Tally OpeningBalance), NOT
    today's closing - the sync replays this FY's vouchers on top of it,
    so using the closing balance would double-count this year's sales.
    current_outstanding (today's closing) is informational.
    Zero-balance clients are kept - they get bills later and we want their
    phone numbers on file.
    """
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []

    lowered = {g.strip().lower() for g in debtor_groups}
    debtors: List[Dict[str, Any]] = []
    for led in root.iter('LEDGER'):
        name = _elem_name(led)
        parent = (led.findtext('PARENT', '') or '').strip()
        if not name or parent.strip().lower() not in lowered:
            continue
        opening = _to_float(led.findtext('OPENINGBALANCE', '0'))
        closing = _to_float(led.findtext('CLOSINGBALANCE', '0'))
        debtors.append({
            'name': name,
            'tally_group': parent,
            'opening_balance': -opening,      # FY-start balance, owes -> positive
            'current_outstanding': -closing,  # today's balance (informational)
            'whatsapp_number': _phone_from_ledger(led),
            'email': _email_from_ledger(led),
            'credit_days': parse_credit_days(led.findtext('BILLCREDITPERIOD', '')),
            # Tally's stable id for this ledger - survives a rename/number edit,
            # so the backend updates the same customer instead of duplicating.
            'tally_guid': (led.findtext('GUID', '') or '').strip() or None,
        })
    return debtors


def parse_ledger_contacts(xml_text: str) -> Dict[str, str]:
    """Map ledger name -> '91XXXXXXXXXX' (kept for tests/diagnostics)."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return {}
    contacts: Dict[str, str] = {}
    for ledger in root.iter('LEDGER'):
        name = _elem_name(ledger)
        if not name:
            continue
        phone = _phone_from_ledger(ledger)
        if phone:
            contacts[name] = phone
    return contacts


def _parse_flexible_date(raw: Optional[str]) -> Optional[str]:
    """Tally bill dates arrive as '20210401' or '1-Apr-21' / '1-Apr-2021'.
    Return 'YYYY-MM-DD' or None."""
    raw = (raw or '').strip()
    if not raw:
        return None
    if re.fullmatch(r'\d{8}', raw):
        return parse_tally_date(raw)
    for fmt in ('%d-%b-%Y', '%d-%b-%y', '%d-%m-%Y', '%d/%m/%Y', '%Y-%m-%d'):
        try:
            return datetime.strptime(raw, fmt).strftime('%Y-%m-%d')
        except ValueError:
            continue
    return None


def parse_bills(xml_text: str, debtor_ledgers: Optional[Set[str]] = None) -> List[Dict[str, Any]]:
    """Parse the bill-by-bill outstanding collection.

    Returns one dict per OPEN bill a debtor owes:
      {party, bill_ref, bill_date, amount, credit_days, due_date}

    ``amount`` is Tally's ClosingBalance for that bill, sign-flipped so a
    debit (owed) is positive; credit/advance bills (<=0) are dropped.
    If ``debtor_ledgers`` is given, only bills whose parent ledger is in it
    are kept (creditors excluded); otherwise all owed bills are returned.
    """
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []

    lowered = {n.strip().lower() for n in debtor_ledgers} if debtor_ledgers else None
    out: List[Dict[str, Any]] = []
    for b in root.iter('BILL'):
        party = (b.findtext('PARENT', '') or '').strip()
        if lowered is not None and party.lower() not in lowered:
            continue
        amount = -_to_float(b.findtext('CLOSINGBALANCE', '0'))  # owed -> positive
        if amount <= 0:
            continue
        bill_date = _parse_flexible_date(b.findtext('BILLDATE', ''))
        credit = parse_credit_days(b.findtext('BILLCREDITPERIOD', ''))
        due = None
        if bill_date and credit is not None:
            due = (datetime.strptime(bill_date, '%Y-%m-%d')
                   + timedelta(days=credit)).strftime('%Y-%m-%d')
        out.append({
            'party': party,
            'bill_ref': (_elem_name(b) or (b.findtext('NAME', '') or '').strip()),
            'bill_date': bill_date,
            'amount': round(amount, 2),
            'credit_days': credit,
            'due_date': due or bill_date,
        })
    return out


def voucher_lines(v) -> List[Dict[str, Any]]:
    """The item lines of one sales voucher.

    Only DIRECT children are read: ALLINVENTORYENTRIES.LIST carries nested
    BATCHALLOCATIONS.LIST entries that repeat the same quantity, so iterating
    the whole subtree would double every line. A voucher with no inventory
    (a pure ledger-only sale) returns [].
    """
    entries = (v.findall('ALLINVENTORYENTRIES.LIST')
               or v.findall('INVENTORYENTRIES.LIST'))
    lines: List[Dict[str, Any]] = []
    for e in entries:
        name = (e.findtext('STOCKITEMNAME', '') or '').strip()
        if not name:
            continue
        # ACTUALQTY is what left the shop, BILLEDQTY what was charged: they
        # differ on a free-goods scheme (28 shipped, 25 billed). RATE is the
        # list price, the same for every customer; DISCOUNT is the customer's
        # percentage off it. Verified on 201 of 201 test-shop lines:
        #   AMOUNT = BILLEDQTY x RATE x (1 - DISCOUNT/100)
        qty, unit = parse_qty(e.findtext('ACTUALQTY', '') or e.findtext('BILLEDQTY', ''))
        billed, _ = parse_qty(e.findtext('BILLEDQTY', '') or e.findtext('ACTUALQTY', ''))
        disc = abs(_to_float(e.findtext('DISCOUNT', '0')))
        lines.append({
            'item': name[:200],
            'qty': qty,
            'billed_qty': billed,
            'unit': unit,
            'rate': parse_rate(e.findtext('RATE', '')),
            'discount': disc if 0 < disc <= 100 else None,
            'amount': abs(_to_float(e.findtext('AMOUNT', '0'))) or None,
        })
    return lines


def voucher_charges(v, party: str) -> Dict[str, float]:
    """The invoice's own ledger lines other than the party: taxes, Coolie
    Expenses, rounding, freight. {ledger name: amount}. On the test shop Coolie
    Expenses is on 32 of 42 invoices, so a bill made from the phone needs it."""
    out: Dict[str, float] = {}
    for le in v.findall('LEDGERENTRIES.LIST') or v.findall('ALLLEDGERENTRIES.LIST'):
        name = (le.findtext('LEDGERNAME', '') or '').strip()
        amt = _to_float(le.findtext('AMOUNT', '0'))
        if name and name != party and amt:
            # On a sales voucher the party is the debit (negative) and these are
            # credits (positive), so the sign already reads "added to the bill";
            # a rounding entry taken off comes out negative. Checked on the test
            # shop: line amounts + charges == the invoice total.
            out[name[:80]] = round(out.get(name[:80], 0.0) + amt, 2)
    return out


def parse_vouchers(xml_text: str) -> Dict[str, List[Dict[str, Any]]]:
    """Split the FY voucher dump into sales and receipts.

    Matches by containment ('GST Sales' etc. count as sales); Purchase,
    Payment, Contra, Journal and cheque-return types are ignored.
    """
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return {'sales': [], 'receipts': []}

    sales: List[Dict[str, Any]] = []
    receipts: List[Dict[str, Any]] = []
    for v in root.iter('VOUCHER'):
        vtype = (v.findtext('VOUCHERTYPENAME', '') or '').strip()
        party = (v.findtext('PARTYLEDGERNAME', '') or '').strip()
        formatted_date = parse_tally_date((v.findtext('DATE', '') or '').strip())
        number = (v.findtext('VOUCHERNUMBER', '') or '').strip()

        if (v.findtext('ISCANCELLED', '') or '').strip().lower() == 'yes':
            continue
        if (v.findtext('ISOPTIONAL', '') or '').strip().lower() == 'yes':
            continue

        # Collection exports put the total in AMOUNT; the Voucher Register
        # report leaves it empty and carries amounts in ledger-entry lists -
        # the party's own entry is the invoice/receipt total.
        amount = abs(_to_float(v.findtext('AMOUNT', '0')))
        if amount == 0:
            best = 0.0
            for tag in ('ALLLEDGERENTRIES.LIST', 'LEDGERENTRIES.LIST'):
                for le in v.iter(tag):
                    lname = (le.findtext('LEDGERNAME', '') or '').strip()
                    lamt = abs(_to_float(le.findtext('AMOUNT', '0')))
                    if lname == party and lamt:
                        amount = lamt
                        break
                    best = max(best, lamt)
                if amount:
                    break
            if amount == 0:
                amount = best  # fallback: largest entry (party name mismatch)

        if not party or not formatted_date or amount == 0:
            continue

        record = {
            'number': number,
            'party': party,
            'date': formatted_date,
            'amount': amount,
        }
        lower = vtype.lower()
        if 'sales' in lower:
            # Item lines feed the Rate Book (what this party paid for this item
            # last time). Tally carries no Standard Selling Price in the shops
            # seen so far, so history is the only price source there is.
            record['lines'] = voucher_lines(v)
            record['charges'] = voucher_charges(v, party)
            sales.append(record)
        elif 'receipt' in lower:
            receipts.append(record)

    return {'sales': sales, 'receipts': receipts}
