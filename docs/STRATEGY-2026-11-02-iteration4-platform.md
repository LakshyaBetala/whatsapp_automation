# Iteration 4: the platform, the full cost sheet, and the mode nobody can copy

**Date:** 2 November 2026
**Model:** `models/pricing_model.py` - runnable, self-checking, all guards pass.
**Supersedes:** the India ladder and US COGS in
`STRATEGY-2026-11-02-iteration3-bundled.md`. Everything else there stands.

What changed: **5 messages per debtor** (was 4), **India prices up** on a
verified volume argument, **real US SMS costs** in the model, a **multi-ERP
connector plan**, and the **one mode no competitor can copy** - which turns out
to be already half-built in the codebase.

---

## 1. India goes up, and here is the arithmetic that earns it

**CredFlow Saver, Rs 9,999/year, is 7,000 credits for the WHOLE YEAR** - 583 a
month, at 18 paise each - and its reminder channels are **SMS, IVR call and
email.** That is the thing ASVA is actually compared against, and it is small.

| | ASVA included | vs Saver's whole year | ASVA unit cost |
|---|---|---|---|
| Collect, 100 debtors | 6,000 WhatsApp msgs/yr | 0.9x | **Rs 0.115** |
| Recover, 250 debtors | **15,000 msgs/yr** | **2.1x** | Rs 0.115 |
| Scale, 500 debtors | **30,000 msgs/yr** | **4.3x** | Rs 0.115 |

**ASVA's cost per message is 36% below CredFlow's 18-paise credit, on a channel
people actually read.** That is not a feature claim, it is arithmetic, and it is
what justifies pricing the mid tier *above* CredFlow Saver for the first time:

| Tier | Debtors | **Annual** | /mo | Anchor |
|---|---|---|---|---|
| Collect | ≤100 | **Rs 6,999** | Rs 583 | above CredFlow Lite Rs 4,999, which is **email only** |
| Recover | 101-250 | **Rs 11,999** | Rs 1,000 | above CredFlow Saver Rs 9,999 - **for 2.1x its annual volume** |
| Scale | 251-500 | **Rs 18,999** | Rs 1,583 | still under Takkada Enterprise Rs 24,000, the ceiling |

The model refuses to let this be a bluff: it asserts the mid tier includes at
least **2x** Saver's annual allowance, and that ASVA's unit cost is below
CredFlow's credit price. Remove either and the model fails.

## 2. Why India's margin is low - and it is not fixable by pricing

**The market price for this category in India is Rs 7,000-19,000 a year. That is
$7-18 a month.** Takkada tops out at Rs 24,000 and CredFlow at Rs 19,999. There
is no pricing move that escapes it, because a buyer can always get 80% of the
job for Rs 9,999.

Out of Rs 1,000/month on the mid tier: **Rs 144 messages + Rs 125 infra and AI +
Rs 300 reseller = Rs 569 of cost, leaving Rs 431.** The reseller is the largest
single line, bigger than all technical cost combined.

So there are exactly three levers, and only one is good:

| Lever | Effect | Verdict |
|---|---|---|
| Stop paying the 30% reseller | India net $5 -> $8 | **but then there is no distribution** - 1,974 shops cannot be phoned |
| Raise price further | breaks the CredFlow comparison | No |
| **Sell something extra per customer** | voice metered, score, higher tier | **Yes - this is the only real one** |

**India is a ~40% net margin business and that is the market, not a mistake.**
Treat it as the reference-customer and cash-collection market it is. The profit
is in the Gulf.

## 3. The full cost sheet - what the customer pays and what ASVA keeps

All figures per customer per month, at the **full bundled allowance** (the
honest floor, not the expected case). Rs 89 = $1.

### India - sold through Tally partners

| | Collect | Recover | Scale |
|---|---|---|---|
| **Customer pays** | Rs 6,999/yr | Rs 11,999/yr | Rs 18,999/yr |
| Revenue/mo | Rs 583 | Rs 1,000 | Rs 1,583 |
| **Meta messages** (5/debtor @ Rs 0.115) | Rs 58 | Rs 144 | Rs 288 |
| AI (Gemini classify) | Rs 40 | Rs 40 | Rs 40 |
| Infra (at 100 shops) | Rs 85 | Rs 85 | Rs 85 |
| **Reseller 30%** | Rs 175 | Rs 300 | Rs 475 |
| **Net to ASVA** | **Rs 226 (39%)** | **Rs 431 (43%)** | **Rs 696 (44%)** |
| in dollars | $3 | $5 | $8 |

