# Realistic pricing, against verified competitor prices

**Date:** 2 November 2026
**Supersedes:** the ladders in `STRATEGY-2026-11-02-markets-and-pricing.md`
section 3-5. Those were built on review-aggregator figures that conflicted with
each other. Everything below comes from vendor pricing pages read directly,
except CredFlow (aggregators only - its own page was not reachable).

---

## 0. What changed, and why it matters

Two findings overturn the earlier advice:

1. **The Indian market sells annually, at Rs 292-833/month equivalent.** ASVA at
   Rs 699-1,499/month is **already the most expensive product in its category in
   India.** The recommendation to raise India prices to Rs 1,999-7,999 was wrong
   by 3-10x.
2. **Paidnice already does recorded, transcribed AI calls.** The claim that
   "nothing buys an AI call" - the load-bearing argument for a $199 US tier - is
   false. Voice is not a differentiator in the US.

## 1. Verified competitor pricing

### India (annual, GST extra)

| | Entry | Mid | Top |
|---|---|---|---|
| **CredFlow** (funded ~$13M) | Rs 3,499/yr (**Rs 292/mo**) | Rs 4,999/yr (Rs 417/mo) | Rs 9,999/yr (Rs 833/mo) |
| **Takkada** | Rs 4,500/yr (**Rs 375/mo**) | Rs 9,000/yr (Rs 750/mo) | Rs 24,000/yr (Rs 2,000/mo) |
| **ASVA today** (annual = 11x) | Rs 7,689/yr (Rs 699/mo) | Rs 10,989/yr | Rs 16,489/yr (Rs 1,499/mo) |

Takkada also discounts 25% for 3-year upfront (Rs 3,375/yr at entry), includes a
7-day trial, and sells **more product than ASVA**: ordering, salesman tracking,
e-invoice and e-way bill, auto-reconciliation, delivery proof, reports. Its
Tally Connector is the same architecture as ASVA's agent - a Windows program
beside Tally, two-way, books stay local.

**ASVA is priced above a more feature-complete competitor at every tier.** That
is the single most important fact in this document.

Two things Takkada charges extra for that ASVA includes as standard:
- **Sending from the shop's own WhatsApp Business number** - an early-access
  add-on for them, core for ASVA.
- **AI voice calls** - Enterprise only, billed per connected minute.

### GCC (monthly)

| Claimd | Price | Capacity |
|---|---|---|
| Starter | AED 349/mo | **15 active cases** |
| Growth | AED 799/mo | **50 active cases** |
| Enterprise | custom | unlimited |

WhatsApp + email + PDF notices, Arabic/English templates, legal notice
generator, AECB escalation. **No voice** ("without a single phone call"). **No
named accounting integration at any tier.** Every plan currently routes to a
waitlist, so it may not be live. Debtics and Kema are similar collections-shaped
tools; Pemo is AED 29/mo spend management with reminders bolted on.

**15 cases for AED 349 is the headline.** ASVA handles 100-500 parties on a
Rs 1,499 plan. On capacity, ASVA is 7-33x better value than Claimd.

### US / UK (monthly)

| Paidnice | Price | Invoices | Emails |
|---|---|---|---|
| Essentials | $69 | 150 | 600 |
| Pro | $99 | 300 | 1,200 |
| Pro | $179 | 600 | 2,400 |
| Pro | $279 | 1,000 | 4,000 |
| Pro | $489 | 2,000 | 8,000 |
| Pro | $649-799 | 3,000-4,000 | 16,000-24,000 |
| Custom | from $999 | 4,000+ | - |

SMS is a $0.10/message add-on; extra entities $29/mo. Integrates Xero,
QuickBooks Online, Stripe. **Includes calls, recorded and transcribed.** Does
**not** do WhatsApp.

| Chaser | Price | Band |
|---|---|---|
| Compact | **GBP 199/mo** | under GBP 4M revenue |
| Core | GBP 599/mo | under GBP 10M |
| Complete | GBP 899/mo | to GBP 100-200M |

