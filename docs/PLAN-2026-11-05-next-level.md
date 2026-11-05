# The next level: GST-aware reminders, AI under control, nothing that annoys

**Date:** 5 November 2026. **Status:** proposal, waiting on Lakshya's go-ahead.

---

## 1. Corrections first

- **The "credit guard" is dropped.** It would have warned the owner when a bill
  for a risky customer appeared in Tally. A bill is made when the order is
  already done, so the warning comes after the goods have left. The check that
  matters is before the order, and it already exists: `CHECK <name>` / `SCORE
  <name>` on WhatsApp and the risk line on the party page. Make that the
  salesman's habit ("before taking an order on credit, send CHECK Gupta"); no
  build. Later, only if shops use Tally *Sales Orders*, the same check could run
  when the order is entered, which is before dispatch.
- **The MSME 45-day / Income Tax 43B(h) section in the Recovery file does not
  apply to most of our shops.** Since July 2021, wholesale and retail traders
  can register on Udyam only for priority-sector lending, not for the MSMED Act's
  delayed-payment rights, and 43B(h) follows those rights. Our customers are
  distributors, which means traders. Keep that section only for manufacturers
  and service providers; confirm with a CA.
- **ITC Shield stays a "no" as a separate product** (SYSTEM-2026-11-01.md item
  9: TallyPrime 7.1 already reconciles, Rs 999 competitors, small CA budgets).
  Section 2 uses ITC from the other side: the seller's.

## 2. The headline feature: the 180-day GST line

**The rule.** Under the second proviso to Section 16(2) of the CGST Act and Rule
37, a GST-registered buyer who has not paid an invoice within 180 days of its
date must reverse the input tax credit they claimed on it, with interest, and
can claim it back only after paying. Only the unpaid part is reversed.

**The feature.** ASVA knows every bill's date. About two weeks before a bill
turns 180 days, the next reminder that customer gets carries one extra line:

> Invoice 4021 (Rs 18,400) reaches 180 days on 12 Dec. Under GST, input tax
> credit on an invoice unpaid after 180 days has to be reversed. Paying before
> then keeps your credit.

**Why it takes ASVA a step further.**
- The reminder turns into something the buyer wants: it protects *their* money.
  Their accountant becomes the shop's ally, because CAs already push clients to
  clear invoices before day 180.
- It works for every GST-registered buyer, which the MSME rule does not.
- It gives CAs a reason to recommend ASVA ("it protects your clients' credit"),
  the prescriber channel the GTM doc already chose.
- No reminder tool we have looked at says this. Not verified across the market.

**Why it does not annoy.**
- No extra message in almost every case: one line inside a reminder that was
  going anyway. A separate message only if no reminder falls in the two weeks
  before day 180, and then once per bill.
- Only bills 150 to 180 days old, only the unpaid part, only buyers with a GSTIN.
- Fact, not threat: it says what the tax rule does, never what the shop will do.
  Never in a bill notice, never with a discount (that would make it marketing).

**What it needs.**
1. The buyer's GSTIN. ASVA does not store it today. The Tally agent reads the
   party ledger's GSTIN and syncs it to `clients.gstin` (migration). No GSTIN, no
   line.
2. A CA reviews the wording before it ships (the same gate as the Recovery file).
3. A shop setting, on by default for new shops, off for the 13 existing ones
   until they say yes.
4. The Monday digest: "3 bills cross 180 days this month (Rs 52,000). ASVA told
   those buyers."
5. On the official WhatsApp API: the reminder template already has the bill field;
   the 180-day line needs its own utility template variant, approved by Meta.

**Effort:** about 3 days of code plus the CA review.

## 3. AI usage, per shop, under control

**Today.** No per-shop limit anywhere. AI runs in about seven places: customer
replies, payment screenshots, owner plain-language commands, bill photos, the
phone app and the bot. Typed customer replies already try free preset rules first
(`reply_rules.match(text) or intent.classify(text)`), which settles the common
ones with no AI call.

**Plan.**
1. **Meter it in one place.** Every call already goes through `llm.generate`.
   Pass the shop and the feature, and count calls per shop per month in one table
   (the same atomic pattern as the message allowance).
2. **Rules before AI, everywhere.** Extend the preset rules from replies to the
   other entry points where a keyword answers it.
3. **Caps.** A monthly AI allowance per plan, plus a daily cap per customer, so
   one chatty or abusive customer cannot burn a shop's allowance. The numbers come
   from two weeks of metering, not guesses.
4. **When a cap is hit, never guess.** The message goes to the owner as "needs
   your eye", the same path ASVA already takes when the AI is down. Owner told at
   80%.
5. **Visible.** "AI used this month" in the app, next to messages used.

## 4. Voice notes, inside that budget

- Only from a known customer who still owes (already the rule for all replies).
- At most 60 seconds, at most 3 voice notes per customer per day, counted in the
  shop's AI allowance.
- One AI call that hears and classifies together, not two.
- Measure on about 20 real voice notes in the pilot before turning it on for all.

## 5. Built today, not deployed: the dispute pause

A clear dispute ("bill galat hai", "nill balance") pauses that customer for 7
days and tells the owner; nothing is sent to the customer. Once per customer per
30 days, so nobody can stall forever by typing "no dues". When the pause ends it
closes as "cancelled", so a fair complaint never lowers the customer's grade.
Commit 9c1aba7, 1,326 tests passing.

## 6. Order

1. Deploy the dispute pause.
2. AI metering and caps (the foundation; nothing new uses AI before it exists).
3. The 180-day GST line, starting with the GSTIN sync and the CA review.
4. Voice notes, inside the caps.
