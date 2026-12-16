# ASVA Managed: collections run by ASVA plus a trained student, paid on results

Date: 12 December 2026. Status: plan only. Nothing here is built, sold or signed yet.

## 1. The offer in one line
"Your overdue bills get chased every day by ASVA and your own account manager. You pay ₹3,000 a month plus 1% of the overdue money that comes in, capped. If we don't bring in at least ₹2 lakh of overdue money in month 1, the ₹3,000 is refunded."

## 2. What ASVA already has (read from the code, 12 Dec)

| Feature | Status | Student uses it for |
|---|---|---|
| Tally read over the XML port, via the desktop agent | live | checking the sync is fresh every morning |
| Reminders and new-bill notices on WhatsApp, with a cadence | live on Baileys; Cloud API built but OFF until Meta verification | watching delivery and fixing failed numbers |
| /pay page with UPI intent and QR, part-payment | live | nothing; the money goes straight to the shop |
| "Already paid" / screenshot -> pending_receipts -> owner confirms -> desktop writes the Receipt into Tally (FIFO) | live | checking each claim (amount, UTR, date) before the owner's one tap |
| Promise to pay (payment_promises): chasing paused until the date, then kept or broken | live | logging promises from calls |
| Dispute pause, festival days, no reminders under ₹100 | live | marking disputes |
| Pay-day timing (rhythm.py), customer scorecard, risk | live | choosing whom to call this week |
| Owner-approved escalation letters (never automatic); Limitation Act runway (legal.py) | live | preparing letters for the owner to approve |
| Proof, monthly report card, Monday digest | live | the weekly owner report |
| Command Center /ops | live, but ONE admin key that sees every shop | NOT usable by students as it is |
| Order Desk (WhatsApp orders -> owner Confirm/Fix -> Tally Sales Order) | built on branch `order-desk`, 72 tests, never run on a real shop | onboarding (teaching 20 past orders), weekly item-word cleanup |

## 3. What must be built before the first managed shop
1. Student logins in /ops scoped to assigned shops, with every action logged by name. Never direct database access (Supabase has no RLS on the old tables).
2. A call log: one outcome per call (promise with date / dispute / wrong number / no answer).
3. The monthly fee statement (formula in section 4), with a 5-day owner dispute window.
4. Billing: a UPI AutoPay mandate through Razorpay or Cashfree.
5. The Cloud API switched on: Meta business verification needs the LLP and a GSTIN.
6. Documents: shop agreement, updated privacy page and SHOP_DPA, student internship agreement and NDA.