10% off annual. SMS, auto-call and the payment portal are **extra**. Chaser Care
(human collections) from ~GBP 324/mo. Note Chaser tiers on **annual revenue** -
the closest thing in the market to the credit-sales axis recommended here, so
that axis is defensible rather than eccentric.

### Pricing axes actually used in the market

| Vendor | Axis |
|---|---|
| Paidnice | invoice count |
| Chaser | annual revenue |
| Claimd | active cases |
| Takkada, CredFlow | feature tier, sold annually |

Nobody tiers on outstanding, which confirms the earlier warning. Two of five
tier on a volume/revenue measure.

## 2. The strategic inversion

ASVA's genuinely unique combination is **WhatsApp + accounting-system-native +
sends from the business's own number + posts the receipt back.** Score each
market on whether that combination is worth anything:

| Market | Is WhatsApp the channel? | Does the incumbent integrate accounting? | ASVA's differentiation | Pricing power |
|---|---|---|---|---|
| **GCC** | **Yes, dominant** | **No** (Claimd names none) | **Strong** - and 7-33x the capacity | **Good** |
| India | Yes | **Yes** (Takkada, CredFlow, both cheaper + broader) | Weak - own-number and write-back only | **None. Price-capped.** |
| US / UK | **No** | Yes (Paidnice, and it has voice too) | **None** | **Poor** |

**This reverses the market ranking from 1 November.** The order by *pricing
power and differentiation*, not just by engineering friction:

1. **GCC - clear first.** Same Tally, same WhatsApp, no integrated competitor,
   and the one incumbent prices 15 cases at AED 349.
2. **India - second, for cash flow and references only.** Not a pricing
   opportunity. Hold price, sell annually, accept thin ARPU.
3. **US - third, and genuinely questionable.** 16 weeks of rebuild to enter at
   parity against a better-featured incumbent with no differentiation. **Do not
   start this until the GCC playbook works** - see section 6 for the only wedge
   that makes it defensible.

## 2b. Value and features are not the same thing

Section 1 concluded that ASVA is "priced above a more feature-complete
competitor." That is true about **features** and it is the wrong basis for a
price. Correcting it:

| | Takkada | ASVA |
|---|---|---|
| Ordering, salesman tracking | yes | no |
| E-invoice, e-way bill | yes | no |
| Delivery proof, reports | yes | no |
| **Money moved into the bank** | a reminder feature among many | **the entire product** |

Takkada's extra features are **operational conveniences**. They make a day
easier; they do not produce cash. ASVA does one thing and it is the thing that
shows up in the bank: Rs 4.08 lakh in month one on RISHAB, then Rs 13,867/month
of recurring value.

So the feature gap matters for **displacement** - a shop already running Takkada
will not switch for collections alone - and it does **not** cap willingness to
pay. A shop with Rs 40 lakh stuck will pay to unstick Rs 4 lakh regardless of
how many menu items the alternative has.

**Price against the cash moved. Position against the breadth.** The existing
line is already right: *"Keep Tally. ASVA is the collection boy who never
forgets."* Takkada is a mobile ERP. ASVA is a collections specialist. Never
compete on feature count - it is the one comparison ASVA loses and the one that
does not matter.

## 2c. Do competitors charge a one-time fee? Yes - the whole ecosystem does

This is the most useful thing in this document. **The Tally market does not buy
subscriptions. It buys a one-time licence plus an annual renewal.**

**Tally itself, the anchor in every shop owner's head:**

| | One-time | Annual renewal (TSS) |
|---|---|---|
| Silver (single user) | **Rs 22,500** | **Rs 4,500** |
| Gold (unlimited LAN) | Rs 67,500 | Rs 13,500 |
| Gold rental | - | Rs 2,250/month |

First year of TSS is included with a new licence. Figures are ex-GST and are the
most commonly listed; a few resellers quote lower, so confirm against Tally's
official list.

**The Tally add-on market, priced the same way.** From PrecisionTech - who is
already on the channel-partner list in `almmatix_sales_leads/out/channel_partners.csv`:

