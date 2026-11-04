# Pricing, message caps and add-ons, and the launch video - design

**Date:** 5 November 2026. **Status:** pricing and website decided and published;
caps/add-ons and video awaiting approval of this spec before any product code.
**Model:** `docs/models/annual_plan_model.py` (self-checking, all guards pass).

## 1. Decisions

| Item | Decision |
|---|---|
| Lite | Rs 7,999 a year + GST, 500 WhatsApp messages a month, up to 100 active debtors |
| Collect | Rs 10,999 a year + GST, 1,500 a month, up to 250 |
| Recover | Rs 14,999 a year + GST, 3,000 a month, up to 500, multi-company |
| Add-on | Rs 399 + GST for 1,000 messages, used after the monthly allowance, valid until renewal |
| Trial | 15 days, full features, capped at 500 messages (`settings.trial_days = 15`, done) |
| Resellers | Rs 2,999 setup on every tier, paid by the shop to the reseller, + 10% of every yearly payment |
| Existing customers | keep their current price |
| Billing | ASVA pays for messages through a Meta Multi-Partner Solution; each shop keeps its own WhatsApp account |
| Basic email-only tier | **not offered** (section 2) |

Margins (expected use, 3 messages per debtor per month): direct 71-73%; through
a reseller 61-63% over three years; every tier still profitable if every shop
sends its full allowance at the higher partner markup.

## 2. Approaches considered

**Reseller share** - first-year share against the lowest 3-year partner margin:
20% gives 57%, 15% gives 59%, **10% gives 61%**. Chosen: 10% every year, with the
Rs 2,999 setup as the upfront reward (Rs 3,799-4,499 at signing).

**Entry tier at Rs 3,999:**
- *Email-only (like CredFlow Lite)* - rejected. ASVA's own homepage says emailed
  bills are mostly never opened; reply handling, the thing people pay for, does
  not exist over email; ASVA has no customer email sending to build on; and it
  keeps 11% at today's ~15 shops (59% at 100 shops). Takkada's entry plan sends
  WhatsApp, so email would not even match the competitor it copies.
- *Small WhatsApp starter* - possible later, if trials show price is the reason
  shops do not buy.
- **Chosen: no extra tier now.** The barrier-free entry is the free Money Stuck
  Report plus the 15-day trial.

**Billing route** - Tech Provider alone (the shop pays Meta: not bundled),
ASVA-owned accounts (one policy flag stops every shop), **Multi-Partner Solution**
(chosen), become a Solution Partner (later, at volume).

## 3. Message caps and add-ons

### What exists
`app/services/whatsapp.py` already stops customer sends at
`PLAN_LIMITS[plan]["messages"]` per month (`limit_reached`), and each plan has a
daily cap (50 / 100 / 150).

### Units
1. **Plan version per shop.** `businesses.price_version` (`2026-10` monthly, `2026-11`
   yearly). Limits and prices are looked up by (plan, version), so new prices
   never re-price an existing shop.
2. **Allowance.** `2026-11` limits: 500 / 1,500 / 3,000 messages a month.
3. **Add-on balance.** Table `message_addons(business_id, messages_left,
   expires_on, paid_ref)`. Spent only after the month's allowance; expires at the
   shop's renewal date.
4. **Counter.** Only customer-facing sends count: bills, reminders, promise
   follow-ups. Owner messages (digest, alerts, assistant replies) come from ASVA's
   own number and do not count.
5. **Alerts.** WhatsApp the owner once at 80% and once at 100% of the allowance,
   with a one-tap add-on pay link.
6. **Trial cap.** 500 messages for the whole trial.

### Flow
send request -> customer-facing? -> under monthly allowance? send -> else add-on
balance > 0? decrement and send -> else stop with `limit_reached`, alert the owner
once that day.

### Buying an add-on
Owner taps the link in the alert -> pays Rs 471 (Rs 399 + GST) -> the operator
confirms the payment in /ops (as renewals are confirmed today) -> 1,000 messages
are added. Automatic confirmation comes with the payment gateway, later.

### Errors
- The counter and the add-on decrement happen in one update, so a crash cannot
  send without counting.
- If the database is unreachable, the send is held, not sent uncounted.
- An add-on bought on the last day of the year rolls into the renewal.