## 4. The fee formula (counted only from Tally)
A receipt is **counted** when all of these are true:
- It is a Receipt voucher dated in the month, allocated FIFO by ASVA to a bill (`payments.py`, `receipts_queue.py`).
- On the receipt date, that bill was past its due date (`due_date` already includes the party's credit period).
- In the 60 days before the receipt, ASVA sent that party a reminder or the student logged a call.
- The bill was not marked disputed and the party was not on the owner's do-not-chase list.

Not counted: advances and on-account amounts, credit notes, journal adjustments, cash sales, bills not yet due.

**Monthly fee = ₹3,000 + 1% of counted receipts, capped at ₹12,000, plus 18% GST.**
- The cap is ₹12,000, not ₹20,000. With GST the maximum is ₹14,160, so one UPI AutoPay debit stays under the ₹15,000 limit that needs no fresh approval. The RBI pre-debit notice, sent 24 hours before, is the owner's chance to dispute.
- Month 1: the ₹3,000 is refunded if counted receipts are under ₹2,00,000.
- If the owner stops entering receipts: the shop agrees to enter receipts in Tally within 7 days. Any overdue bill that closes by a voucher type other than a Receipt or a goods-return credit note is flagged to Lakshya.

## 5. Unit economics (per shop per month, before GST)

| Cost | ₹ |
|---|---|
| Student stipend share (₹1,250 base + ₹500 if the shop's fee is paid and the owner rates 4/5 or above) | 1,750 |
| Backup student retainer (₹2,000 per 16 shops) | 125 |
| Calling SIM (₹200 per student) | 50 |
| WhatsApp Cloud API (about 1,500 utility messages at ₹0.115 + GST; ₹0 if the shop pays Meta directly) | 250 |
| AI (Gemini) | 150 |
| Server, Supabase Pro, domains (about ₹4,000 a month for 16 shops) | 250 |
| AutoPay fees | 20 |
| **Direct cost** | **about 2,600** |
| Reserve for disputes and non-payment | 5% of revenue |

| Case | Counted receipts | Fee | Margin per shop |
|---|---|---|---|
| Conservative | ₹2 lakh | ₹5,000 | about ₹2,150 |
| Base | ₹5 lakh | ₹8,000 | about ₹5,000 |
| Strong | ₹9 lakh or more | ₹12,000 (cap) | about ₹8,800 |

- The ₹3,000 fixed fee alone covers the direct cost, so a shop never runs at a loss.
- At ₹1,000 fixed, each shop would lose about ₹1,600 a month before the 1%.
- ₹1 lakh a month for Lakshya takes about 47 shops (conservative), 20 (base) or 12 (strong).
- Not counted: Lakshya's own time, sales effort, and partner commission (10% to a CA or Tally partner cuts margin by ₹500-1,200 per shop).

## 6. Students
- **Agreement:** a paid internship for 3 months (stipend, certificate, LOR), signed with the Almmatix intern signing kit plus NDA, IP assignment and data-protection terms. After 3 good months they move to a contractor agreement as "Account Lead", paid per shop. Adarsh to confirm TDS treatment.
- **Load:** 4 shops, about 35-40 minutes per shop a day, which is 2.5-3 hours. 5 hours a day is not realistic during college terms.
- **Cover:** 1 backup per 4 students (16 shops). The backup shadows each shop once a month. Exam dates are declared when they join, and leave needs 7 days' notice. During cover, that shop's daily pay goes to the backup.
- **Recruiting:** from DoItForMe, with a paid trial task (₹500): clean a dummy Tally overdue list and write 3 call notes. Keep the top 20%.
- **Training:** 3 days. Day 1: ASVA screens and fee rules. Day 2: shadow Lakshya on a real shop. Day 3: the call script, role-played. Then a weekly QA sample by Lakshya.
- **Daily routine (per shop):**
  1. Sync and delivery check.
  2. Fix failed numbers.
  3. Triage replies, promises, disputes and "already paid" claims.
  4. Check pending receipts for the owner's tap.
  5. Make 5 polite calls (top overdue by pay-day timing) and log them.
- **Weekly and monthly:** a Monday 3-line report to the owner; the fee statement each month.
- **Never:** touch money, confirm anything for the owner, threaten, call outside 10:00-19:00, or record calls.

## 7. Selling
- **Who:** distributors and wholesalers on Tally with ₹25 lakh+ outstanding, 60+ credit customers, an accountant who enters receipts weekly, and an owner who dislikes calling.
- **Market context:** about ₹8.1 lakh crore is stuck in delayed MSME payments (Economic Survey 2025-26); Tally says 2.7 million businesses use it. The size of the target segment is unknown.
- **Channels, in order:**
  1. Rishab and the 13 old shops.
  2. CAs through Adarsh: CAs see their clients' receivables.
  3. Tally partners, with a recurring commission.
  4. Distributors posting jobs for a "collection executive".
- **Pitch:** "Send your overdue list; we show you, on your own data, what we would chase this month." This sells against hiring a collection person, not against CredFlow.
- **Trust:**
  - A named account manager and a WhatsApp group (owner + student + Lakshya).
  - The owner approves everything, and money never touches us.
  - The Monday numbers, and the month-1 refund.

## 8. Order Desk and a stock workflow
- **Order Desk:** not in phase 1. It has never run on a real shop, orders need answers within minutes while a student works 3 hours a day, and it doubles training. Phase 2: offer it as an add-on to managed shops that ask, with the student doing setup and the weekly item-word cleanup. The owner keeps Confirm.
- **Full stock workflow:** no, not now. Tally, Busy, Marg and Vyapar already do stock. Only reconsider once 10+ paying shops ask for something specific.

## 9. Phases and kill gates

| Phase | When | Done when | Kill if |
|---|---|---|---|
| 0. Prerequisites | to 31 Dec | Cloud API live, student console, fee statement, documents, 2 students trained | Meta verification blocked past 15 Jan |
| 1. Pilot | Jan to Feb | Rishab + 2 win-back shops managed | fewer than 2 of 3 pay the month-2 fee, or delivery under 95% |
| 2. One cell | Mar to May | 16 shops, 4 students + 1 backup, partner channel | student time over 45 min per shop per day after month 2, or margin per shop under ₹1,500 |
| 3. Scale | from Jun | more cells; Order Desk add-on | |

## 10. Risks
- **WhatsApp policy:** messages must stay first-party payment reminders from the shop. Never present the service as a debt-collection agency on WhatsApp (verify against Meta's policies).
- **Owners not entering receipts** (section 4), and owners refusing a percentage of their own money.
- **Students:** leaving at exam time, data leaks, careless calls.
- **Data protection (DPDP):** the shop is the data fiduciary; Almmatix and the students are processors. Students get least access.
- **Concentration:** month 1 clears the old backlog, then counted receipts fall.
- **Cash flow:** the shop pays at month end, while students are paid monthly.