| | One-time | AMC |
|---|---|---|
| Starter addon | Rs 1,999+ | - |
| Business pack | Rs 4,999+ | - |
| Custom TDL development | Rs 9,999+ | **from Rs 4,999/yr** |
| Custom TDL mobile screens | Rs 25,000 - 1,50,000 | plus annual AMC |

Standalone Tally AMC runs **Rs 1,800 - 22,000/year** across providers.

**Three consequences, all in ASVA's favour:**

1. **A one-time fee is normal here, not a friction.** The earlier advice to cut
   the onboarding fee to Rs 2,500-5,000 was wrong. The market transacts
   Rs 9,999-25,000 one-time implementation fees routinely.
2. **It sidesteps the subscription comparison entirely.** Takkada at Rs 9,000/yr
   and ASVA at Rs 1,499/month are directly comparable and ASVA loses. "Rs 15,000
   to install, then Rs 8,000 a year" is a different shape, anchored against
   Tally's own Rs 22,500 + Rs 4,500, and is not a like-for-like line item.
3. **It fixes the channel.** This is the big one - see section 3b.

## 3. India - restructure to one-time plus annual

**Do not raise the subscription price.** Rs 1,499/month is already at the top of
the market. Change the **shape** instead.

### The ladder

Tiered on monthly credit sales. **One-time install fee, then annual renewal** -
the Tally shape, not the SaaS shape.

| Tier | Monthly credit sales | **One-time install** | **Annual renewal** | Yr-1 total |
|---|---|---|---|---|
| Lite | under Rs 8 L | **Rs 7,500** | Rs 4,999 | Rs 12,499 |
| Collect | Rs 8 L - 40 L | **Rs 12,500** | Rs 7,999 | Rs 20,499 |
| Recover | Rs 40 L - 1.5 cr | **Rs 18,000** | Rs 11,999 | Rs 29,999 |
| Scale | over Rs 1.5 cr | **Rs 30,000** | Rs 19,999 | Rs 49,999 |

Year 1 includes the renewal, exactly as Tally includes the first year of TSS.

**Why these numbers.** Install sits inside the Rs 9,999-25,000 band the add-on
market already transacts, and is justified by the month-one backlog recovery
(Rs 4.08 lakh on RISHAB against a Rs 18,000 fee). Renewal sits against Tally's
own Rs 4,500 TSS and the Rs 1,800-22,000 AMC band, so it reads as maintenance
rather than as a second subscription.

**RISHAB** lands in Recover: Rs 18,000 install + Rs 11,999/year. Against its
current Rs 1,499/month (Rs 17,988/year) that is **roughly flat in year two and
materially better in year one**, and it arrives as cash rather than dribbling in
monthly. Grandfather the install fee for it - it is the reference customer.

**Steady-state revenue per shop** is the renewal, blended ~**Rs 8,000/year**
(~Rs 667/month) across the mix, plus an install fee on every new sale. That is
lower recurring ARPU than the Rs 900/month modelled before, but it is paid
upfront, it does not fight the buying habit, and the install fee is what funds
the channel.

### 3b. Why this fixes the distribution channel

The channel problem was arithmetic: 30% of Rs 999/month is **Rs 250/month**,
which is not worth a Tally partner's drive to the shop.

Restructured, the partner economics look like the business they already run:

| | Partner keeps |
|---|---|
| Install fee, Collect tier (65% of Rs 12,500) | **Rs 8,125, upfront, per shop** |
| Annual renewal share (30% of Rs 7,999) | Rs 2,400/year, recurring |
| **12 shops in year one** | **~Rs 1,26,000** |

**Rs 8,125 upfront per sale is exactly the deal size PrecisionTech already
transacts** - their own custom TDL development starts at Rs 9,999 with AMC from
Rs 4,999/year. ASVA stops being an unfamiliar Rs 250/month trickle and becomes
another add-on sale in a format they have sold for years, with the install work
being five minutes instead of days of TDL coding.

