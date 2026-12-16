"""Order Desk check on a real TallyPrime: what ASVA would read, and one test order.

Runs on the shop's computer next to Tally (or any PC that can reach Tally's port).
Never talks to the ASVA server. Two parts:

  python order_desk_check.py                      # READ ONLY. Changes nothing in Tally.
  python order_desk_check.py --test-order "PARTY" "ITEM" 2 [--rate 100]
                                                  # writes ONE Sales Order, after you type yes

The read-only part reports: the companies open, the stock items (how many have a
price, how many have stock, their units), the sales ledgers, the godowns and the
order voucher types, and saves the items as stock_items.csv. That CSV can be
uploaded in the phone app (Setup, Your items) to try Order Desk on the shop's own
items before anything goes live.

The test order is Day 0 step 7 (docs/PLAN-2026-11-21-order-desk.md). A Sales Order
does not touch the accounts. To remove it: Day Book, open the order, Alt+D.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import os
import sys
import xml.etree.ElementTree as ET

import httpx

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tally_xml as tx  # noqa: E402


def ask_tally(host: str, port: int, xml: str, timeout: float = 120.0) -> str:
    r = httpx.post(f"http://{host}:{port}", content=xml.encode("utf-8"),
                   headers={"Content-Type": "text/xml"}, timeout=timeout)
    r.raise_for_status()
    return tx.sanitize_xml(r.content)


def _rows(xml_text: str, tag: str, fields: list[str]) -> list[dict]:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    out = []
    for el in root.iter(tag):
        row = {"name": tx._elem_name(el)}
        for f in fields:
            row[f.lower()] = (el.findtext(f.upper(), "") or "").strip()
        if row["name"]:
            out.append(row)
    return out


def under(group: str, parents: dict, root: str) -> bool:
    """Is this group `root` or inside it? Tally nests groups to any depth."""
    seen = set()
    while group and group not in seen:
        if group.lower() == root.lower():
            return True
        seen.add(group)
        group = parents.get(group, "")
    return False


def summarise(items: list[dict], ledgers: list[dict], groups: list[dict],
              godowns: list[dict], vtypes: list[dict]) -> dict:
    """The facts Day 0 needs, as plain data (printed by main, checked by tests)."""
    parents = {g["name"]: g.get("parent", "") for g in groups}
    sales = sorted(l["name"] for l in ledgers if under(l.get("parent", ""), parents, "Sales Accounts"))
    orders = sorted(v["name"] for v in vtypes if under(v["name"], {x["name"]: x.get("parent", "")
                                                                   for x in vtypes}, "Sales Order"))
    return {
        "items": len(items),
        "priced": sum(1 for i in items if i.get("rate")),
        "in_stock": sum(1 for i in items if (i.get("stock") or 0) > 0),
        "no_unit": sum(1 for i in items if not i.get("unit")),
        "units": sorted({i["unit"] for i in items if i.get("unit")}),
        "sales_ledgers": sales,
        "godowns": sorted(g["name"] for g in godowns),
        "order_types": orders,
    }


def write_csv(items: list[dict], path: str) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Item", "Unit", "Rate", "Stock"])
        for i in items:
            w.writerow([i["name"], i.get("unit") or "", i.get("rate") or "", i.get("stock") or ""])


def read_only(host: str, port: int, company: str, out_csv: str) -> dict:
    q = lambda xml: ask_tally(host, port, xml)  # noqa: E731
    items = tx.parse_stock_items(q(tx.build_stock_items_query(company)))
    s = summarise(
        items,
        _rows(q(tx._collection_query("Ledger", ["Name", "Parent"], company)), "LEDGER", ["Parent"]),
        _rows(q(tx._collection_query("Group", ["Name", "Parent"], company)), "GROUP", ["Parent"]),
        _rows(q(tx._collection_query("Godown", ["Name"], company)), "GODOWN", []),
        _rows(q(tx._collection_query("VoucherType", ["Name", "Parent"], company)), "VOUCHERTYPE", ["Parent"]))
    if items:
        write_csv(items, out_csv)
    s["sample"] = items[:5]
    return s


def report(s: dict, company: str, out_csv: str) -> list[str]:
    """What to tell the person at the shop. Each problem says what to do."""
    lines = [f"Company: {company or '(the one open in Tally)'}",
             f"Stock items: {s['items']}  with a price: {s['priced']}  in stock: {s['in_stock']}"]
    for i in s.get("sample", []):
        lines.append(f"   {i['name']}  |  {i.get('unit') or '-'}  |  rate {i.get('rate') or '-'}"
                     f"  |  stock {i.get('stock') if i.get('stock') is not None else '-'}")
    lines.append(f"Units: {', '.join(s['units'][:15]) or '-'}")
    lines.append(f"Sales ledgers: {', '.join(s['sales_ledgers']) or '-'}")
    lines.append(f"Godowns: {', '.join(s['godowns']) or '-'}")
    lines.append(f"Sales Order types: {', '.join(s['order_types']) or '-'}")
    todo = []
    if not s["items"]:
        todo.append("No stock items. This shop keeps no inventory in Tally: use a CSV item list instead.")
    elif s["priced"] < s["items"] * 0.5:
        todo.append(f"Only {s['priced']} of {s['items']} items have a selling price. The owner will "
                    "type prices on orders, or set Standard Selling Price in Tally.")
    if s["no_unit"]:
        todo.append(f"{s['no_unit']} items have no unit. A Sales Order for them may be refused.")
    if not s["order_types"]:
        todo.append("No Sales Order voucher type. In Tally: F11, Inventory, switch on order "
                    "processing. Until then keep Tally writing OFF (order slips only).")
    if len(s["sales_ledgers"]) != 1:
        todo.append("Set sales_ledger in config.json to the ledger this shop sells under "
                    f"(one of: {', '.join(s['sales_ledgers']) or 'none found'}).")
    if s["godowns"] and "Main Location" not in s["godowns"]:
        todo.append(f"No 'Main Location' godown. Set godown in config.json (one of: "
                    f"{', '.join(s['godowns'])}).")
    if s["items"]:
        lines.append(f"Saved the items to {out_csv} (upload it in the phone app: Setup, Your items).")
    lines += ["", "To do:" if todo else "Nothing to fix. Ready for a test order."] + [" - " + t for t in todo]
    return lines


def test_order(host, port, company, party, item, qty, rate, unit, sales_ledger, godown) -> tuple[bool, str]:
    xml = tx.build_sales_order_import(
        company, party, dt.date.today().strftime("%Y%m%d"),
        [{"item_name": item, "qty": qty, "unit": unit, "rate": rate}],
        sales_ledger=sales_ledger, godown=godown,
        order_no="ASVA-TEST-" + dt.datetime.now().strftime("%H%M%S"),
        narration="ASVA test order. Safe to delete.")
    text = ask_tally(host, port, xml)
    return tx.import_succeeded(text), text


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--host", default="localhost")
    p.add_argument("--port", type=int, default=9000)
    p.add_argument("--company", default="", help="needed when more than one company is open")
    p.add_argument("--csv", default="stock_items.csv")
    p.add_argument("--test-order", nargs=3, metavar=("PARTY", "ITEM", "QTY"))
    p.add_argument("--rate", type=float, default=None)
    p.add_argument("--sales-ledger", default="Sales")
    p.add_argument("--godown", default="Main Location")
    a = p.parse_args(argv)
    try:
        companies = tx.parse_companies(ask_tally(a.host, a.port, tx.build_company_list_query(), 30))
    except httpx.HTTPError as e:
        print(f"Cannot reach Tally at {a.host}:{a.port} ({e}). Is TallyPrime open, with the "
              "HTTP server on (F1 Help, Settings, Connectivity, port 9000)?")
        return 2
    print("Companies open:", ", ".join(companies) or "none")
    company = a.company or (companies[0] if len(companies) == 1 else "")
    if not company and len(companies) > 1:
        print("More than one company is open. Run again with --company \"NAME\".")
        return 2
    if not a.test_order:
        print("\n".join(report(read_only(a.host, a.port, company, a.csv), company, a.csv)))
        return 0

    party, item, qty = a.test_order[0], a.test_order[1], float(a.test_order[2])
    items = {i["name"]: i for i in tx.parse_stock_items(
        ask_tally(a.host, a.port, tx.build_stock_items_query(company)))}
    if item not in items:
        print(f"'{item}' is not a stock item in {company}. Copy the name exactly from Tally.")
        return 2
    rate = a.rate if a.rate is not None else items[item].get("rate")
    if not rate:
        print("This item has no price in Tally. Run again with --rate 123.")
        return 2
    unit = items[item].get("unit") or ""
    print(f"About to write ONE Sales Order into {company}:\n  party {party}\n  {qty:g} {unit} "
          f"{item} at {rate}\n  sales ledger {a.sales_ledger}, godown {a.godown}")
    if input("Type yes to write it: ").strip().lower() != "yes":
        print("Nothing written.")
        return 1
    ok, text = test_order(a.host, a.port, company, party, item, qty, rate, unit,
                          a.sales_ledger, a.godown)
    if ok:
        print(f"Tally took it (voucher id {tx.parse_import_voucher_id(text) or '?'}). Open Day Book, "
              "find the Sales Order, and check party, item, quantity and amount. "
              "Delete it with Alt+D when done.")
        return 0
    print("Tally refused it. Its answer:\n" + text[:1500] +
          "\nKeep Tally writing OFF for this shop and send this answer to ASVA.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