### GCC (UAE + Saudi + Qatar) - sold direct, no reseller

| | Starter | Growth | Scale |
|---|---|---|---|
| **Customer pays** | AED 249/mo | AED 449/mo | AED 749/mo |
| Revenue/mo | Rs 6,026 | Rs 10,866 | Rs 18,126 |
| **Meta messages** (5/debtor @ Rs 1.40) | Rs 700 | Rs 1,750 | Rs 3,500 |
| AI + infra | Rs 125 | Rs 125 | Rs 125 |
| Reseller | none | none | none |
| **Net to ASVA** | **Rs 5,201 (86%)** | **Rs 8,991 (83%)** | **Rs 14,501 (80%)** |
| in dollars | **$58** | **$101** | **$163** |

Saudi prices at the same levels in SAR (SAR and AED are within 2% of each
other against the rupee). Saudi's pain is **worse** than the UAE's - Saudi
businesses average **over five months from invoice to cash**, the longest
working-capital cycle in the region, against a Middle East average DSO of 81
days and ~58% of credit sales paid late.

### US - self-serve, QuickBooks only, email-primary

| | Starter | Growth | Scale |
|---|---|---|---|
| **Customer pays** | $49/mo | $99/mo | $179/mo |
| Revenue/mo | Rs 4,361 | Rs 8,811 | Rs 15,931 |
| **Meta/WhatsApp** | **Rs 0** - not the US channel | Rs 0 | Rs 0 |
| Email (ESP) | Rs 200 | Rs 200 | Rs 200 |
| SMS escalation (1/debtor @ Rs 1.16) | Rs 116 | Rs 290 | Rs 580 |
| 10DLC number ($1.15) | Rs 102 | Rs 102 | Rs 102 |
| AI + infra | Rs 125 | Rs 125 | Rs 125 |
| **Net to ASVA** | **Rs 3,818 (88%)** | **Rs 8,094 (92%)** | **Rs 14,924 (94%)** |
| in dollars | $43 | **$91** | **$168** |

**Net per customer per month, blended: India $5, GCC direct $107, US $101.**

### The margin to actually target

Forget the $10k for a moment, as asked. A bootstrapped vertical SaaS should run
at **60-70% net margin** at steady state. Measured against that:

| Market | Net margin | Verdict |
|---|---|---|
| India via reseller | 39-44% | **below target, structurally** |
| GCC direct | **80-86%** | above |
| US | 88-94% | above |

> **The portfolio rule that follows: India must stay under a third of revenue,
> or the blended margin drops below 60%.** That is the real constraint on the
> business - not a customer count, and not a date.

## 4. The multi-ERP platform - and Busy is harder than QuickBooks

**ASVA's value was never the Tally reader.** It is everything downstream of a
normalised ledger: the cadence engine, the chase loop, the payment page, the
FIFO receipt allocation, the scorecard. The reader is the cheap part.

What ASVA actually needs from **any** accounting system is three read-only calls:

```
get_parties()              -> party id, name, phone, email, credit terms
get_open_bills(party)      -> invoice no, date, amount, due date, balance
get_receipts(since)        -> date, amount, party, allocation (or enough to FIFO it)
```

That is the whole contract. **ASVA never writes back** - which keeps it out of
scope for the invasive parts of app-store review and is a genuine trust
argument. The existing `/tally/import` + `/tally/sync` HTTP contract is already
this shape, so the work is to rename it `/ledger/*`, add a `source` field, and
make Tally one adapter among several.

Connectors ranked by installed base x API quality x market value:

| # | System | Market | API reality | Effort |
|---|---|---|---|---|
| 1 | **TallyPrime** (India + GCC) | both | HTTP XML - **already built** | done |
| 2 | **QuickBooks Online** | US, global | REST + OAuth2 + webhooks. **Builder tier free, 500k calls/mo, no revenue share** | 4-6 wks |
| 3 | **Zoho Books** | India, GCC, US | REST, documented, regional data centres. Zoho grew UAE revenue 50% in 2024 | 3-4 wks |
| 4 | Xero | UK/AU/NZ/US | REST, but **AUD 245/mo (Plus) just to list** since it retired its 15% revenue share on 2 Mar 2026 | defer |
| 5 | **Busy** | India #2 | **no official public API.** Busy's own FAQ: *"Currently, BUSY does not have any default option for integration of any third party software"* - go via an authorised channel partner, or a third-party REST bridge | **risky** |
| 6 | Wafeq / Qoyod | Saudi, UAE Arabic-first | Qoyod claims 25,000+ Saudi businesses, Wafeq 10,000+ | later |

