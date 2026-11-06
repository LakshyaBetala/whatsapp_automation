# The moat, the ranking plan, and the phone app check

**Date:** 6 November 2026. **For:** Lakshya. **Status:** backend 36fa0aa + 15f2b2a deployed 6 Nov;
site dec4606 + 1a4a211 waiting on the Cloudflare login (KIT step 0). Everything
to paste or send: `KIT-2026-11-06-inbound.md`.

Competitor facts come from a research pass on 6 Nov 2026. Labels: **seen** (read
on the vendor's own page), **claim** (vendor says so, untested), **unverified**.
WebSearch is US-biased, so the ranking notes are indicative, not Google India.

---

## 1. Where ASVA stands today

- **Invisible.** ASVA showed up for none of 10 buyer searches tried
  ("tally whatsapp payment reminder", "payment reminder software india", ...).
- **Takkada owns the content.** It has about 210 blog posts since August, roughly
  two a day, and "Takkada vs X" pages against eight rivals (seen).
- **Takkada is closer than our moat doc thought.** It has a daily brief of
  promises due and missed, plus a "Habits" tab (claim). Its promises are logged by
  hand or by its AI calls, not read from WhatsApp replies.
- **Nobody else reads WhatsApp replies on its own.**
  - CredFlow, now sold as CredFloat, lists its AI customer assistant as "Coming
    Soon" (seen).
  - TallyPrime's own WhatsApp cannot schedule a message, and replies land in an
    inbox for a person to read (seen, Tally help).
  - The closest thing found is a Rs 40,000 custom build that *suggests* a date
    for a person to confirm.
- **Prices (yearly, + GST).**

  | Tool | Price | Sending from the owner's own number |
  |---|---|---|
  | ASVA | Rs 7,999, messages included | Every plan |
  | CredFloat | Rs 14,999 with WhatsApp | Rs 19,999 plan only |
  | Takkada | From Rs 4,500 | Paid add-on |
  | Kenso | From Rs 19,999 for 50 buyers | Not stated (site may be pre-launch) |

- **The "collection software" searches belong to lenders and debt-collection
  agencies.** That confirms the rule: never position as debt collection or
  recovery. Win the Tally-specific searches instead.

## 2. The moat feature: ASVA knows each customer

**What it is.** Two facts about every customer, from two sources:

| Fact | Source | When it starts working |
|---|---|---|
| **When they pay**: "1st to 7th of the month", "Mondays" | Their receipts in Tally | Day one. The first sync brings the financial year from 1 April |
| **Whether their word holds**: kept 4 of 5 promises | Their WhatsApp replies, checked against Tally receipts | Grows with every reply |

**Why it is a moat and not just a feature.**
- **Pay day:** copyable. Anyone with a Tally sync can read receipt dates, and
  Takkada's Habits tab may already show something like it (not checked).
- **Their word:** needs reply reading, which nobody else does. Every reply ASVA
  reads becomes data a sending-only tool never collects, and the record gets
  better the longer a shop stays.
- **Together:** the pay day makes ASVA useful from day one. The promise record is
  what makes it hard to leave. Both stay inside one shop: never shared across
  shops, which would be credit information.

**Built today (36fa0aa, not deployed):**
- `services/rhythm.py` reads each customer's pay pattern from their receipts.
  It needs 6+ payment days across 3+ months, with 60% of them inside the
  pattern, or it says nothing.
- The phone app's party page shows "How they pay": the pay day, how many
  payments it is based on, and the reliability grade with its reasons.

**The part that acts on it: pay-day timing.** You approved it on 6 Nov; built in
15f2b2a. `PAY_DAY_TIMING=false` switches it off without a deploy.
- **What it does:** when a reminder is due and the customer's pay window opens in
  2 to 6 days, it waits. It goes out the day before the window, and is never
  delayed more than 6 days.
- **Why it is small:** the reminder sweep already moves a reminder to the next
  day without stacking (that is how weekly off-days work).
- **What it buys:** fewer messages per rupee collected, and reminders that land
  when the customer has the money. That is the "don't annoy" promise made
  measurable.
- **How to measure:** money received within 7 days of a reminder, for customers
  with a pattern against those without.
- **Cost:** about a day of work and one query per sweep.

**Later, on the same data:**
1. The morning message names whose pay week starts today.
2. The free Money Stuck Report shows pay days. It needs a receipts export as well
   as the outstanding export it reads today.

## 3. Plan to be the tool Tally distributors find and recommend

Order matters. This fits the week-12 gate (29 Jan 2027: prove India, win back
the 13 shops). Nothing here needs ad spend.

### Weeks 1-2: be accurate and findable

| # | What | Who | Status |
|---|---|---|---|
| 1 | Comparison page with checked facts, sources and "tell us a mistake" | Claude | Done, dec4606, waiting to publish |
| 2 | Three head-to-head pages: ASVA vs CredFlow, vs Takkada, vs TallyPrime WhatsApp. Each one table, sourced and dated | Claude | Built: /asva-vs-credflow, /asva-vs-takkada (site 1a4a211), waiting to publish |
| 3 | The guide "TallyPrime WhatsApp payment reminders: what it can and cannot do". Tally's FAQ is the source. Target searches: "tally whatsapp payment reminder", "outstanding payment reminder tally" | Claude | Built: /tallyprime-whatsapp-reminders (1a4a211), waiting to publish |
| 4 | llms.txt and FAQ: add the sourced comparison facts so AI answers cite them | Claude | Done in llms.txt (1a4a211) |
| 5 | Listings on SoftwareSuggest (its "Tally Mobile Apps" list has 5 products), Techjockey (AR, startups), Capterra.in (AR) and Slashdot/SourceForge (AR India). Claude writes the copy; you create the accounts | Lakshya | Copy ready in `KIT-2026-11-06-inbound.md` |

### Weeks 2-6: proof that others repeat

| # | What | Who |
|---|---|---|
| 6 | **Reviews.** Leaders in these directories have 1 to 13 reviews, so 10 real ones puts ASVA at the top. Ask the paying shop and each won-back shop. Never seeded or paid | Lakshya |
| 7 | **A 60-second Hindi demo:** a customer replies "kal bhej dunga" or sends a voice note, and the owner's phone shows it is paused until the date. Claude writes the script and shot list | Both |
| 8 | **Pitch the demo to Tally educators** who rank for these searches: Tally Guruji (78K views on the query), Accounts Advice (48K), SK Learning (15K). Also Tally partners already on YouTube (Growth Partners, The software solutions) and Tally's Tally Anchors creator program | Lakshya |
| 9 | Email the author of AI Accountant's "Tally WhatsApp" article. It says its own bot does not send reminders, so ASVA is the missing answer | Lakshya |

### After the gate: the channel that scales

| # | What |
|---|---|
| 10 | Recruit 3 to 5 authorised Tally partners. Only partners can list on TallyShop, inside TallyPrime. Takkada pays recurring commission and does a partner's first 3 installs, so match the installs and state the percentage plainly (today: Rs 2,999 setup to the partner + 10%) |
| 11 | **"Reminder sent with ASVA" on the customer's pay page.** You approved it on 6 Nov; built in 15f2b2a. The link carries `?ref=pay` so these visits can be counted. A small footer line on the page every debtor opens to pay. Many debtors are retailers who sell on credit too, so each paid reminder is a free impression to the next buyer. The page credits ASVA nowhere today |
| 12 | A free tool: "Tally outstanding to a WhatsApp statement from your own number", one click, with reply reading as the upgrade. Fast2SMS ranks on Tally searches with exactly this kind of free plugin. The free report page is its home |

### What not to do

- No "debt collection", "recovery agent" or "credit control" keywords.
- No fake or paid reviews. One found out sinks every listing.
- No claim about a rival without a dated source. "Not shown" is not "no".
- No ads before the gate. There is nothing to measure them against yet.

### How we know it works (check weekly)

- Search Console impressions and clicks for the targets in rows 3 and 2.
- Directory profile views and review count.
- WhatsApp "I want to try ASVA" messages, tagged by the page they came from.
- Trials started, and trials that pay.

## 4. Phone app check: everything the chat did

Checked every owner command against the phone app, in a browser at 360px, on
realistic data with long trade names. No JavaScript errors, no page wider than
the screen.

| Chat command | On the phone | Before today |
|---|---|---|
| LIST, CHECK | Parties tab, party page | OK |
| STOP / START, EXCLUDE / INCLUDE, TERMS | Party page switches and Change | OK |
| REMIND name | Remind on Today rows and the party page | OK. Hidden now while the party is on hold |
| REMIND TOP / OLDEST (bulk) | One tap per party, deliberately | Not built on purpose: a mass send is the annoyance and the WhatsApp-ban risk |
| PAID, BILL, photo bill | Payment received, Add a bill, Read a bill from a photo | **Fixed:** the photo bill now shows and checks the number; party names match exactly first; a failed save says so |
| HOLD / OK (morning list) | "Going out today", Hold | OK |
| PROMISES, CHASE name | Money, "Waiting on them" | **Fixed:** a questioned bill showed as "On promise". It now reads "Questioned a bill, paused until..." |
| RECOVERED, CASH, CARD | Money tab | OK |
| SENT | Today, "N went out. See who" | **Fixed:** showed a count only |
| SCORE | Party page, "How they pay" | **Fixed:** missing, though the bot said "it is in the app" |
| LETTER | Formal reminder letter, read then send | OK |
| TEAM / SUPPORT | Setup, Ask ASVA | OK |
| DIGEST TIME, CHASE (stale Tally) | Still in the chat | Settings stay on the desktop or chat by design |

Also fixed:
- Setup said WhatsApp "unknown" after any action.
- Back button and switches were below thumb size.
- Phone numbers show as +91 98123 45678.
- "He has not paid" is now "Not paid yet".
