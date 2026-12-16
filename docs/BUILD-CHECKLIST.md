# ASVA build checklist

Branch `order-desk`. Nothing here is deployed: no live migration, no server
deploy, no installer released, no shop switched on. Last updated 2026-12-01.

Target: father's shop testing in the first week of January, launch around Pongal
(14-15 January 2027).

---

## 1. What we ship, and what each one runs

| What the shop or owner sees | Built from | Where it runs | Touched on this branch? | Needs before go-live |
|---|---|---|---|---|
| **ASVA-Setup.exe** (desktop app, Electron) | `desktop/` + bundles the two below | Shop's Windows PC | Bundles the new connector | Rebuild with `build_installer.ps1`, new version number, publish (update-loader checklist) |
| **asva-agent.exe** (Tally connector, inside the installer) | `tally_agent/agent.py` via PyInstaller | Shop's PC, next to Tally | **Yes**: item lines, discounts, charges, item groups, Sales Order due date + discount | Rebuilt by `build_installer.ps1` |
| Shop WhatsApp service | `wa_service/index.js` (Baileys) | Shop PC (inside installer) or the server (`manager.js`) | No | Nothing |
| **Phone app** (PWA, `/m/`) | `app/routers/mobile.py` + `mobile_ui.py` | Served by the backend | **Yes**: rate + discount on order lines, Fix page, item search pricing, units | Backend deploy |
| **Backend** (FastAPI, 1 worker) | `app/` | VPS (asva-vps) | **Yes**: Rate Book, pricing, trade profiles, units, phone bills | Apply migrations 068, 069, 070, then deploy |
| Owner bot (ASVA's own number) | `app/services/bot.py` + server WhatsApp | VPS | Order routing reads the shop's own units | Backend deploy |
| Website tryasva.com | separate repo (Cloudflare) | Cloudflare | No | Pricing copy when tiers are final |
| `Asva/Asva.exe` | old standalone connector (August) | nowhere current | No | Retire: the installer replaced it |
| BUSY connector | `busy_agent/` | not shipped | No | Discovery only (BUSY has no public API) |

---

## 2. Built on this branch

Legend for "Tested": **U** unit tests, **R** checked on the live test-shop Tally
(read only), **W** written to the live Tally then deleted, **E** sealed
end-to-end run (real connector code and real server routers, in-memory
database), **X** the built exe, **B** real browser at phone width.

### Order Desk (earlier on this branch)
- [x] Customer orders on WhatsApp, matched to the shop's items, owner confirms on the phone (U)
- [x] Short forms, learned item words, "which one?" replies, owner-answered questions (U)
- [x] Order photos read by OCR into the same pipeline (U)

### Module 1: Rate Book (invoice item lines)
- [x] Connector reads every invoice line: item, shipped qty, billed qty, unit, list rate, discount %, amount (U, R)
- [x] Invoice charges (GST, coolie, rounding) kept on the bill; lines + charges = invoice total, 7 of 7 real bills (U, R)
- [x] Stored per bill, year replay never duplicates (U, E: 1,279 lines from a full-year sync)
- [x] Old connectors keep working (fields optional) (U)

### Module 2: Real pricing
- [x] Price = latest list rate x this customer's discount (their item, else their brand) (U, R)
- [x] Measured model holds on 201 of 201 real lines (R)
- [x] New customer: list rate, others' discount shown, never applied (U, R)
- [x] Owner can change rate and discount; only what he changed is saved as his (U, B)
- [x] Swapping an item never keeps the old item's price (U, B)
- [x] "They paid Rs 2,600 on 31 Jul · rate has changed" (U, B)
- [x] Tally receives list rate + discount like the shop's own invoices (U, W)
- [x] **Fixed: Sales Orders were refused by Tally** (missing order due date) (W)

### Module 3: Customer memory
- [x] Their past invoices settle ambiguous items ("1 hp panel kascon", 4 matches) (U, R)
- [x] "Same as last time" repeats their last invoice (U)
- [x] Shop units ptks, length, feet read as quantities (U, R)

### Module 4: Trade profiles and units
- [x] 13 trades on the setup picker, each with credit days and a pricing profile, kept in step by a test (U)
- [x] Daily-priced items (jewellery, grain, or any item whose own rate keeps moving) are never quoted from an old bill: "today's rate needed · last billed Rs 7,250" (U)
- [x] Jewellery: gross vs net weight never shown as free goods (U)
- [x] Each shop's own units learned from its item master, including at WhatsApp routing (U)
- [x] GM (switch brand) and CT (current transformer) stay item words in electricals; grams and carats count only in shops that sell by them (U)

### Module 5: Billing from the phone
- [x] "Make bill" on an order card; "New bill" on a party page for a counter or phone customer (U, B)
- [x] GST rate per item learned from the shop's own invoices (tax over taxable lands on a slab, items vote); an item with no learned rate blocks the bill until the owner picks one (U, B)
- [x] Local vs IGST from the customer's own past bills; CGST, SGST, IGST and round-off ledger names from Tally (U)
- [x] Coolie suggested when it is on at least half the customer's bills; owner can change or clear it (U, B)
- [x] Every amount computed the Tally way (qty x list x (1 - discount), tax per line, round to the rupee) (U)
- [x] **Fixed: order card totals were off by paise** (multiplied by the rounded net price) (U, B)
- [x] Bill frozen on the order; the Sales Invoice is refused if it does not add up to that bill to the paisa (U)
- [x] Old desktop apps (2.2.10) are never handed a bill: it would be written as a Sales Order and reported posted (U)
- [x] Phone bills go into Tally as **Optional** vouchers (kept out of the accounts until the owner makes them regular); `bills_as_optional: false` in config.json turns that off (U)
- [x] The customer gets nothing from the phone; they get the bill from Tally like any other, once it is regular (U)
- [ ] **Live: one Optional test invoice into the test shop's Tally, read back, deleted**: waiting for the shop laptop (offline since 2026-11-28 night)
- [ ] **Live: check the learned GST rates and per-line tax rounding against all 247 real invoices**: same

### Whole system checks run on 2026-11-28
- [x] Full test suite: 1,705 passed, 0 failed (including real-browser tests); 1,752 on 2026-12-01 with module 5
- [x] Real connector against live Tally: 945 debtors (12 s); full-year sync, 8 of 8 months, none lost (93 s); outstanding refresh matched
- [x] Connector exe builds cleanly from source (52 s)
- [ ] **Exe in always-on mode pushing items and writing a confirmed order into Tally**: started, then the Tally laptop went offline (about 2:50 am). The exe handled it correctly (kept waiting, no crash). To finish when the laptop is on.

---

## 3. To build, in order

| # | Module | Why now | How it will be tested |
|---|---|---|---|
| 5 | ~~Billing from the phone~~ built 2026-12-01 (see section 2); live check pending | | |
| 6 | **Cash sales in the Rate Book** | About 16 cash invoices a year are skipped, so their prices are not learned | U; E full-year sync count |
| 7 | **Tally alternate units** ("box of 10 NOS") | A customer orders in boxes, Tally stocks in pieces | R on the test shop's item master first (not yet checked), then U |
| 8 | **Today's rate board** for daily trades (owner enters gold/silver/grain rate each morning, every line prices from it) | Jewellery and grain shops type today's rate on every line today | U; B |
| 9 | **Nightly knowledge-base update + observe mode** (read chats, learn short forms and answers, never send) | The knowledge-base moat; costs about Rs 150 per shop per year if batched | U with recorded chats; cost check against the AI budget table |
| 10 | Stock check on the phone (behaviour, not Tally's stock figure) | Test shop's stock figures are unreliable | U; R |
| 11 | Salesman app (beat, check-in, order) | Tier 2 | U; B |
| 12 | Multi-user roles and per-user parties | Tiers are priced by users | U |
| 13 | Coexistence Cloud API cutover (own number) | Needs the BSP / Tech Provider approval first (long pole, start now) | Meta test number first |
| 14 | Repeatable live-Tally check script in the repo (read-only by default, test order + auto-delete on request) | So every release is checked against a real Tally the same way | Itself |

---

## 4. Trades: what is covered

| Trade | Units | Price behaviour | Credit days | Status |
|---|---|---|---|---|
| Electricals (test shop) | NOS, PCS, ptks, MTR, box, coil, length | List rate + customer discount per brand, free goods | 60 | Measured on real data |
| Electronics / mobiles | pcs, box | List + discount | 30 | Profile only; serial/IMEI not handled |
| Hardware / sanitary / paints | pcs, box, ltr, tin | List + discount | 45 | Profile only |
| Auto parts / tyres | pcs, set, pair | List + discount | 45 | Profile only |
| FMCG / groceries | case, box, pcs, strip | List + discount, free goods (10+1) | 15 | Profile only; case-to-piece needs module 7 |
| Pharma / medical | strip, box, vial, bottle | List (PTR) + discount, free goods | 30 | Profile only; batch, expiry, MRP not handled |
| Textiles / garments | mtr, pcs, set | List + discount | 60 | Profile only |
| Chemicals | kg, ltr, drum, bag | Rate fresh 30 days | 45 | Profile only |
| Steel / cement / plywood | kg, ton, bag, sheet, sqft | Rate fresh 7 days | 30 | Profile only |
| Fertiliser / seeds / pesticides | bag, kg, ltr | List + discount | 90 (after harvest) | Profile only |
| Grains / pulses | quintal, kg, bag | **Daily rate** | 15 | Profile only; needs module 8 |
| **Jewellery / gold / silver** | gm, ct, pcs | **Daily metal rate**, gross vs net weight | 15 | Profile only; needs module 8; making charges, stones, HUID, old-gold exchange and gold savings schemes not handled |
| Other | any (learned from the shop) | List + discount | 30 | Default |

"Profile only" means the rules are in place and unit-tested, but no real shop of
that trade has been checked. Each trade needs one real Tally read (like the one
done for electricals) before we sell to it.

Jewellery notes (checked 2026-11-28): making charges are per gram of weight;
gross weight includes stones, net weight is billed; GST is 3% of the whole value
(5% only on job work), and ASVA takes tax from Tally's own ledgers, so nothing
is hard-coded.

---

## 5. How we test

1. **Unit tests**: `pytest` (all), `pytest test_ratebook.py test_order_pricing.py test_trade.py`
   for pricing. Every rule above is a named test.
2. **Real-data read**: run the connector's own parser on the live Tally and compare
   with Tally's totals (line amounts + charges = invoice total).
3. **Live write**: one test voucher labelled "ASVA TEST - safe to delete", read
   back, deleted, confirmed gone. Only non-accounting vouchers (Sales Orders) so far.
4. **Sealed end-to-end**: real connector (source and built exe) against the real
   tally and phone routers on an in-memory database. Supabase blanked,
   WhatsApp on a dead port, AI off, so nothing live can be reached.
5. **Browser**: the phone app at 375 px, every new screen opened and clicked;
   what gets sent is captured, not sent.
6. **Full suite before every commit**: 0 failures, including the browser tests.

---

## 6. Go-live steps (held until you say go)

- [ ] Apply migrations 068, 069 and 070 to the live database
- [ ] Deploy the backend
- [ ] Rebuild the installer (new version, update-loader checklist), publish
- [ ] Set the test shop's trade to electricals and switch Order Desk on
- [ ] Watch one week of real orders before any second shop
