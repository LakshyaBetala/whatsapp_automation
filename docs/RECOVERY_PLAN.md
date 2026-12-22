# Voice and recovery: the plan (22 Dec 2026)

We stop being a jack of everything. ASVA masters two things:

1. **Tally Voice.** Anyone runs Tally by speaking, even a person who never learned Tally.
2. **Recovery.** Money owed to the shop comes back sooner, without the owner chasing anyone.

Everything else (order desk, analytics screens, website polish) waits until these two are the best in India.

## Why these two, in India

- Labour is cheap here, so "replace the billing boy" is not the pitch. A ₹15,000 operator is fast on the keyboard.
- What is scarce: (a) the owner can't read his own books without the one Tally person, and (b) about
  ₹7 to 8 lakh crore is stuck in late MSME payments, with an average wait of 73 days.
- Voice fixes (a): the owner and untrained staff talk to Tally directly. Recovery fixes (b). Both are worth money
  every single day, so they become habits.
- The demo guest said it himself (22 Dec log): someone who bought Tally but doesn't know it can, after one setup,
  run all of Tally by voice, and "it could be a big hit".

## The big idea: every debtor is someone else's creditor

A distributor sells to retailers on credit. Those retailers sell to their own customers on credit. So every reminder
ASVA sends lands on the phone of **another business that also has money stuck in credit**.

That makes the reminder itself our best salesman:

1. Shop A's customer B gets a reminder. It is polite and clear, and paying takes one tap: part payment, "I'll pay
   on the 5th", or "I already paid".
2. B pays, or promises, and sees the line: "Your customers buy on credit too? Start free."
3. B signs up, and is credited to A (`referred_by`). B's reminders now reach C, D and E.

Every shop we add brings its own customers into the funnel. No ads, no sales team. The loop works only if the
reminder experience is good enough that B wants it for himself, so customer experience is the growth engine.

**Built today:** the invite on the pay page, and sign-up that remembers which shop's reminder brought the new shop.
**Next:** reward A when B connects Tally (for example 250 free WhatsApp messages), and tell A: "Mehta Traders started
ASVA from your reminder".

## How we make money come back sooner (what nobody else combines)

Everyone sends reminders. The difference is everything around the reminder:

| Lever | Why it works | Status |
|---|---|---|
| Pay page: part payment, pick a pay date, "already paid" | Removes the excuse and the friction; kisht is how Indian trade pays | Live |
| Timed to the customer's own pay day | Learned from their past receipts in Tally; arrives the day before they usually pay | Live |
| Promise tracking | "I'll pay on the 5th" pauses reminders, then follows up if the money doesn't come | Live |
| **Unread follow-up** | A reminder that reached the phone (two grey ticks) but wasn't opened gets one more, 2 to 4 days later | **Built today** |
| One bill, one curve, gentle tone | Never spams; spacing grows with the credit term | Live |
| Monthly "₹X came back" report | Proof the owner can screenshot; renews the subscription | Live |
| Owner by voice: "Gupta ko yaad dilao" | Recovery is one sentence away while working in Tally | Live |
| "This bill is wrong" on the pay page | Disputes are a silent cause of non-payment; surface them to the owner the same day | Next |
| AI voice call for long-overdue parties | A polite call in Hindi or Tamil after WhatsApp and email fail; paid add-on, daytime only, with opt-out | Later |

### The recovery engine: one step past everything on the market

Other tools schedule reminders. ASVA decides **the next best step for each customer, every morning**, from what that
customer actually did, and climbs a ladder only when the step below has failed:

| Step | When | Who does it | Status |
|---|---|---|---|
| 1. Email reminder with the pay page | Every overdue party, on the schedule | ASVA, free | Live (free tier built today) |
| 2. WhatsApp reminder, timed to their pay day | Paid shops | ASVA | Live |
| 3. One follow-up if it reached the phone but wasn't opened | 2 to 4 days after | ASVA | Built today |
| 4. Promise tracking, and a call alert when a usually-broken promise is due | They picked a date | ASVA, then the owner | Live |
| 5. "Not answering any reminder: call them yourself" | 3+ reminders, 2+ reached, no reply, no payment, no promise | The owner (morning message) | Built today |
| 6. Visit task for the salesman who owns the party | After the owner's call list | Salesman app | Next |
| 7. AI voice call in their language | Long overdue and silent | ASVA, paid add-on | Later |
| 8. Formal letter | Only when the owner says LETTER | The owner | Live (never automatic) |

Every step is proven with a holdout, so we can say how many days sooner people paid.

### Unread follow-up: the rules (so it never nags)

- Only if the last reminder **reached the phone** but wasn't opened. One tick means the phone is off, and a repeat
  won't help.
- Only for customers who **have opened our reminders before**. Many people switch blue ticks off, and without this
  check they would get every reminder twice.
- **Once per reminder.** Never a follow-up on a follow-up.
- Holds, promises, pay-day timing, daily caps, off days and send hours all still apply.
- Code: `reminder_sweep.unread_nudge_due`, ticks via `wa_service` → `POST /webhooks/wa-status`.

### Proving we double the chance of payment

Your target: if a bill had a 20% chance of being paid in 50 days, we make it 50% in 30 days. We prove it, we don't
claim it:

- Measure per shop: days to pay, and the share of overdue bills paid within 7 days of a reminder.
- Keep a small random **holdout** (for example 10% of parties never get the unread follow-up) and compare. That
  number becomes the sales line: "Parties paid N days sooner with ASVA."
- Built (22 Dec night): **"Paid within a week of an ASVA reminder: Rs X from N customers"** on the report card and
  the phone's home. Only that money is called ASVA's; the old card called every receipt "money ASVA helped bring
  back", which one sceptical trader would catch and stop trusting us. A holdout of base reminders is NOT done: no
  owner accepts "we did not chase 10% of your customers". A holdout is fine only for the extra steps (unread
  follow-up, silent list), where it costs the owner nothing; build that once 5+ shops send daily.