**The counterintuitive finding: Busy, the obvious India number two, is harder to
integrate than QuickBooks.** It has no documented public API, and the routes
that exist are a partner-built add-on or an unverified third-party REST bridge.
Do not treat Busy as the easy next connector just because it is close to home.

**For the GCC the connector question mostly does not arise:** Tally claims
**67,000+ UAE businesses**, the largest single installed base of any name in
that market, and the GCC edition is the same product. **Test that its HTTP XML
interface is identical - half a day - before anything else in the Gulf plan.**

Three connectors - Tally, QuickBooks, Zoho Books - cover India, the GCC, the US,
the UK and Australia. That is the realistic "install and done" platform, and it
is roughly 10-14 weeks of connector work, not a rewrite.

## 5. Getting Meta direct, step by step

For India and the GCC. ASVA becomes its own provider; no reseller platform.

1. **Create ASVA's Meta Business Portfolio.** The legal name must match the
   incorporation documents **exactly** - mismatches are the most common delay.
2. **Business Verification** - Business Settings -> Security Centre. Free,
   typically 1-10 business days. Needs certificate of incorporation, GST
   certificate, and an address proof with the same legal name.
3. **Create a Business-type app** at developers.facebook.com and add the
   **WhatsApp** product.
4. **Register as a Tech Provider.** Free. Do **not** wait for Solution Partner -
   Meta's own documentation says *"becoming a Solution Partner is a lengthy
   process."*
5. **App Review** - request Advanced access for `whatsapp_business_management`
   and `whatsapp_business_messaging`. Required *before* onboarding any client.
6. **Implement Embedded Signup** (or Hosted Embedded Signup for less code) -
   this is the flow the shop clicks through to connect its number.
7. **Choose the billing posture.** This is the decision that enables bundling:
   - *Tech Provider default:* the client adds their own payment method and **Meta
     bills the client**. Pass-through. Cannot be bundled.
   - **What to do now:** create the WABA **inside ASVA's own portfolio**,
     register the **client's** phone number on it, and put ASVA's card on it.
     ASVA is billed, so ASVA can bundle. The shop still sends from its own
     number under its own verified display name.
8. **Phone number rules:** the number must not be on an active WhatsApp account,
   and toll-free 1800 numbers do not work. **No DLT registration needed** in
   India, unlike SMS.
9. **Submit templates** (see below).
10. **Messaging limits** start low (1K/24h) and tier up with quality and
    verification.

**Known risk of step 7:** concentration. Every customer sits under ASVA's
portfolio, so a portfolio-level flag stops everyone at once. Mitigate with
several portfolios and strict template hygiene.

### How to guarantee UTILITY and not MARKETING - the 7.5x question

**You do not choose the category. Meta's classifier reads the template body and
assigns it.** India utility is **Rs 0.115**; marketing is **Rs 0.8631** - 7.5x,
and section 7 shows that difference turns the India plan negative.

A utility template is a non-promotional update **tied to a specific transaction
the customer already made.** So every ASVA template must carry:

- the **invoice number**
- the **invoice date and amount**
- the **due date or days overdue**
- the shop's own name as sender

And must carry **none** of: an offer, a discount, a promo code, an upsell, "we
also stock...", a vague "please contact us", or marketing tone. Third-party
guidance is blunt that a single discount line at the end of an otherwise
transactional message makes the **whole template** marketing.

Two rules that make this urgent rather than theoretical:

- **Since 9 April 2025, a utility template Meta judges promotional is APPROVED
  AS MARKETING rather than rejected.** You are not told no - you are silently
  moved to the 7.5x rate.
- **Repeated misuse escalates:** all approved utility templates get moved to
  marketing, and new utility templates are blocked for 7 days, 30 on repeat.

> **Therefore: build a category-drift monitor.** Poll every template's category
> daily, alert on any flip to marketing, and pause sending on that template.
> It is a small job and it protects the entire bundled price. **This is the
> single most important piece of engineering in the bundle** and it should land
> in the same sprint as the first bundled customer.

### How CredFlow and Takkada handle it