Give the partner the **majority of the install fee** and keep the renewal. ASVA
gets a customer it did not have to find, install or hand-hold; the partner gets
the upfront cheque they are motivated by. That trade is the whole channel.

**This is the single highest-leverage change in the plan** - it is a pricing
restructure, not engineering, and it converts a channel that would have failed
into one that pays partners the way they expect to be paid.

**The premium must be earned narrowly.** Against Takkada, ASVA's only honest
claims are: the shop's own WhatsApp number as standard (their paid add-on),
reply understanding with promise detection, receipt write-back, and reliability.
It cannot claim breadth - Takkada does ordering, e-way bills and delivery proof.
**Do not try to match that breadth.** Stay the collections specialist.

## 4. GCC - the real opportunity

Same one-time-plus-annual shape as India - Tally's GCC channel sells exactly the
same way, and PrecisionTech's own add-on pages already list Dubai. Win on
capacity, not on price.

| Tier | **One-time install** | **Annual renewal** | Parties | vs Claimd |
|---|---|---|---|---|
| Starter | **AED 1,200** | **AED 2,400** | **100** | AED 200/mo equiv vs their AED 349 for **15 cases** |
| Collect | **AED 2,200** | **AED 4,800** | **300** | AED 400/mo vs their AED 799 for **50 cases** |
| Recover | **AED 3,500** | **AED 8,400** | **750** | no Claimd equivalent exists |

- **Lead with capacity, not discount.** "100 parties for AED 200/month against
  15 cases for AED 349" is a far stronger line than being 10% cheaper.
- Blended renewal ~**AED 4,800/year (~Rs 1,16,000)**, which is **14x the India
  renewal for the same software.** That ratio is the entire reason the Gulf comes
  before the US.
- Claimd has no named accounting integration and no voice. ASVA has Tally and a
  voice agent already built. Neither advantage exists in India or the US.
- **Verify Claimd is actually live** before treating AED 349 as the floor - every
  tier routes to a waitlist. Either the market is wide open or it has not formed.

## 5. US / UK - mirror Paidnice's banding, at parity

If and when this is built. Tier on **invoice count**, because that is what the
market compares and what an app-store buyer will check.

| Tier | Monthly | Invoices | Paidnice equivalent |
|---|---|---|---|
| Starter | **$69** | 150 | $69 - parity |
| Growth | **$169** | 600 | $179 |
| Pro | **$269** | 1,000 | $279 |
| Scale | **$449** | 2,000 | $489 |

Blended ~$180/month. Undercutting by 4-8% is not a strategy - it is positioning
as the cheaper copy, which is the weakest place a solo founder can stand against
a funded incumbent. **Hence section 6.**

**No install fee here, and monthly billing, not annual.** This is the opposite of
India and the GCC and the difference is structural, not a preference:

- App-store listings bill monthly and the platform handles it.
- US SMB software is bought self-serve, on a card, with a free trial. A setup fee
  kills app-store conversion outright.
- There is no implementation to charge for - OAuth replaces the installer.
- There is no reseller needing an upfront cheque; the marketplace is the channel.

So the US is the only one of the three markets that is a conventional SaaS
business. **It is therefore also the only one that earns a clean SaaS multiple** -
which is why it still belongs in the plan despite being the weakest on
differentiation.

## 6. The only defensible US wedge

Paidnice does email, SMS and calls. It does **not** do WhatsApp. That is the
whole gap, and it only matters for US businesses whose **customers** are on
WhatsApp:

- importers, exporters and freight forwarders
- US firms selling into Latin America, the Middle East, Africa, South and
  Southeast Asia
- diaspora-serving wholesalers and distributors

For those businesses, "chase my overseas customers on WhatsApp from my own
number, driven by QuickBooks" is something no US incumbent offers. It is a
narrow niche, which is exactly right for a first entry, and it is reachable
through the QuickBooks and Xero app stores with that positioning in the listing
copy.

**Enter the US on this wedge or not at all.** A generic "AR automation for
QuickBooks" listing competes with Paidnice on its own terms and loses.

