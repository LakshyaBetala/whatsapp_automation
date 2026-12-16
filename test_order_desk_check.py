"""tally_agent/order_desk_check.py: the Day 0 Tally check reads, never writes,
and tells the person at the shop exactly what to fix."""
import os

from tally_agent import order_desk_check as chk
from tally_agent import tally_xml as tx

STOCK = """<ENVELOPE><BODY><DATA><COLLECTION>
<STOCKITEM NAME="FINOLEX 2.5 SQMM"><BASEUNITS>box</BASEUNITS><CLOSINGBALANCE> 140 box</CLOSINGBALANCE>
 <STANDARDPRICELIST.LIST><RATE>1850.00/box</RATE></STANDARDPRICELIST.LIST></STOCKITEM>
<STOCKITEM NAME="ANCHOR SWITCH 6A"><BASEUNITS>pcs</BASEUNITS><CLOSINGBALANCE></CLOSINGBALANCE></STOCKITEM>
</COLLECTION></DATA></BODY></ENVELOPE>"""
LEDGERS = """<E><LEDGER NAME="Sales @18%"><PARENT>Local Sales</PARENT></LEDGER>
<LEDGER NAME="Sharma Electricals"><PARENT>Sundry Debtors</PARENT></LEDGER></E>"""
GROUPS = """<E><GROUP NAME="Sales Accounts"><PARENT></PARENT></GROUP>
<GROUP NAME="Local Sales"><PARENT>Sales Accounts</PARENT></GROUP>
<GROUP NAME="Sundry Debtors"><PARENT>Current Assets</PARENT></GROUP></E>"""
GODOWNS = '<E><GODOWN NAME="Main Location"/><GODOWN NAME="Back Store"/></E>'
VTYPES = """<E><VOUCHERTYPE NAME="Sales Order"><PARENT>Sales Order</PARENT></VOUCHERTYPE>
<VOUCHERTYPE NAME="WA Order"><PARENT>Sales Order</PARENT></VOUCHERTYPE>
<VOUCHERTYPE NAME="Sales"><PARENT>Sales</PARENT></VOUCHERTYPE></E>"""


def _fake_tally(monkeypatch, vtypes=VTYPES):
    seen = []

    def ask(host, port, xml, timeout=120.0):
        seen.append(xml)
        assert "Import" not in xml                        # read-only: never an import
        for key, body in (("StockItem", STOCK), ("Ledger", LEDGERS), ("Group", GROUPS),
                          ("Godown", GODOWNS), ("VoucherType", vtypes)):
            if f"<TYPE>{key}</TYPE>" in xml:
                return body
        raise AssertionError(xml)

    monkeypatch.setattr(chk, "ask_tally", ask)
    return seen


def test_read_only_finds_what_day_0_needs(monkeypatch, tmp_path):
    _fake_tally(monkeypatch)
    out = str(tmp_path / "items.csv")
    s = chk.read_only("localhost", 9000, "RISHAB TRADING", out)
    assert (s["items"], s["priced"], s["in_stock"]) == (2, 1, 1)
    assert s["sales_ledgers"] == ["Sales @18%"]               # found inside a subgroup
    assert s["order_types"] == ["Sales Order", "WA Order"]
    assert s["godowns"] == ["Back Store", "Main Location"]
    # the CSV is the phone app's own upload format
    from app.services import order_match
    rows = order_match.parse_item_csv(open(out, encoding="utf-8").read())
    assert [(r["name"], r.get("rate")) for r in rows] == [("FINOLEX 2.5 SQMM", 1850.0),
                                                         ("ANCHOR SWITCH 6A", None)]


def test_report_says_what_to_fix(monkeypatch, tmp_path):
    _fake_tally(monkeypatch, vtypes="<E/>")
    out = str(tmp_path / "items.csv")
    text = "\n".join(chk.report(chk.read_only("h", 1, "C", out), "C", out))
    assert "switch on order processing" in text               # no Sales Order type
    assert "Ready for a test order" not in text


def test_a_clean_company_is_ready(monkeypatch, tmp_path):
    _fake_tally(monkeypatch)
    out = str(tmp_path / "items.csv")
    s = chk.read_only("h", 1, "C", out)
    s["priced"] = s["items"]
    assert chk.report(s, "C", out)[-1] == "Nothing to fix. Ready for a test order."


def test_the_test_order_carries_the_chosen_ledger_and_godown(monkeypatch):
    sent = []
    monkeypatch.setattr(chk, "ask_tally", lambda h, p, xml, timeout=120.0: sent.append(xml)
                        or "<RESPONSE><CREATED>1</CREATED><LASTVCHID>77</LASTVCHID></RESPONSE>")
    ok, text = chk.test_order("h", 1, "C", "Sharma Electricals", "FINOLEX 2.5 SQMM", 2, 1850,
                              "box", "Sales @18%", "Back Store")
    assert ok and tx.parse_import_voucher_id(text) == "77"
    assert "<LEDGERNAME>Sales @18%</LEDGERNAME>" in sent[0]
    assert "<GODOWNNAME>Back Store</GODOWNNAME>" in sent[0]
    assert 'VCHTYPE="Sales Order"' in sent[0]


def test_test_order_asks_before_writing(monkeypatch, capsys):
    _fake_tally(monkeypatch)
    real_ask = chk.ask_tally
    monkeypatch.setattr(chk, "ask_tally", lambda h, p, xml, timeout=120.0:
                        '<E><COMPANY NAME="C"/></E>' if "<TYPE>Company</TYPE>" in xml
                        else real_ask(h, p, xml))
    monkeypatch.setattr("builtins.input", lambda _: "no")
    assert chk.main(["--test-order", "Sharma Electricals", "FINOLEX 2.5 SQMM", "2"]) == 1
    assert "Nothing written." in capsys.readouterr().out