## Free and paid (pay for what you use)

**Free forever, and it has to feel crazy good:**
- Reminders by **email**, on the full schedule, with the pay page. Built today: a shop past its trial or plan keeps
  email reminders instead of stopping. Needs the server's mail service (SES) set up before it really sends.
- Ask Tally anything by voice: dues, stock, sales, a party's ledger.
- The pay page itself, and the monthly "₹X came back" report.

**Paid, bought as needed. No big payment up front:**
- WhatsApp message packs (today 1,000 for ₹399, good for a year). Suggest adding a small first pack, such as
  250 for ₹99, so starting costs less than a cup of tea a day.
- Voice bills and entries in Tally (commands a month, plus refills).
- Salesman app, unread follow-up on WhatsApp, AI calls later.

The owner should always see "this month ₹X came back" next to "you spent ₹Y", so paying feels like getting money
back, not spending it.

Prices are your call; the structure above is the recommendation.

## Voice: reliable before it is wide

The demo showed that people forgive slowness but not failure. Rules from now on:
- Every command's success rate comes from the logs. A command is shown in demos and sales only at 95% or more.
- Never ask a question the screen already answers. Today: the bill date is no longer asked (it is today's;
  "20 December" still changes it).
- When something goes wrong, say what to do, never a false "not found".

**Fixed today from the demo log:**
- A company closed in Tally by hand is followed. DEMO_X customers were "not found" against RISHAB's cached list.
- The hotkey passes Windows' focus permission to the voice, so Tally can come forward ("Switch to Tally" in the demo).
- No "Which date?" question; the bill opens with today's date and the customer filled in.
- "date today and 40 watt bulb 20 at 70" sets the date and keeps the items (the items used to be lost).
- "Gupta ka bill reference number 028" is no longer read as "open bill 028".

**Next for voice:** answers under 2 s; Infinity mode that ignores side conversation; filling Tally's Reference box
even after the customer (needs a live Tally to test); a success-rate report per command from shipped logs.

## Build order

1. Done today, local, tests pass: the voice fixes above, unread follow-up, credit-chain invite, `referred_by`
   (migration 077), free email reminders after the plan.
2. Your test on this PC, then deploy (needs your approval): ASVA server, migration 077, and a restart of the shop
   WhatsApp processes so read ticks start flowing.
3. Done 22 Dec night: honest "within a week of a reminder" proof; pay page "The amount is not right" (a one-tap
   dispute: reminders pause, owner told on day one); morning "who owes you" card in the voice window.
4. Referral reward and the "started from your reminder" message.
5. Holdout for the extra steps only, once 5+ shops send daily.
6. Small first message pack; set up SES so free email works.
7. AI voice calls (paid), after 1 to 6 are proven on your father's shop and 5 to 10 pilot shops.

## How to test locally

- ASVA: `.venv/Scripts/python.exe -m pytest -q test_read_ticks.py test_signup.py test_pay_page.py`
- Pay page invite: open any reminder's pay link after deploy; the "Your customers buy on credit too?" card sits
  under the payment card.
- Voice: with Tally open on a company, say "Gupta Stores ka bill banao 2 ceiling fan at 1800". The bill should open
  with today's date and the customer, with no date question.

## 22 Dec night: what the market research changed (sources in the research notes; vendor claims, unverified)

- **Competitors** (CredFlow, Takkada, Vyapar, OkCredit, Khatabook, Tally's own WhatsApp add-on at Rs 1,300/yr + Meta
  fees) all sell reminders. None combines Tally voice, customer replies understood, a pay page that takes a date or
  a dispute, and owner-approved escalation. AI collection callers (Skit, Gnani, Vodex) sell to lenders, quote-only.
- **Legal levers are narrower than we hoped.** The MSMED 45-day rule, 3x-bank-rate interest, Samadhaan/ODR and the
  43B(h) tax hit on the buyer protect only Udyam-registered micro/small manufacturers and service providers;
  traders and distributors (most Tally shops we sell to) are mostly not covered. So legal is a gated extra for the
  shops that qualify, never the headline. The headline stays: reminders that arrive on their pay day, a pay page
  that makes paying or promising one tap, and the owner told the moment someone goes silent or disputes.
- **No public Indian evidence** on what timing, language or channel works on debtors. Our own sends, ticks,
  replies and receipts are the only dataset; that is the moat, so every send and outcome must keep being logged.
- **Costs**: WhatsApp utility ~Rs 0.115/msg (+BSP, GST), marketing ~Rs 0.86; SMS ~Rs 0.12-0.22 + DLT setup;
  email ~free. AI calls ~Rs 4-6 per connected minute (vendor claim).

### AI voice calls: the decision
Paid add-on, step 7 of the ladder only: a customer 45+ days late who ignored 3 delivered reminders and has no
promise. The owner approves each call in the morning list (never automatic). The call: shop name, amount, "when can
you pay?", the date said becomes a promise exactly like the pay page; a dispute becomes a dispute. Hindi/Tamil/
English. At ~Rs 5 a call against a Rs 20,000 due it pays for itself if one in a hundred calls brings money a week
sooner. Not built yet: it needs a telephony account in the owner's name (the user signs up; Claude never creates
accounts), and steps 1-6 proven on 5 pilot shops first.

### Where I disagree with the earlier plan
- Do not lead demos with bill-making by voice. Lead with the morning card and two instant answers; bills are
  the second act once they trust it.
- Do not promise "20% to 50%" anywhere public until the within-a-week number from 5 shops backs it.
- Do not add more add-ons until one shop besides your father's pays for reminders.