- **Takkada** sends from a **shared business number on every plan**, and its own
  comparison table prices a provider number as *"usually built into the tool's
  price."* One WABA, one payment method, everyone's messages on it. Cheapest to
  operate - but the debtor sees Takkada's number, not the shop's. Own-number is
  a **paid early-access add-on**.
- **CredFlow** leaves WhatsApp and email effectively unlimited and meters the
  **expensive** channels: 7,000 credits a year at **18 paise**, spent on SMS and
  IVR. Its Lite plan is email-only.
- **Neither publishes a delivery rate.** That remains the open flank.

### US messaging - if not WhatsApp, then what

WhatsApp is not the US B2B channel. The stack is:

- **Primary: email.** Effectively free at this volume. Needs SPF, DKIM and DMARC
  on a dedicated sending subdomain. CAN-SPAM applies.
- **Escalation: two-way SMS over 10DLC.** Twilio US is **$0.0083 base plus
  $0.0035-0.005 carrier pass-through = ~$0.013 (Rs 1.16) per segment.**
  One-time: **$46** standard brand registration + **$15** per campaign vetting.
  Ongoing: **$10/month** per campaign + **$1.15/month** per number.
- **Payment link must be ACH**, because ACH is 41% of US B2B payments by count -
  while tolerating a cheque that arrives two weeks later without double-chasing,
  since 73-83% of small firms still use them.
- **Voice later, metered** - anchored on Takkada billing AI calling per connected
  minute and CredFlow selling IVR credits at 18 paise.

## 6. The mode nobody else can have - and it is already in the code

Auditing the repo turned up three things that are genuinely not in any
competitor, and one of them is the business model.

**(a) Bill-level truth.** `app/services/receipts_queue.py` has
`allocate_fifo()`: it splits a payment across a party's open bills oldest-first,
exact to the paisa, never over-allocates, and records **the Tally voucher id and
the exact allocation**. ASVA therefore knows **which invoice cleared, when, for
how much.** Competitors send reminders; they do not reconcile the money back
into the ledger they read from.

**(b) The payment page.** `app/routers/pay.py` exists because of a real
discovery: *WhatsApp only linkifies http/https, so a raw `upi://pay?...` arrives
as dead grey text* - which broke the core loop, with customers telling owners
"the link does not work". The replacement page carries the UPI button, a QR for a
second phone, and NEFT/RTGS details. It supports **part payment with bill
selection**, and the bills the customer ticks go into the UPI transaction note -
grounded in **Indian Contract Act s.59** (a debtor who states which debt a
payment is for is entitled to have it applied there) and **Limitation Act s.19**
(part payment acknowledged in writing restarts the limitation clock). That is
lawyer-grade work inside a Rs 12,000 product and no competitor has it.

**(c) The scorecard.** `app/services/scorecard.py` grades a shop's own customers
from provable data only - terms-adjusted days past due, promises kept or broken,
real receipts booked in Tally. It explicitly refuses to invent an average
days-to-pay, and refuses to grade a no-history party as bad. Its own docstring
already names the destination: *"the fair foundation for a consented,
buyer-owned score later."*

### The model: a DSO guarantee, which only ASVA can offer

Because of (a), ASVA can **measure** DSO from receipts it reads. Nobody else in
the Tally world can compute the number, let alone stand behind it.

> **"We measure your DSO in month zero. If it has not fallen by 15% in 90 days,
> the year is free."**

Why a guarantee and not a success fee:

| | Success fee (% of recovered) | **DSO guarantee** |
|---|---|---|
| Precedent | collection agencies charge 10-50% of recovered; AI platforms claim 5-15% success-only; hybrids run "$5-15/account + 15-25% contingency" | subscription with a refund trigger |
| Revenue | unpredictable | **predictable** |
| Attribution | constant fights over whether the reminder caused the payment | **one number, measured the same way both times** |
| Regulatory | drifts toward looking like a collection agency | stays software |
| Industry caveat | contingency suits **written-off** debt, not running AR | fits running AR |

It is also a **distribution weapon**: a Tally partner can sell it with zero risk
to the buyer, which is worth more than the 30% commission in getting the first
call accepted.

### The distribution engine nobody else can run

Every reminder ASVA sends goes to a **buyer who is themselves a business with
its own debtors.** Put one line on the payment page - *"this is your payment
record with this supplier"* - and:

