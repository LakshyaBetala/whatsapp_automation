# India sales kit: WhatsApp cost, Meta setup, resellers, leads, and the free report

**Date:** 5 November 2026
**Fits inside:** `DO-THIS.md` (the 12-week India plan). Nothing here changes the
plan or the week-12 rule. It adds the tools to execute it.

**Lead files (built from data already on disk, no paid credits):**
- `almmatix_sales_leads/out/asva_target_leads.csv` - **1,046** wholesale/B2B
  businesses, ranked; **910** with a WhatsApp-able mobile (the rest are landlines -
  call them)
- `almmatix_sales_leads/out/asva_tally_resellers.csv` - **82** Tally resellers
  (14 curated + 68 from Maps), **69** with mobiles

---

## 1. Are payment reminders "utility" or "marketing"? **Utility.**

From Meta's own template-categorization page. A template is **utility** only if
it meets **both**:

1. *"Must be non-promotional, not containing any promotional or persuasive intent."*
2. *"Must ALSO be either specific to or requested by the user (clearly related to
   their order, account, services, or transactions)."*

A reminder about **an invoice this customer actually owes** passes both. Meta's own
utility examples include *"Reminder: Your monthly payment for {{service}} will be
billed on {{date}}…"* and *"Remember to top up your account by {{date}} to avoid
disruptions."*