### Tests
Allowance boundary (499 / 500 / 501); add-on spent only after the allowance; add-on
expiry; owner messages never counted; 80% and 100% alerts fire once; trial cap;
a `2026-10` shop keeps its old limits and price.

### Also needed before the new prices reach a paying shop
Trial-end and renewal messages (`jobs/subscription_check.py`,
`services/subscription.py`) quote "Rs X a month" from `PLAN_LIMITS`; they must
quote the shop's own version (yearly for `2026-11`).

## 4. The video

### Approaches
- **A. One "day with ASVA" film, 2 to 3 minutes** - every feature in the order a
  shop lives it. Best for the website, YouTube search and resellers.
- **B. Ten 20-second feature shorts** - one feature each, for WhatsApp Status,
  Reels and Shorts.
- **C. Founder talking to camera** - trust, but shows nothing working.

**Chosen: A, recorded once, then cut into B.** Plus a separate 4-minute setup
video for self-serve shops and resellers.

### The film, scene by scene (Hinglish voice, English subtitles)

| # | Scene | Shows | Line |
|---|---|---|---|
| 1 | 9:00 am, desktop app opens on **Today** | chase list, outstanding, collected | "Subah ASVA khulta hai. Aaj kisko yaad dilana hai, sab yahin." |
| 2 | **Reminders**, morning check | the list before sending, holding one party | "Jo pay kar chuka hai, use rok do. Ek tap." |
| 3 | A bill made in Tally | the customer's phone gets the bill with the Tally PDF | "Bill bana, customer ke WhatsApp par pahunch gaya. Aapke number se." |
| 4 | Reminder arrives | one message, all open bills, pay link | "Ek message, saare bills, ek pay link." |
| 5 | Customer taps the link | pay page: UPI button, QR, bank details, part payment | "Link khulta hai. UPI, QR, bank, sab ek jagah." |
| 6 | Customer replies "5 tareek ko bhej dunga" | **Parties**: promise logged, reminders paused | "ASVA samajhta hai. 5 tareek tak koi reminder nahi." |
| 7 | Customer sends a payment screenshot | **Payments**: matched to the party and bills | "Screenshot aaya, amount pehchana, sahi party ke saamne." |
| 8 | Owner confirms | receipt voucher appears in Tally | "Ek tap, receipt Tally mein." |
| 9 | Owner's WhatsApp: LIST, CASH, SCORE | the assistant answering | "Jab chahe, WhatsApp par poochho." |
| 10 | **Reports** | money stuck, aging, cash coming in, report card, grades | "Paisa kahan atka hai, kaun time pe deta hai, sab dikhta hai." |
| 11 | Phone app | chase list, one-tap call | "Dukaan se bahar ho? Phone par bhi." |
| 12 | 8:00 pm, evening summary on WhatsApp | who paid, who to call tomorrow | "Shaam ko ek message. Kal ka plan ready." |
| 13 | End card | price, messages included, free report | "15 din free. WhatsApp messages included. tryasva.com" |

### Rules
- Record on a **demo Tally company with made-up parties** - never a real customer's data.
- Every scene must be the real product, not a mock-up.
- No discount offers or legal threats on screen (keeps WhatsApp templates utility).

### Tools and output
OBS for the screen, a second phone recording the customer's side, CapCut to edit.
Outputs: the film (website hero, YouTube "Tally payment reminders on WhatsApp,
automatically"), ten shorts cut from scenes 3-12, the setup video. Add the film to
the homepage with `VideoObject` schema.

## 5. Website (done 5 Nov)
Pricing, messages included, Rs 399 add-on, 15-day trial, Rs 2,999 partner setup,
"Every plan includes", feature, AI and dashboard sections on the homepage,
`/partners`, `/free-report`, `/payment-reminder-templates`, `llms.txt` with
short answers. Brand-neutral differences ("most reminder tools").

## 6. Self-review
- No placeholders. Section 3 is the only part needing code, and it waits for approval.
- Consistency: prices, caps, trial and reseller terms match the model, the website
  and `PLAN-2026-11-05-bundled-messaging.md`.
- Scope: section 3 is one implementation plan; the video is a separate task.