## 7. Revised target

| Track | Customers | Recurring/yr each | **Recurring ARR** | Share |
|---|---|---|---|---|
| India | 150 | Rs 8,000 | **~$13k** | 4% |
| **GCC** | **100** | **AED 4,800** | **~$130k** | **41%** |
| US / UK | 80 | $2,160 | **~$173k** | 55% |
| **Total** | **330** | | **~$316k** | |

At 3.5-4.8x recurring ARR: **$1.1M - $1.5M.** Plus install-fee cash along the
way, which is spending money rather than valuation.

### The trade-off this model makes, stated plainly

**One-time revenue is cash, not ARR, and acquirers discount it hard.** Moving
India and the GCC to install-plus-renewal lowers headline ARR against the pure
subscription model (~$316k vs ~$387k) and therefore lowers the exit.

It is still the right call, for one reason: **the install fee mostly goes to the
partner, not to ASVA.** ASVA keeps ~35% of install and 100% of renewal, so its
own revenue stays overwhelmingly recurring - the dilution is small, and it buys
a channel that otherwise does not function at all. A slightly lower multiple on
a business that grows beats a cleaner multiple on one that cannot acquire
customers.

**India is now 4% of ARR.** Stop thinking of it as a revenue market. It is a
proving ground, a cash generator through install fees, and the source of the
reference customers the Gulf will actually check.

## 8. The levers, in order of what they are worth

1. **Restructure to install-plus-renewal (section 3b).** Turns a dead channel
   into a working one. Pricing work, not engineering. Ship this month.
2. **Sell the Gulf.** 14x the India renewal for software that already exists.
   The only real revenue decision in the plan.
3. **Annual/upfront collection.** 150 shops at a Rs 12,500 install plus
   Rs 8,000 renewal is cash in hand against a Rs 2 lakh budget - the difference
   between funding the GCC build from revenue and not building it.
4. **Price rises.** Last, and only in the Gulf. India has no headroom.

## 8b. The partner channel is contested, not empty

Takkada's pricing page lists add-ons and extra users as **"Ask your partner for
pricing,"** and prices multi-company reporting as custom. That is a company
already selling through the Tally partner channel, with partner-set pricing on
top.

So the channel is not an unclaimed opening. Competing for a partner's attention
means beating Takkada on the three things a partner actually weighs:

| | Takkada | ASVA's answer |
|---|---|---|
| Upfront cheque per sale | add-on pricing, partner-set | **Rs 8,125 on Collect, 65% of install** |
| Install effort | Tally Connector, similar | **5 minutes, one setup code, one QR** |
| Support burden on the partner | theirs to carry | **first-line only; ASVA takes the hard calls** |
| Recurring tail | unclear | **30% of renewal, for life** |

The defensible pitch to a partner is not "better product." It is **"you keep
most of the install fee, the install takes five minutes instead of two days of
TDL work, and you keep a share of every renewal."** Lead with the margin sheet,
not the feature list.

Corollary: **the 14 named partners in `channel_partners.csv` may already stock a
competitor.** Ask that question on the first call - it is free information about
the market and it tells you whether you are displacing or filling a gap.

## 9. What is still unverified

- **CredFlow's own pricing page was not read.** Its Rs 3,499-9,999/year range
  comes from aggregators that disagreed on tier structure. Confirm before using
  it in a sales conversation.
- **Claimd may not be live** - every tier routes to a waitlist. This swings the
  GCC thesis either way and is one email to find out.
- **Chaser's USD equivalents are unreliable.** The GBP revenue bands are
  current; the widely-quoted "$259 flat" looks outdated.
- **No GCC Tally-integrated competitor was found.** That is an absence of
  evidence from one search pass, not evidence of absence. Ask a Dubai Tally
  partner what their clients already use.
- **Kenso pricing: not found.**
- **Takkada's limits per tier are not published** (parties, invoices, messages
  all unstated), so the capacity comparison against ASVA's 100/250/500 is
  incomplete.