**What turns it into marketing** (Meta's words): *"Templates with mixed content"*,
e.g. *"an order update with a promo."* Meta's marketing example: *"Your
subscription will expire on {{date}}! Renew today to save {{discount}}."*

| | Cost per delivered message, India |
|---|---|
| Utility | **Rs 0.115** |
| Marketing | Rs 0.8631 (7.5x) |

**Takkada sends every customer's messages from one shared number with messages
included in its plan.** That only works at utility rates, so yes - their pricing is
consistent with reminders being utility.

### Two places in ASVA's code that would make a reminder marketing

| Where | What it does | Fix |
|---|---|---|
| `app/services/templates.py: apply_discount()` | Appends *"Pay today and get X% off: settle at just Rs Y (you save Rs Z)"* to a reminder when the shop sets an early-payment discount | On the Meta API, never put the discount in the reminder. Show it on the pay page instead |
| `app/services/templates.py:338-345` | ASVA prospecting itself ("Rs 599/mahine… reply HAAN") | Never send over WhatsApp to people who didn't opt in |

**Never add a "Sent by ASVA - try it free" line to a reminder.** That one line
would make every message marketing. ASVA's brand belongs on the pay page, which
is a web page, not a WhatsApp message.

Meta can move a template from utility to marketing after approval (normally with
1 day's notice; without notice for accounts that have been warned). The template
keeps working - you just pay more. That's why the category monitor in the audit
(item 8) matters.

## 2. Getting the WhatsApp API - step by step

**Before step 1, fix the website.** Meta reviews your business website during
verification. Today `tryasva.com` calls ASVA a **"recovery agent"** - and Meta's
policy prohibits **"debt collection"**. Change it to *"payment reminders from your
own WhatsApp number, and every reply handled."* Also fix the placeholder stats on
the homepage ("0days", "0", "Rs 0L+").

1. **Registered business** (Udyam at minimum) - Meta checks documents against an
   exact legal name.
2. **Meta Business Portfolio** in that exact name (business.facebook.com).
3. **Business verification** - Business Settings -> Security Centre. 1-10 working
   days.
4. **developers.facebook.com** -> create a **Business** app -> add **WhatsApp**.
5. Register as a **Tech Provider** (free).
6. **App Review** for `whatsapp_business_management` and
   `whatsapp_business_messaging`.
7. Build **Embedded Signup** into ASVA - the shop presses "Connect WhatsApp" and
   links its own number.
8. The **shop adds a payment method** in its WhatsApp account; Meta bills the shop.
9. **Templates:** submit as utility, each with the shop's name, the amount and the
   invoice/account reference. No discounts, no "legal", no "final notice".
10. **Webhooks** -> ASVA, so replies reach the bot.

The number moved onto the API must not stay active in the normal WhatsApp app at
the same time. Plan the switch with your paying customer in advance.

## 3. What it costs and who pays

Meta charges **per delivered template message**. For a typical shop:

> 250 customers x 5 reminders a month x Rs 0.115 = **about Rs 144 a month**

**Who pays:** each shop owns its own WhatsApp account and Meta bills the shop
directly (decided in the audit - one account per shop so a single Meta flag can't
switch off every customer at once).

**This is the one exception to "no price changes":** `tryasva.com` says *"No
per-message charges."* Change that line to: *"WhatsApp's own charge is paid to
Meta directly - about Rs 100-300 a month for most shops."* ASVA's own price stays
exactly as it is.

**Not verified - check with your first shop in week 1:** whether a small Indian
shop can add a payment method to Meta easily. If cards fail, the fallback is an
Indian WhatsApp provider with a credit line through Meta's Multi-Partner programme,
so the shop pays nothing to Meta and you get one bill - at a markup (for example
AiSensy charges Rs 0.145 per utility message against Meta's Rs 0.115).

## 4. Tally resellers - what they earn, what installation costs

| | Answer | Evidence |
|---|---|---|
| Install fee from ASVA | **Rs 0** | Neither Takkada nor CredFlow publishes a setup fee; a fee is a reason to say no |
| Reseller commission | **30% of the shop's first year, then 15% of every renewal** while the shop stays. **Collect and Recover only** - Lite is direct-only | Tally add-on vendors pay 10% referral / 20% associate / 30% channel partner; Quick2Tally advertises up to 33% |
| Reseller's own visit fee | They set it and **keep 100%** | Same as Takkada (add-ons are "ask your partner") |

On the Collect yearly plan (Rs 9,990), the reseller gets **Rs 2,997 at signing and
Rs 1,499 every year after**, plus their own visit fee.

> **SUPERSEDED the same day** by `PLAN-2026-11-05-bundled-messaging.md`: messages
> are now included and billed under ASVA, prices are Rs 7,999 / 10,999 / 14,999 a
> year + GST, and resellers get a Rs 2,999 setup fee plus 10% of every year. The
> tables below are kept as the record.

### Annual plans and what ASVA keeps (decided 5 Nov 2026)

Run `docs/models/annual_plan_model.py`. Yearly = 10 months' price for 12. Each shop
pays Meta for its own messages (shown so you can tell the shop up front). Once the
LLP is GST-registered, every price is + 18% GST, which B2B buyers claim back.

| Plan | Monthly | **Yearly** | Shop pays Meta / yr | ASVA keeps, direct | Partner yr 1 | Partner renewal | 3-yr via partner |
|---|---|---|---|---|---|---|---|
| Lite (100) | Rs 699 | **Rs 6,990** | ~Rs 690 | Rs 5,350 (77%) | direct only | - | - |
| Collect (250) | Rs 999 | **Rs 9,990** | ~Rs 1,725 | Rs 8,290 (83%) | Rs 5,293 (53%) | Rs 6,792 (68%) | 63% |
| Recover (500) | Rs 1,499 | **Rs 14,990** | ~Rs 3,450 | Rs 13,190 (88%) | Rs 8,693 (58%) | Rs 10,942 (73%) | 68% |

Costs counted: servers + AI Rs 125/shop/month at 100 shops, 2% payment gateway.
At today's ~15 shops, server cost per shop is higher: direct margin is 49% on Lite,
64% on Collect, 75% on Recover. It improves with every shop added.

**Why Lite is direct-only:** through a reseller its 3-year margin is 57%, and a
Rs 2,097 commission is too small to make a reseller pick up the phone anyway.

**Every yearly price sits at or under its competitor:** CredFlow Lite Rs 4,999
(email only), Saver Rs 9,999, Premium Rs 14,999; Takkada Copilot Rs 9,000,
Enterprise Rs 24,000. The model checks this and fails if a price drifts above.

**Every plan includes reply reading and promise holds** - the code only limits
debtors, monthly messages and daily sends by plan (`app/models.py:88-93`). The
website used to say replies were Recover-only; that is now fixed.

**What a reseller actually wants from you** is a reason to call their clients. That
is the free report in section 7.

## 5. Whom to target

**Wholesale and B2B businesses that sell on credit and use Tally.** From the lead
file:

| Category | Leads |
|---|---|
| Wholesaler | 674 |
| Manufacturer | 214 |
| Hardware store | 75 |
| Building materials store | 53 |
| Suppliers | 30 |
| **Total** | **1,046** |

Retail shops (clothing, home goods, general stores) are excluded - they mostly sell
for cash. Top cities: Bengaluru 120, Mumbai 98, Hyderabad 98, Ahmedabad 94, Indore
90, Chennai 87, Pune 84, Surat 83.

**Order:** the 13 shops that left first (week 7), then resellers, then the 1,046.

## 6. Why inbound stopped

What the code says: the website's only contact button opens WhatsApp to
**+91 93441 10272**, which is ASVA's bot number **and your own WhatsApp**. The bot
has a working lead reply for messages like the pre-filled *"I want to try ASVA"*
(`app/services/bot.py:181-254`). So **messages would still reach your own phone even
if the bot were down** - no inbound means **no traffic**, not a broken button.

What I can't see: the database or the bot logs. To find out when it stopped, search
the i3 host's log for `ASVA lead` - the last date it appears is when traffic
stopped. Then ask yourself what changed around that date.

What would make it worse but not zero: the "recovery agent" wording and the
placeholder stats on the homepage.

## 7. The one thing that will sell ASVA fastest: a free "Money Stuck Report"

**What it is:** a page on tryasva.com. A shop exports its **outstanding / bills
receivable report to Excel** - which Tally, Busy, Marg, Vyapar and Zoho Books all
can do - uploads it, and in two minutes gets:

- **total money stuck**, and **how many days on average** it has been stuck
- how much is **0-30 / 31-60 / 61-90 / 90+ days** overdue
- **the 10 parties to call today**
- **how much is likely to come in this week**

It ends with one line: *"Want ASVA to follow these up on WhatsApp and handle the
replies? 30 days free."*

**Why this is the thing:**

1. **It shows the problem before asking for money.** The biggest reason ASVA was
   hard to sell is that its value was invisible until it worked. This makes it
   visible in two minutes.
2. **No install, no WhatsApp, no Meta risk.** It works before the delivery fix
   lands.
3. **Busy and Marg users can use it today** - no reader needed. And the uploads tell
   you which software your buyers actually use, so the next connector is chosen by
   evidence instead of guesswork.
4. **It gives Tally resellers and CAs a free tool to run for every client.** That is
   a reason to call their clients that isn't "buy this".

**Most of it is already written:** `app/services/aging.py` (days stuck + buckets),
`forecast.py` (cash likely this week), `shortlist.py` (who to call), `scorecard.py`
(customer grades), and `dso_baseline.py` already reads Tally CSV exports. What's
new is the upload page and reading the column layouts of Tally, Busy and Marg
exports. **About 4-5 days.**

**Privacy rule:** read the file, show the report, **delete the file**. Never store
it. Say so on the page.

**When:** weeks 5-6 - the weeks the sending system is frozen for measurement, so
this doesn't touch it.

## 8. Other accounting software in India

| Software | Who uses it | ASVA |
|---|---|---|
| **TallyPrime** | Roughly 70-75% of computerised accounting (secondary sources) | Built |
| **Busy** | Traders and distributors | No public API; `busy_agent/` has discovery + spec only. **Report first, reader later if uploads show demand** |
| **Marg ERP** | Pharma and FMCG distribution (vendor claims >50% of pharma) | Same - let the report prove demand |
| **Zoho Books** | Cloud, startups | Has built-in reminders; later |
| Vyapar, myBillBook | Small retail | Not the buyer |

## 9. The messages (use from week 7)

**To a Tally reseller (WhatsApp):**

> Hi [Name], I'm Lakshya - I built ASVA, which reads Tally and handles customers'
> replies to payment reminders on WhatsApp. I've made a free tool: your client
> uploads their outstanding report from Tally (or Busy or Marg) and in two minutes
> sees how much money is stuck, for how long, and the 10 parties to call today. You
> can run it for any client at no cost. If a client wants ASVA, you set it up at
> their shop for Rs 2,999 (yours to keep) and get 10% of every year they stay. Can I
> show you in 10 minutes?

**To a distributor (WhatsApp):**

> Namaste [Name], I'm Lakshya from ASVA. A free check for your business: export your
> outstanding report from Tally or Busy to Excel, upload it here [link], and in two
> minutes you'll see how much money is stuck, for how many days, and which 10
> parties to call today. No install, nothing to pay. Shall I send the link?

**To one of the 13 shops that left (call, then WhatsApp):**

> [Name] ji, Lakshya from ASVA. You stopped using ASVA because messages weren't
> reaching your customers - that was our fault. It's fixed now: messages go from a
> server that's always on, through WhatsApp's official system. Would you try it free
> for 30 days? I'll set it up myself.

**Rules:** 20 new messages a day, Monday-Saturday, 11:00-19:00. Six lines maximum.
Follow up on day 3 and day 7, then stop. Call the landline numbers instead of
messaging them.

## 10. Not verified

- Whether small Indian shops can easily add a payment method to Meta (week 1 test).
- Why inbound stopped - needs the i3 log (`ASVA lead`).
- Indian market shares for Tally, Busy and Marg (secondary sources only).
- That Busy and Marg outstanding exports have consistent column layouts - check
  with two real files before promising them on the page.
