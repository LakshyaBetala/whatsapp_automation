# Order Desk: plan, standard onboarding, and what is built

**Date:** 21 November 2026. **Branch:** `order-desk` (not deployed, not merged).
**Status:** built and tested offline. Off for every shop until switched on. Not
yet tried on a real shop or a real Tally.

Diagrams and the reasoning behind every choice:
https://claude.ai/artifact/J3iDdrQGQvh1whLq32cUeA (Rounds two to six).
Numbers: `docs/models/sales_bundle_model.py`.

---

## 1. Does the economics make sense?

Yes as a structure. Unproven as a price.

| | Year 1 | Every year after |
|---|---|---|
| Customer pays (before GST) | Rs 27,999 bundle + Rs 9,999 onboarding = **Rs 37,998** | **Rs 27,999** |
| Partner gets | Rs 9,999 (paid by the customer) + 10% = Rs 12,799 | Rs 2,800 |
| Cost to serve (average shop) | Rs 6,372 | Rs 6,372 |
| **ASVA keeps** | **Rs 18,827** | **Rs 18,827 (67%)** |

Sold direct, ASVA keeps Rs 31,626 in year 1 and 77% after. The open risk: no
shop has ever paid ASVA more than Rs 14,999. The deposit step in the build plan
tests that before anything else is spent.

**Sales alone is Rs 14,999, not Rs 12,000.** At Rs 12,000, Recover plus Sales
(Rs 26,999) would cost less than the bundle.

## 2. Does Rs 9,999 include "training the AI"? Yes. This is what it buys.

There is no model training. ASVA learns a shop in two ways: its item list, and
the words its customers use for those items. Onboarding loads the first and
seeds the second. Every step below is the same for every shop, so a Tally
partner can do it after watching it done once.

### Day 0 checklist (about one working day, on the shop's premises or a call)

| # | Step | Done when |
|---|---|---|
| 1 | **Books connected.** Tally: pairing code in the desktop app. Any other software: export the item report as CSV and upload it in the phone app (Setup, Your items). | The phone app shows the item count, and the count matches the shop's own item list |
| 2 | **WhatsApp connected** on the shop's own number | Setup shows "connected" |
| 3 | **Order Desk switched on** by ASVA (section 4). Tally writing stays off | Setup shows the Orders section |
| 4 | **Prices checked.** Open five common items; the rate shown is what this shop charges. If not, fix the price list in Tally or the CSV and re-upload | Five out of five right |
| 5 | **20 real orders confirmed with the owner.** Take the last 20 orders from his WhatsApp. Paste each into the phone app (Setup, Teach ASVA your items, Paste one) and confirm it, using Fix where ASVA did not know the item. Each Fix teaches ASVA that shop's word for the item. Practice orders reach nobody and never go into Tally | Setup shows 20 of 20; the last 5 needed no Fix, or the owner has seen why |
| 6 | **The owner does three himself:** Confirm, Fix, Not an order | He has done each once without help |
| 7 | **Tally writing (Tally shops only, optional).** Switch it on, confirm one real order, open Tally and find the Sales Order with the right party, items and amount | The Sales Order is in Tally and correct. If not, switch writing off and report what Tally said |

Step 5 is the "training". It is also the owner's training: he learns the
three buttons on his own customers' orders, which is why it is worth paying for.

### What the shop changes later by itself

- New items, prices and stock: arrive with each Tally sync, or the next CSV upload.
- A new way a customer writes an item: the owner taps Fix once; ASVA remembers it.
- Nothing else needs ASVA.

## 3. What is built

| Part | File | What it does |
|---|---|---|
| Reading an order | `app/services/order_match.py` | Finds lines with a quantity **and a unit** ("20 box", "2 dozen", "x 2"). A bare number is never a quantity, so "20 tarikh ko bhej dunga" is never an order. Anything about money (paid, neft, bill, balance) is never an order |
| Matching items | same | Learned words first, then the exact name, then name words with the **number lock**: every number written must be in the item name, so 2.5 sqmm never becomes 1.5. A word no item uses is ignored, but then the result always goes to the owner to pick, so a brand the shop does not stock is never silently swapped |
| Item list from any software | same | Reads a CSV by its column headings (Item/Name, Unit, Rate/Price, Stock/Qty) |
| Orders | `app/services/orders.py` | Drafted, then confirmed or rejected by the owner. Confirm learns the owner's picks. Kept as an order slip, or queued for Tally |
| Where messages come in | `app/services/bot.py`, `replies.py` | Any known customer, owing or not. Silent to the customer. An order the AI recognised but code could not read is kept with its line left for the owner, where before it was dropped (`replies.py`) |
| Owner notice | `orders.capture_and_tell` | One WhatsApp to the owner per ten minutes at most, with a link to the app |
| Phone app | `app/routers/mobile.py`, `mobile_ui.py` | Order cards at the top of Today: what they said, matched items, stock (out of stock in red), what they owe. Confirm, Fix, Not an order. A Fix page with suggestions and search. Item upload under Setup |
| Telling the customer | `mobile._send_order_reply` | "Order noted" with lines and total, **only when the owner taps Confirm**, at most once per order. Facts only, so WhatsApp treats it as a service reply, not marketing |
| Tally | `tally_agent/agent.py`, `tally_xml.py`, `routers/tally.py` | Reads stock items (only for Order Desk shops). Writes confirmed orders as Sales Orders, claimed once so nothing is written twice; a rejected order comes back to the owner with Tally's reason |
| Switch | `POST /license/set-order-desk` | Operator only, at onboarding |
| Database | `migrations/068_order_desk.sql` | Two switches on `businesses`, and the `stock_items` and `orders` tables, with RLS on |