**100 shops x 250 debtors = 25,000 businesses a month** land on an ASVA page
about **their own money**, which they open because it is about their own money.
Each is a Tally-using business with its own receivables problem.

That is the only self-propagating channel in this category, and **the messages
are already being sent.** Marginal cost: zero.

### The legal gate - read this before building the network version

- **Intra-shop scoring (already built) is safe.** A shop grading its own
  customers from its own ledger is the shop's own analytics.
- **Cross-shop scoring is regulated.** Under the **Credit Information Companies
  (Regulation) Act 2005**, a company needs an **RBI certificate of registration**
  to carry on credit information business, and the Act's scope explicitly covers
  **"trade, credit and financial standing."** Selling buyer scores to third
  parties without that registration is not an option.
- The **buyer-owned** version - where the buyer requests their own record and
  chooses to show it to a new supplier - is arguably data portability rather than
  a bureau, but **that is a lawyer's call, not mine.** Get the opinion before
  writing the feature.
- **Never shame.** No "this buyer is a defaulter" broadcast, ever. It is a legal
  and reputational catastrophe and it would destroy the trust the whole model
  rests on.

## 7. The downside that must be monitored

If template categories drift from utility to marketing, India inverts:

| India tier | COGS as utility | COGS as marketing | Net |
|---|---|---|---|
| Collect | Rs 182 | Rs 557 | **-Rs 207 (-41%)** |
| Recover | Rs 269 | Rs 1,204 | **-Rs 621 (-75%)** |
| Scale | Rs 412 | Rs 2,283 | **-Rs 1,350 (-101%)** |

The Gulf is less exposed in percentage terms (messages are 9-19% of a much
bigger fee) and the US is not exposed at all, since it sends email.

## 8. Next steps, in order

**Phase 0, weeks 1-4 - fix delivery.** Nothing below starts first. Server-side
sessions, the retry gate, the marker-lies bug, `app/db.py` pagination, automated
renewal, and a delivery report. Gate: **95%+ measured delivery on RISHAB for 14
consecutive days.** Every price in this document is charging for this.

**In parallel, because they are mostly waiting:**

1. **Start Meta business verification today** (steps 1-3 above). It is free and
   takes up to 10 business days of calendar time you cannot compress later.
2. **Test TallyPrime GCC edition's HTTP XML interface.** Half a day. The entire
   Gulf plan - now the profit centre - rests on this being identical.
3. **One call to PrecisionTech or Advent**: will they sell at 30% of the annual,
   Rs 3,600 at signing on the mid tier, plus their own onsite fee kept whole? If
   no, India has no channel and the honest move is to sell India direct at low
   volume and put everything into the Gulf.

**Weeks 5-8:** rewrite every template to the utility rules in section 5, build
the **category-drift monitor**, and reprice India to Rs 6,999/11,999/18,999.

**Weeks 5-12:** Gulf build - payment rails via a Merchant of Record, AED/SAR and
VAT fields, Arabic templates. Then direct outbound.

**Weeks 13-24:** first 20 Gulf customers. India to 20 shops through partners.
Baseline-DSO measurement shipped, which is what makes the guarantee sellable.

**Weeks 25+:** QuickBooks Online connector, then Zoho Books. Legal opinion on
the buyer-owned score.

## 9. Still unverified

- **CredFlow's live pricing page** (503 twice). The Rs 9,999 / 7,000-credit
  figures come from Techjockey and third-party listings, and sources disagree on
  Saver's price (Rs 5,999 to Rs 9,999). **The India ladder rests on this - take
  a trial and settle it.**
- **Meta's official template-category rules** could not be fetched; the 9 April
  2025 approve-as-marketing change and the 7/30-day lockouts come from BSP blogs,
  not Meta's documentation. Confirm in the developer docs before relying on the
  monitor design.
- **TallyPrime GCC edition's XML interface** - assumed identical, untested, and
  it gates the whole Gulf plan.
- **Whether Meta will let ASVA host client numbers under its own portfolio at
  scale** without Solution Partner status. Standard BSP posture, but confirm.
- **Busy's integration route** - vendor FAQ says no default third-party option;
  the third-party REST bridges are unverified vendor claims.
- **Zoho Books, Wafeq and Qoyod API quality** - not examined.
- **DSO_GAIN of 15%** in the guarantee is modelled, not measured. **Do not
  publish the guarantee until the baseline measurement has run on real shops** -
  it is the one number that would cost real money if wrong.
