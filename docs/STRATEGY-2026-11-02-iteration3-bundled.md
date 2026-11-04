# Iteration 3: bundle the messages, lead with the Gulf, price the US as a follower

**Date:** 2 November 2026
**Model:** `models/pricing_model.py` (Revision C) - runnable, self-checking.
**Supersedes:** the ladders, market ordering and COGS in
`STRATEGY-2026-11-02-pricing-final.md` (both Revision A and B).

Two findings in this iteration reverse earlier advice. They are stated up front
because they change what to build next, not just what to charge.

> **1. The US has no differentiator left.** Paidnice already ships AI reply
> reading, promise-to-pay capture, holding reminders until the promised date,
> and two-way SMS. That was ASVA's claimed edge. The US also has the *smallest*
> pain of the three markets: 7.8 days average lateness and a ~40-day median DSO
> against India's 60-75.
>
> **2. The Gulf has the only real differentiator ASVA has anywhere.** Tally
> claims **67,000+ UAE businesses**, TallyPrime is the most widely used package
> among Indian-owned UAE firms, and **neither Claimd nor Debtics reads Tally at
> all.** ASVA would be the only collections tool that reads TallyPrime UAE.
>
> **So: Gulf first and direct, India second through partners, US last and
> cheap.** The $10k/month target is reachable **without the US at all.**

---

## 1. Should messages be in one price? Yes. Here is why, and what it costs

**Decide it on how the buyer compares quotes.** CredFlow advertises unlimited
WhatsApp and email; Takkada includes a shared sending number on every plan and
describes a provider number as *"usually built into the tool's price."* A buyer
asking three vendors for a price gets **one number from them and two from ASVA.**
The second number loses the deal regardless of whether it is smaller in total.

This is table stakes, not a differentiator. Bundling does not win anything - it
stops ASVA losing on a technicality.

**What it costs**, at Meta's list rates, with a **4 messages per debtor per
month** included allowance:

| Tier | Allowance | Cost to ASVA | Share of fee |
|---|---|---|---|
| India Collect (100 debtors) | 400 msgs | Rs 46 | 9.2% |
| India Recover (250) | 1,000 msgs | Rs 115 | 13.8% |
| India Scale (500) | 2,000 msgs | Rs 230 | 17.3% |
| GCC Starter (100) | 400 msgs | Rs 560 | 9.3% |
| GCC Growth (250) | 1,000 msgs | Rs 1,400 | 12.9% |
| GCC Scale (500) | 2,000 msgs | Rs 2,800 | 15.4% |

**The allowance is 4, not 6, and that is a correction the model forced.** At 6
messages per debtor the top India tier's allowance cost **25.9% of the fee** and
the guard in `pricing_model.py` failed outright. 4 is still above the product's
own 3-per-debtor guardrail, and the chase loop stops when a party pays, so the
allowance is rarely hit. Overage sells as a pack - which is exactly what Takkada
does with its 8,000-message pack.

### How the messaging actually works, and who pays whom

Meta charges **per delivered template message**, not per conversation (since 1
July 2025). The rates that matter:

| | Utility | Marketing |
|---|---|---|
| India | **Rs 0.115** | Rs 0.8631 |
| UAE | **$0.0157 (~Rs 1.40)** | $0.0576 |

A payment reminder against a real invoice is legitimately a **utility**
template. **Marketing is 7.5x dearer and would break the bundled price** - see
section 6.

Who gets billed depends on Meta's partner tier, and this is the part that was
wrong in Revision B:

| Tier | Credit line | Who Meta bills | Can ASVA bundle? |
|---|---|---|---|
| **Tech Provider** | none | the **client** adds a payment method; Meta bills them | **No** - pass-through only |
| **Solution Partner** | yes | the **partner** is the "Bill To Party", gets one aggregated invoice, bills clients | **Yes** |
| Multi-Partner Solution | the Solution Partner's | that partner's credit line | Yes, jointly |

**The practical route today:** ASVA owns the WABAs under its own Business
portfolio, with the **customer's phone number** registered on them, and pays
Meta at list rate. The customer still sends from their own number under their
own verified business name, so nothing changes for the debtor.

**Do not route this through a BSP.** The per-number platform fee alone exceeds
India revenue per shop:

| Provider | Platform fee | Message markup |
|---|---|---|
| 360dialog | **EUR 49 / number / month** | zero markup |
| AiSensy | Rs 1,500-9,100 / month | Rs 0.145 utility vs Meta's Rs 0.115 (**+26%**) |
| Interakt | Rs 2,200-3,799 / month | Rs 0.949+ marketing |
| **Meta Cloud API direct** | **nothing** | none - list rate |

EUR 49/month is ~Rs 4,700 against an India plan of Rs 500-1,333/month. ASVA must
be its own BSP. It already has `wa_service` for this.

**Known risk of owning the WABAs:** concentration. If ASVA's Business portfolio
is flagged, every customer stops at once. Mitigate with several portfolios and
strictly utility templates. This is a real exposure and it is the price of
bundling.

## 2. Does CredFlow's Rs 4,999 include messaging? Partly - and the gap is exploitable

**CredFlow Lite at Rs 4,999/year lists "Email only" as its reminder channel.**
Its WhatsApp/SMS/IVR reminders appear at **Saver, Rs 9,999/year.** Its separately
sold **credits** - 1,000 on Lite, 7,000 on Saver, at **18 paise each** - buy
**SMS and IVR**, not WhatsApp.

So the honest comparison is not ASVA against Rs 4,999. **It is ASVA against
Rs 9,999**, because that is CredFlow's cheapest plan that reminds on WhatsApp at
all. That single fact is why India's prices can go **up** in this iteration
rather than down.

> *Caveat: credflow.in returned a 503 both times. These figures come from
> Techjockey's plan table and CredFlow's own credfloat.in listing, not the
> vendor's live pricing page. Verify by taking a trial before printing them.*

What the market meters, by contrast, is the **expensive** channel: CredFlow
sells SMS/IVR credits at 18 paise, and Takkada bills **AI calling per connected
minute.** So when ASVA ships voice, **meter it.** Do not put it in the licence.
That pricing shape is now anchored rather than guessed.

## 3. The differentiator question, answered per market

He set the right test: *if the differentiator is worth it the price is okay; if
not, cut the price and play that game.* Applying it honestly gives three
different answers, which is why one global price list was always wrong.

| Market | Differentiator | Strength | Pricing consequence |
|---|---|---|---|
| **GCC** | **the only collections tool that reads TallyPrime UAE.** Claimd and Debtics are generic case managers with no accounting integration | **Strong**, and durable for 12-18 months | Hold price. Undercut modestly to win the first 20, not because the product is weaker |
| **India** | own-number sending included (Takkada charges extra); WhatsApp at the entry tier (CredFlow Lite is email-only); measured delivery that nobody publishes | **Modest** | Price at parity with CredFlow Saver. Slight increase is justified |
| **US** | **none.** Paidnice has the AI reply loop, promise-to-pay, 2-way SMS, and an AI Credit Controller | **None** | Undercut or do not enter. Price taker |

The thing worth protecting in all three is the one competitors cannot copy by
shipping a feature: **a published, measured delivery rate.** Every rival runs
the same laptop-resident architecture that produced ASVA's own 46%, and not one
publishes a number.

## 4. The final prices

**India** - annual, GST extra, **messages included, no install fee**, sold
through Tally partners at 30%:

| Tier | Debtors | Annual | /mo | Anchor |
|---|---|---|---|---|
| Collect | ≤100 | **Rs 5,999** | Rs 500 | above CredFlow Lite Rs 4,999 **because that plan is email-only** |
| Recover | 101-250 | **Rs 9,999** | Rs 833 | **= CredFlow Saver Rs 9,999**, the cheapest real multi-channel rival |
| Scale | 251-500 | **Rs 15,999** | Rs 1,333 | ~ CredFlow Premium Rs 14,999; far under Takkada Enterprise Rs 24,000 |

**GCC** - monthly, messages included, no install, **sold direct**:

| Tier | Debtors | Price/mo | Anchor |
|---|---|---|---|
| Starter | ≤100 | **AED 249** | under Claimd's AED 349, for ~7x their 15-case cap |
| Growth | 101-250 | **AED 449** | under Debtics AED 499 and Claimd AED 799, at 5x the cases |
| Scale | 251-500 | **AED 749** | under Claimd Growth AED 799, for 10x their 50-case cap |

**US** - monthly, self-serve, QuickBooks only, **priced as a follower**:

