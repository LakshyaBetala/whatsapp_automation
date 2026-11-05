# The moat: ASVA listens

**Date:** 5 November 2026. **Status:** proposal, for Lakshya's decision.

---

## 1. What is no longer a moat

From competitors' own pages (vendor claims, not independently checked):

| Feature | Who already claims it |
|---|---|
| WhatsApp reminder cadence with a UPI pay link | Takkada (five-stage cadence), CredFlow, Kenso, Vyapar |
| Tally sync | Takkada, CredFlow, Kenso |
| Payment matched to invoices, receipt posted into Tally | Takkada ("UTR-to-invoice auto-reconciliation") |
| Price floor | Takkada voucher model Rs 4,500 a year + GST |

So "sends reminders from Tally" and even "posts receipts into Tally" are table
stakes. ASVA cannot win on them, and must not lead with them.

## 2. Where ASVA is different

We found no evidence that CredFlow, Takkada or Kenso **read what the customer
writes back and act on it**. Not proven either way: Lakshya should take a trial of
each and reply "kal bhej dunga" to a reminder to see what happens.

ASVA already does, and since 5 Nov does it without annoying anyone:
- reads text, payment screenshots and (built, not deployed) voice notes;
- a promise pauses that customer until the date; a "paid" pauses for grace;
- a clear dispute pauses for 7 days, once a month;
- "I have already paid" and "I will pay on this date" on the pay page;
- never replies in the owner's voice; sends from the owner's own number;
- no reminder under Rs 100, none on festivals, worded against the due date.

## 3. The moat: reply-to-cash data

Every reply ASVA reads ends in an outcome: the money came by the promised date,
or it did not. Over months that becomes something no sending-only tool can
build: **what each customer's words actually mean**. Ramesh's "Monday pakka"
is kept 9 times in 10; Gupta's "dekhte hai" never is.

What it powers, all owner-facing, none of it sent to customers:
1. **Morning: "promises likely to break"** - three names worth a call today,
   in the existing morning checkpoint.
2. **Smarter holds** - a customer whose promises are always kept gets the full
   pause; one who never keeps them gets a short one.
3. **Fewer AI calls** - patterns that repeat become free preset rules, so the
   cost per shop falls as ASVA learns (it matters now that AI is capped).

Guard rail: learn patterns, never share one shop's customer with another.
Sharing how a named buyer pays other suppliers is credit information, which in
India needs an RBI-registered credit company.

## 4. Positioning

**One line:** *Tally sends reminders. ASVA listens.*

**Longer:** The only collections tool that reads every reply, so no customer is
chased after they have answered: a promise pauses them, a dispute pauses them,
"paid" pauses them, and the owner hears about each one on WhatsApp.

**Proof a buyer can check in a demo:** reply "kal bhej dunga", "bill galat hai",
or a voice note to a test reminder and watch the owner's phone.

**Why it sells:** distributors fear one thing more than late money: losing a
good customer by nagging. "ASVA listens" answers that fear; "sends reminders"
does not.

## 5. The wedge on top: GST-aware

The 180-day GST line (docs/PLAN-2026-11-05-next-level.md section 2) gives the
buyer a reason to pay that protects their own tax credit, and gives CAs a reason
to recommend ASVA. It is copyable, so it is a wedge for the CA channel, not the
moat. Waits on: buyer GSTIN sync from Tally (field to be tested on a real
TallyPrime), a CA's sign-off on the wording, a desktop release.

## 6. Later: the buyer network

A retailer who owes five ASVA distributors could see and pay all five from one
link. Two-sided, so the strongest moat of all, and a distribution loop (retailers
sell on credit too). It only works with density: one trade in one city first.
Not before the week-12 gate.

## 7. What to build for the moat, in order

**Status 6 Nov 2026: 1 to 4 are built and live** (b661faf, 936c646, site 1e8bbec). Only 6 promise outcomes exist yet, so 2 and 3 switch on as the 13 shops come back.

1. **Record an outcome for every reply** (paid within N days of the reply or
   not), not just for promises, which payment_promises already tracks.
2. **"Promises likely to break"** in the morning checkpoint, from those outcomes.
3. **Smarter holds** from the same numbers.
4. Website and llms.txt lead with "ASVA listens".