Tests: `test_order_desk.py`, 72 cases, covering every rule above, both inbound
paths, the phone endpoints, the Tally claim and report cycle, the XML, and the
agent's drain with a failure, the reply meter and practice orders. Full suite: 1,469 pass. One failure,
`test_quota.py::test_trial_that_began_last_month_counts_last_month`, fails on
`main` too and is not touched by this work.

The screens were checked in a browser at 390px and 320px: no sideways scroll,
every button on one line, the full Fix flow sends the right edit.

## 4. Switching it on for a shop

1. Apply `migrations/068_order_desk.sql` (Supabase SQL editor or psycopg2, as usual).
2. Deploy the backend.
3. For a Tally shop that should send its items automatically: rebuild and ship
   the desktop agent (`Asva.exe`). Older agents keep working; they just do not
   send items, so use the CSV upload until the shop updates.
4. Switch the shop on:

   ```
   POST /license/set-order-desk
   {"admin_key": "...", "business_id": "<shop id>", "enabled": true, "tally_write": false}
   ```

5. Do the Day 0 checklist. Switch `tally_write` on only after step 7 passes.

## 5. Works with which software

| The shop's books | Items come from | Confirmed orders become |
|---|---|---|
| TallyPrime, new agent | Tally, automatically | An order slip, or a Sales Order in Tally once step 7 passes |
| TallyPrime, old agent | CSV upload | An order slip |
| Busy, Marg, Vyapar, Zoho, Excel | CSV upload | An order slip |
| No software | A CSV the owner makes once | An order slip |

## 6. Not built, and known limits

- **Not verified on a real Tally.** The stock-item fields and the Sales Order
  XML follow Tally's documented structure but have not run against a live
  company. Step 7 is that check. Until it passes for a shop, keep writing off.
- **Price levels** (a different price for each party) are not read. The card
  shows the item's standard price; the owner changes it on Fix.
- **Late confirms on the official API.** Meta delivers a plain "order noted"
  only within 24 hours of the customer's message. Confirm later and the owner
  is told it could not be sent.
- **Orders in WhatsApp groups, photos of order lists, voice orders** are not
  read as orders. A voice note from a customer who owes still reaches the
  owner as before.
- **Two parties on one number:** the order goes to the first match.
- **Not built at all yet:** photo matching, the WhatsApp catalog cart, Zoho and
  Shopify connectors, Excel (.xlsx) upload. CSV covers the gap for now.
- `tally_agent/tally_xml.py` defines `build_bills_query` three times; the last
  one wins. Untouched here, worth cleaning up.

## 7. Order of work from here

The 12-week plan still stands: nothing here should take time from making
reminders deliver (`DO-THIS.md`). When the gate allows:

1. Deposits: three Tally wholesalers put down Rs 5,000 refundable.
2. Run Day 0 on the first one, including step 7 on their Tally.
3. Decide what a busy shop pays for replies past its allowance (section 8).

## 8. Running cost, measured from the code (added the same day)

| Cost | Per order | Why |
|---|---|---|
| AI | Rs 0 | Code reads orders (`order_match.py`). The cost model had Rs 0.03 per order; corrected to 0 |
| "Order noted" reply | Rs 0 up to 1,000 a month | Meta's free service replies per number. Past that, each reply is **metered**: it uses a message from the shop's plan, the same atomic counter as reminders (`send_message(metered=True)`). The owner sees "x of 1,000" under Setup |
| Owner notice | Rs 0 | From ASVA's own number, at most one per ten minutes |
| Database | under Rs 15 a shop a month | Items refreshed every 6 hours, orders kept as rows |
| **Support** | the real cost | About Rs 100 a shop a month in the model. Practice orders are meant to cut it |

An average shop (30 orders a day, 900 replies) costs nothing extra to run. A busy
shop (130 a day) sends 2,900 replies past the included 1,000. On Recover that
uses almost the whole 3,000-message allowance, so its reminders would stop. **To
decide:** sell that shop add-ons (Rs 399 per 1,000, already built), or include
more replies in the bundle. Model: `docs/models/sales_bundle_model.py`.

## 9. Selling without a partner

The same Day 0, run by ASVA on a video call instead of a partner on the premises.
The owner pastes 20 of his own past orders into the phone app (step 5), so no
test phone and no visit are needed. About 3 hours of staff time, roughly Rs 450,
against Rs 9,999 charged.

Rules that keep partners selling:

1. **One price, whoever sells.** A direct shop pays the same Rs 9,999 onboarding
   and the same bundle price. If ASVA direct is ever cheaper, partners stop
   selling.
2. **Onboarding is part of the bundle, not optional.** A shop can do the steps
   itself, but it still pays. Otherwise a partner's customer asks why he paid
   for something another shop got free.
3. **A shop ASVA finds stays ASVA's.** No 10% renewal share on it. If a partner
   does its Day 0 in person, the partner keeps the Rs 9,999, as on its own sales.
4. **Shops in a partner's city go to the partner** once that partner has done 5
   Day 0s that passed, so ASVA's time goes to towns no partner covers.

What a direct shop buys is the same checklist. What changes is who sits with
the owner.