| Tier | Debtors | Price/mo | Anchor |
|---|---|---|---|
| Starter | ≤100 | **$49** | undercuts Paidnice Essentials $69 |
| Growth | 101-250 | **$99** | = Paidnice Pro-300 $99 |
| Scale | 251-500 | **$179** | = Paidnice Pro-600 $179 |

### Margins, and what $10k/month net requires

Measured at the **allowance ceiling**, which is the honest floor:

| | India (partner) | GCC (direct) | GCC (reseller) | US |
|---|---|---|---|---|
| Net margin | 36-43% | 89-91% | 46-50% | 93-98% |
| **Net/customer/mo** | **$4** | **$112** | **$73** | **$105** |
| **Customers for $10k/mo** | **2,427** | **89** | **138** | **95** |

**The book that clears the target with no US at all:**

| Market | Customers | Net/mo |
|---|---|---|
| GCC direct | 100 | **$11,192** |
| India | 60 | $247 |
| **Total** | **160** | **$11,439/mo** |

Add 20 US customers later and it is **$13,546/month from 180 customers.** India
is then 33% of the customers and **1.8% of the profit.**

**Selling the Gulf direct instead of through a reseller is worth $39 per
customer per month** - $112 against $73. On 100 customers that is **$3,900/month,
the difference between clearing the target and missing it.** That is the single
highest-value decision in this document.

## 5. Distribution - a different motion in each market

### India: Tally partners, because 2,427 shops cannot be called

Reseller economics are now verified rather than assumed. Tally add-on vendors
pay **10% referral / 20% associate / 30% channel partner**, and Quick2Tally
advertises **up to 33%**. **30% is market rate, not generous.**

- **No install fee.** Neither Takkada nor CredFlow publishes one; the category
  is annual-only, so a setup fee is a line item the buyer uses to say no.
- The partner is paid **out of the annual, collected upfront: 30% of year one =
  Rs 3,000 cash at signing** on the mid tier, then Rs 3,000 a year after.
- The partner may charge **their own onsite-visit fee and keep 100% of it.**
  That is how Takkada does it - its add-ons are partner-quoted.
- The channel is **contested**: Takkada already sells through Tally partners.
  Recruit five who are not already carrying a competing collections add-on.
- Assets on disk: `out/channel_partners.csv` (14 named partners with phones) and
  `out/verified_asva.csv` (989 A-tier leads with phone_ok).

### GCC: direct outbound, and this is the priority

The reason direct works here and not in India is the buyer, not the market size.
UAE Tally shops are largely **Indian-owned, Hindi/English speaking, in the same
trades** - wholesale, auto parts, FMCG distribution. They are sellable by phone
and WhatsApp **from India**, in the founder's own language, with no reseller.

- **WhatsApp is the right channel in the Gulf** - the question of "if not
  WhatsApp, then what" does not arise. Penetration is near-universal in the UAE
  and it is how trade conversation already happens there.
- **The product work is small**: the same Tally reader (TallyPrime GCC edition
  has the same HTTP XML interface), the same WhatsApp transport. What is new is
  **payment rails, AED/VAT fields, and Arabic templates for the minority of
  non-Indian-owned shops.** 6-8 weeks, not 16.
- **Lead sources:** UAE Tally Gold Partners publish client lists and are
  listed per-emirate (Dubai, Sharjah, Abu Dhabi, Ajman, RAK, UAQ); Dubai
  Chamber directories; and the trade WhatsApp groups the same Indian wholesale
  community already runs.
- **Getting paid:** AED invoices through a Merchant of Record (Paddle or Dodo)
  so there is no UAE entity to form, no FEMA ODI exposure, and VAT handled by
  the MoR. File the LUT in April for zero-rated service export; keep the
  FIRC/FIRA for each inward remittance.

### US: the QuickBooks App Store, and nothing else

- **QuickBooks Builder tier is free**, allows **500k API calls/month**, and
  takes **no revenue share.** At 40 customers reading invoices daily that is
  ~24k calls/month, so the free tier covers well past 200 customers.
- **Skip Xero.** It retired its 15% revenue share on **2 March 2026** and
  replaced it with flat plans; listing in the App Store starts at **Plus, AUD
  245/month.** That is a fixed cost with no customers behind it. Revisit at
  volume.
- **Tech stack change:** QuickBooks Online REST + OAuth2 + webhooks replaces the
  Tally HTTP XML reader; **email replaces WhatsApp** (WhatsApp is not the B2B
  channel in the US), with two-way SMS over 10DLC as the escalation; Stripe for
  billing. CAN-SPAM applies to the email, 10DLC A2P registration to the SMS, and
  first-party collections posture keeps it out of FDCPA.
- **How US businesses get paid, which decides what the reminder links to:**
  ACH is **41% of B2B payments by count**, checks 13% by count but still used by
  **73-83% of small firms**. So the reminder must carry an **ACH pay link**, and
  must tolerate a cheque arriving two weeks later without double-chasing.
- **The honest read:** 59% of US small businesses have overdue invoices and 55%
  of those on net-30 terms do, so the problem is real - but at 7.8 days average
  lateness it is a **nuisance, not a cash crisis.** India and the Gulf have the
  crisis. Price accordingly and go there first.

## 6. The downside case that must be watched

If Meta ever reclassifies payment reminders from **utility** to **marketing**,
India's bundled price does not just thin - it **inverts**:

| India tier | COGS now | COGS as marketing | Net |
|---|---|---|---|
| Collect | Rs 171 | Rs 470 | **-Rs 120 (-24%)** |
| Recover | Rs 240 | Rs 988 | **-Rs 405 (-49%)** |
| Scale | Rs 355 | Rs 1,851 | **-Rs 918 (-69%)** |

Mitigations, all cheap and all worth doing before the first bundled customer:
every template registered as utility and tied to a real invoice number; the
allowance capped in code, not by trust; and the overage pack priced at cost so a
reclassification passes through instead of landing on ASVA.

The Gulf is less exposed in percentage terms (messages are 9-15% of a much
larger fee) and the US is not exposed at all, since it sends email.

## 7. Order of operations

| Phase | Weeks | What |
|---|---|---|
| **0** | 1-4 | **Fix delivery.** Server-side sessions, retry gate, marker-lies bug, `db.py` pagination, automated renewal, delivery report. Nothing else starts. |
| **1** | 5-12 | **Gulf build** (payment rails, AED/VAT, Arabic templates) **in parallel with** India repricing and 5 partner recruitments |
| **2** | 13-24 | **Gulf direct outbound: first 20 customers.** India to 20 shops through partners |
| **3** | 25-40 | Gulf to 60. India to 40. Bundled messaging moved onto ASVA-owned WABAs |
| **4** | 41-56 | Gulf to 100. India to 60. **Target met here, with no US.** |
| **5** | later | US on QuickBooks, only if the Gulf has stalled or there is spare capacity |

*Phase 0 gate: 95%+ measured delivery on RISHAB for 14 consecutive days.*

**Why this ordering and not the old one:** the Gulf has a real differentiator, a
near-identical product, a buyer who speaks the founder's language, no reseller
cut, and 20x India's net per customer. The US has none of those, costs 16 weeks,
and faces an incumbent that already does what ASVA does. The US is an option to
exercise later, not a plan.

## 8. Still unverified

- **CredFlow's live pricing page** (503 twice). Its plan prices and the
  email-only limit on Lite come from Techjockey and credfloat.in. **A trial
  signup settles it, and the India ladder rests on it.**
- **Whether Meta grants ASVA a credit line / Solution Partner status**, and on
  what volume commitment. Until then bundling runs on ASVA-owned WABAs, which
  carries the concentration risk in section 1.
- **Whether a Tally partner accepts Rs 3,000 at signing and Rs 3,000 a year
  after**, with their own onsite fee on top. One call to PrecisionTech or Advent
  settles it. If the answer is no, India has no channel and the honest move is
  to sell India direct at low volume and put everything into the Gulf.
- **Intuit's paid-tier fees** ($300-$4,500/month per a third-party summary) are
  irrelevant while ASVA is on the free Builder tier, but confirm the Builder
  call ceiling before listing.
- **TallyPrime GCC edition's HTTP XML interface** is assumed identical to the
  India edition. It almost certainly is, but it has not been tested, and the
  entire 6-8 week Gulf estimate depends on it. **Test this first in Phase 1** -
  it is a half-day of work and it de-risks the whole plan.
- **DSO_GAIN of 20%** remains modelled, not measured. It is still the single
  highest-leverage free datum available.
