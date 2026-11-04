# Pricing and margins, built bottom-up. India plus global, in parallel.

**Date:** 2 November 2026
**Model:** `models/pricing_model.py` - runnable, self-checking, every price
carries its competitor anchor.
**Supersedes:** the ladders in `STRATEGY-2026-11-02-moat-and-icp.md` section 4
and `STRATEGY-2026-11-02-pricing-verified.md` section 3.

> ### REVISION B, same day - sections 1, 2 and 3 below are superseded
>
> Three claims were checked against vendor pages and all three changed the
> answer. **The ladders in this revision are in section 1b. Sections 1, 2 and 3
> are kept as the record of what Revision A concluded.**

---

## 0b. Revision B - what the vendor pages actually say

### Finding 1: neither Takkada nor CredFlow sells WhatsApp messages separately

This was the question asked, and the answer is no - with a twist that matters
more than the question did.

| Vendor | WhatsApp | What IS metered separately |
|---|---|---|
| **Takkada** | shared business number on **every plan**; its own comparison table prices a provider number as "usually built into the tool's price" | **AI calling, billed per connected minute.** Own-number WhatsApp is a paid early-access add-on |
| **CredFlow** | reminder product advertises **unlimited WhatsApp and email** | **credits** - 1,000 (Lite) / 7,000 (Saver) at **18 paise each** - which buy **SMS and IVR**, not WhatsApp |

So the category includes WhatsApp in the licence and **meters the expensive
channel instead.** Two consequences:

1. **ASVA cannot bill WhatsApp separately in India.** The market has already set
   the expectation that reminder messages are part of the price. Trying to
   charge for them is a reason to pick CredFlow.
2. **Voice is the metered add-on, and that is now anchored.** Takkada bills AI
   calling per connected minute; CredFlow sells IVR credits at 18 paise. When
   ASVA ships calling, meter it. Do not put it in the licence.

### Finding 2: ASVA does not pay for WhatsApp at all - this is the big one

ASVA sends from the **customer's own number** (QR today, own WABA later).
Takkada's own table spells out who pays in that case: *your own number means
per-message charges plus whatever the tool charges to run it* - i.e. **Meta
bills the customer, not the vendor.**

So the per-message term comes out of ASVA's COGS entirely:

| | Revision A | **Revision B** |
|---|---|---|
| ASVA COGS, India | Rs 221-437/shop/mo | **Rs 125 flat** (AI 40 + infra 85) |
| ASVA COGS, GCC | Rs 305-845 | **Rs 125 flat** |
| ASVA COGS, US | Rs 325 | Rs 325 (email is genuinely ASVA's cost) |

Revision A had ASVA absorbing message costs it never pays. It also mis-estimated
the UAE rate badly: **UAE utility is $0.0157 = ~Rs 1.40/message**, not Rs 0.40 -
**3.5x higher.** Had ASVA been absorbing it, the Gulf plan would have been
wrecked. It does not absorb it, so instead this becomes a **disclosure
obligation**: a 250-debtor Dubai customer will see ~Rs 1,050/month on their own
Meta bill. Say so on the pricing page. It is 9% of the fee, and a buyer who
discovers it later churns.

### Finding 3: no competitor publishes an install fee, so ASVA's is zero

Checked both pricing pages. Takkada publishes plan prices and says add-ons are
partner-quoted - **no setup fee anywhere.** CredFlow lists Lite/Saver/Premium
annuals - **no setup fee.** Busy's add-ons are one-time, but they are the
*whole product* at Rs 2,900-3,900, not a fee on top.

**The install fee is retracted to zero.** Revision A's Rs 6,000-15,000 was
already a climb-down from Rs 25,000-40,000, and it was still wrong: in a
category where every competitor sells annual-only, a setup fee is a line item
the buyer uses to say no, and a partner has to defend it on the call.

What replaces it, with no loss: **India is annual-prepay anyway.** 60 shops at
Rs 8,999 collected upfront is **Rs 5.4 lakh at signing, Rs 3.78 lakh after the
partner's 30%** - more non-dilutive cash than Revision A's install fee produced,
from a price the buyer does not argue with.

**The partner is paid out of that annual: 30% of year one = Rs 2,700 cash at
signing** on the mid tier, not Rs 225/month. The partner may also charge their
own onsite-visit fee and keep 100% of it - which is exactly how Takkada handles
it, with add-ons priced by the partner.

### Finding 4: the debtor floors were invented

ASVA's own 8 shops with known active-debtor counts: **286, 176, 124, 88, 53, 53,
8, 1.**

> Revision A's 150-debtor floor admitted **2 of 8.** The ICP was a market of two.

Bands now follow the observed distribution - and land back on **100 / 250 / 500**,
which is what `DECISIONS-2026-10-24-economics.md` had in the first place. That
doc was right and I overrode it on no evidence.

## 1b. The ladders, Revision B

Every row is at or under a named competitor price. Nothing is backfilled.

**India** - annual, GST extra, **no install fee**:

| Tier | Debtors | Annual | /mo | Anchor |
|---|---|---|---|---|
| Collect | ≤100 | **Rs 4,999** | Rs 417 | **= CredFlow Lite Rs 4,999**, ~ Takkada Momentum Rs 4,500 |
| Recover | 101-250 | **Rs 8,999** | Rs 750 | undercuts **both** Takkada Copilot Rs 9,000 and CredFlow Saver Rs 9,999 |
| Scale | 251-500 | **Rs 14,999** | Rs 1,250 | **= CredFlow Premium Rs 14,999**; far under Takkada Enterprise Rs 24,000 |

**GCC** - monthly, no install. Claimd is **confirmed live** (claimd.io, 14-day
trial, no card) and there is a **second** competitor, Debtics at AED 499/mo, so
the top tier comes down from AED 899:

| Tier | Debtors | Price/mo | Anchor |
|---|---|---|---|
| Starter | ≤100 | **AED 299** | under Claimd's AED 349 entry, at ~7x their 15-case cap |
| Growth | 101-250 | **AED 499** | **= Debtics Growth AED 499**; under Claimd AED 799 at 5x the cases |
| Scale | 251-500 | **AED 799** | **= Claimd Growth AED 799 exactly**, for 10x their 50-case cap |

**US** - monthly, self-serve, no reseller:

| Tier | Debtors | Price/mo | Anchor |
|---|---|---|---|
| Starter | ≤100 | **$69** | **= Paidnice Essentials $69 exactly** |
| Growth | 101-250 | **$149** | under Paidnice Pro-600 $179 |
| Scale | 251-500 | **$249** | under Paidnice Pro-1000 $279 |

Paidnice meters **invoices**, not debtors - a 250-debtor shop on 45-day terms
holds far more than 250 open invoices, so these bands sit low on purpose and
there is headroom later once the invoice-count mapping is measured.

### Margins and what $10k/month net takes, Revision B

| | India | GCC | US |
|---|---|---|---|
| Revenue/mo | Rs 417-1,250 | Rs 7,236-19,336 | Rs 6,141-22,161 |
| ASVA COGS | **Rs 125 flat** | **Rs 125 flat** | Rs 325 flat |
| Partner 30% | Rs 125-375 | Rs 2,171-5,801 | none |
| **Net margin** | **40-60%** | **68-69%** | **95-99%** |
| **Net/customer/mo** | **$5** | **$100** | **$152** |
| **Customers for $10k/mo** | **2,027** | **100** | **66** |

India's net per customer **fell** from $6 to $5 even though COGS dropped,
because honest prices fell further than the saved message cost. That is the
right direction of travel: the margin *percentage* improved (41-46% to 40-60%)
and the absolute number got smaller. **Say the small number.**

Mixed book, unchanged shape: 60 India + 50 GCC + 40 US = **$11,372/month net**,
and **India is 40% of the customers and 2.6% of the profit.**

---

## 0. Two errors in the previous docs, corrected

**Error 1: prices were reverse-engineered from the $10k target.** The
Rs 15,000-40,000 install and Rs 12,000-30,000 annual in the moat doc were set at
the level that made the arithmetic work, then justified afterwards. That is
backwards and it would have been found out on the first partner call. Every
price below is set from a competitor anchor, and the target is whatever falls
out of it.

**Error 2: the tiering axis flip-flopped.** The pricing docs said "tier on credit
sales, never on debtor count," then the moat doc tiered on debtor count. Both
were half right, and the resolution is that they are two different jobs:

> **Active debtors is the published meter. Value sets the price levels.**

Debtor count is countable from Tally, verifiable by the customer, ungameable,
and it is what actually drives COGS. Monthly credit sales is the better proxy
for *value*, but auditing a customer's turnover to assign them a tier is
invasive and gameable. So: meter on debtors, and choose how much each debtor
band costs by what that size of shop gets out of it. Paidnice meters on invoice
count for the same reason; Chaser meters on revenue.

## 1. India - the ceiling is Takkada, and it is low

> **REVISION A, superseded by 1b.** The install fee here is retracted to zero,
> the 150-debtor floor admitted 2 of ASVA's 8 shops, and the COGS absorbs
> message costs ASVA does not pay. Kept as the record.

Anchors, all verified from vendor pages:

| | |
|---|---|
| Busy auto-reminder add-ons | **Rs 2,900-3,900 one-time** |
| CredFlow | Rs 3,499-9,999/year |
| Takkada Momentum -> Copilot | Rs 4,500 -> **Rs 9,000**/year |
| Takkada Enterprise | **Rs 24,000/year** - the ceiling |
| Tally custom TDL | Rs 9,999-1,50,000 one-time + Rs 4,999/yr AMC |

| Tier | Debtors | **Annual** | /mo | Install | Anchor |
|---|---|---|---|---|---|
| Collect | 150-300 | **Rs 9,000** | Rs 750 | Rs 6,000 | **equals** Takkada Copilot. Not above it. |
| Recover | 300-500 | **Rs 15,000** | Rs 1,250 | Rs 10,000 | between Copilot 9k and Enterprise 24k |
| Scale | 500+ | **Rs 22,000** | Rs 1,833 | Rs 15,000 | just under Takkada Enterprise |

Lite stays retired - below 150 debtors a Rs 3,900 blaster serves the shop better
and the shop will work that out.

**The install fee is not a revenue line. It is how the partner gets paid.** At
65% to the partner, ASVA keeps only Rs 2,100-5,250 of it. Note also that ASVA's
install is genuinely five minutes (setup code, pick company, scan QR) - charging
Rs 40,000 for five minutes, as the previous doc did, is not defensible and a
Tally partner would have said so on the first call. Rs 6,000-15,000 sits credibly
between the Rs 3,900 blaster and Rs 9,999 custom TDL.

### India margins are 41-46%, not 76-85%

This contradicts `DECISIONS-2026-10-24-economics.md` and the economics doc is
wrong for the ICP, for two reasons it could not have known: it modelled Baileys
(zero message cost) and it had no partner share.

| | Collect | Recover | Scale |
|---|---|---|---|
| Revenue/mo | Rs 750 | Rs 1,250 | Rs 1,833 |
| COGS (WhatsApp API + AI + infra) | Rs 221 | Rs 317 | Rs 437 |
| Partner, 30% of renewal | Rs 225 | Rs 375 | Rs 550 |
| **Net to ASVA** | **Rs 304 (41%)** | **Rs 558 (45%)** | **Rs 846 (46%)** |
| **In dollars** | **$3/mo** | **$6/mo** | **$10/mo** |

COGS rises with debtor count (3 messages/party/month at Rs 0.16) while the price
ceiling does not move, so **margin does not improve much as the customer gets
bigger.** Blended net: **Rs 569/shop/month, about $6.**

Levers, honestly: dropping to 2 messages/party/month cuts COGS ~33%; selling the
largest shops direct returns the 30%. Neither changes the order of magnitude.
**India is a ~45% net margin business at best. That is the deal.**

## 2. GCC - 11-19x India's net, same software

> **REVISION A, superseded by 1b.** Prices come down to AED 299/499/799 against
> a second confirmed competitor (Debtics AED 499), and the UAE message rate was
> under-estimated 3.5x - though it is the customer's bill, not ASVA's.

Anchor: **Claimd at AED 349/mo for 15 active cases**, AED 799/mo for 50. Sold
monthly, with no named accounting integration and no voice. So ASVA sells monthly
here too, and competes on capacity rather than price.

| Tier | Debtors | Price/mo | Net/mo | Anchor |
|---|---|---|---|---|
| Starter | 150 | **AED 349** | Rs 5,607 (**$63**) | Claimd's exact entry price, for **10x their capacity** |
| Collect | 350 | **AED 599** | Rs 9,602 (**$108**) | under their AED 799, for **7x** the capacity |
| Recover | 600 | **AED 899** | Rs 14,384 (**$162**) | above their top published tier; no equivalent |

**Net margin 66% at every tier**, after a 30% partner share and a higher GCC
WhatsApp template rate (~Rs 0.40/message). Blended net **$111/customer/month -
19x India's $6.**

No install fee: Claimd sells monthly self-serve, so an install fee here would be
a reason to pick them. Partners still get 30% recurring, which at AED 599 is
AED 180/month per shop - far better than India's Rs 225.

## 3. US - the best margins of the three, and that reverses earlier advice

> **REVISION A, superseded by 1b** on prices only ($69/149/249). The reversal
> argued here - that the US has the best unit economics and must not be cut -
> **stands and is strengthened**: it is the one market with no partner share.

Anchor: Paidnice, read from its pricing page - $69/150 invoices, $99/300,
$179/600, $279/1,000, $489/2,000. Match the bands.

| Tier | Debtors | Price/mo | Net/mo | Anchor |
|---|---|---|---|---|
| Starter | 150 | **$79** | Rs 6,706 (**$75**) | between Paidnice $69 and $99 |
| Growth | 400 | **$169** | Rs 14,716 (**$165**) | Paidnice Pro-600 is $179 |
| Pro | 650 | **$279** | Rs 24,506 (**$275**) | Paidnice Pro-1000 is $279 - exact parity |

**Net margin 95-99%.** Two structural reasons, and they are the real finding:

1. **No reseller.** The app store is the channel, so no 30% share.
2. **COGS is flat at ~Rs 325/month regardless of debtor count**, because email
   costs nothing per message. India and GCC COGS scale with debtors; the US does
   not. **A 650-debtor US customer costs the same to serve as a 150-debtor one
   and pays 3.5x more.**

> **This reverses the moat doc's advice to cut the US.** On honest margins the US
> is the strongest market ASVA has. It is simply the slowest to reach - 16 weeks
> of rebuild - and the weakest on differentiation. Sequence it second, do not
> drop it.

## 4. What $10,000/month of net profit actually takes

At the anchored prices above, with no inflation:

| Market | Net/customer/mo | **Customers needed alone** |
|---|---|---|
| India | **$6** | **1,563** |
| GCC | $111 | **90** |
| US | $172 | **58** |

**That is the entire argument for going global, and it needed no price
inflation to make.** India at an honest, competitive, market-anchored price
requires 1,563 customers for $10k/month. The US requires 58.

A mixed book that clears it, running both markets in parallel:

| Market | Customers | Net/mo |
|---|---|---|
| India | 60 | $384 |
| GCC | 50 | $5,542 |
| US | 40 | $6,881 |
| **Total** | **150** | **$12,806/mo** |

**India is 40% of the customers and 3.0% of the profit.**

That is not a reason to abandon India. It is a reason to be precise about what
India is for:

1. **Reference customers** the Gulf will actually check, in the same language
   and the same trade.
2. **Install-fee cash** while the dollar markets are being built - 60 shops at
   Rs 6,000-15,000 install, even at 35% kept, is Rs 1.3-3.2 lakh of non-dilutive
   cash.
3. **The iteration loop.** Customers who answer the phone, in the founder's time
   zone, on a product identical to the Gulf version.

What India is **not** is a profit centre, and no honest price makes it one.

## 5. Sequence - both markets, in parallel, after delivery

The parallelism is possible only because the work types differ: India is phone
calls, the Gulf is 6-8 weeks of code then calls, the US is 16 weeks of code then
a listing.

| Phase | Weeks | India | Global |
|---|---|---|---|
| 0 | 1-4 | **Fix delivery.** Server-side sessions, retry gate, marker-lies bug, `db.py` pagination, automated renewal, delivery report | - |
| 1 | 5-16 | Win back SUPREME + G AND G. 10 ICP shops at the new ladder. 5 Tally partners | **GCC build**: payment rails, Arabic, VAT fields |
| 2 | 17-28 | 30 shops via partners | **GCC: first 20 customers** at AED 349-899 |
| 3 | 24-40 | 60 shops, hands-off through partners | **US build**: QBO/Xero OAuth, email, Stripe |
| 4 | 40-56 | maintain | **US listing + 40 customers.** GCC to 50 |

*Phase 0 gate: 95%+ measured delivery on RISHAB for 14 consecutive days. Nothing
in Phase 1 starts before this - a Tally partner sold on a 46%-delivery product
is permanently lost.*

End state, ~14 months out: **150 customers, ~$12,800/month net.** The $10k target
is met by the Gulf and the US; India supplies the references and the cash that
pay for both.

## 6. Reliability is the thing being priced

Every price above assumes the delivery fix has landed. It is not a side
condition - **it is the product attribute these prices are charging for.**

Takkada, CredFlow and every Busy add-on run the same laptop-resident
architecture that delivered 46% here, and none of them publishes a delivery
rate. A measured, published number is what justifies sitting at Takkada
Copilot's price with fewer features, and at Claimd's price with ten times the
capacity.

Without it, none of these prices hold and the honest ladder is the Rs 3,900
blaster band.

## 7. What is still unverified

> **Revision B resolved two of these.** Claimd is **live** - claimd.io publishes
> AED 349 (15 cases) / AED 799 (50 cases) / Enterprise custom with a 14-day
> no-card trial - so the Gulf ladder rests on a real price point, and Debtics at
> AED 499 is a second one. The **UAE utility rate is $0.0157 (~Rs 1.40)**, 3.5x
> my estimate, but it is the customer's Meta bill, not ASVA's, so it changes
> disclosure rather than margin. The three below still stand, plus one new one:
> **whether a Tally partner accepts Rs 2,700 at signing and Rs 2,700 a year
> after, with their own onsite fee on top.** That is the call to make.

- **App-store revenue share** for QuickBooks and Xero is assumed to be zero in
  the US margin figures. If either takes 15-20%, US net falls to ~$140/customer
  and the US requires ~71 customers rather than 58. Check both developer terms.
- **GCC WhatsApp template rates** are estimated at Rs 0.40/message. Confirm the
  UAE rate card; it is the largest single input to the 66% GCC margin.
- **3 messages per debtor per month** is the product guardrail, not a measured
  average. Real volume changes India COGS materially.
- **Whether a Tally partner accepts 30% of Rs 9,000/year** (Rs 225/month) plus
  65% of a Rs 6,000 install. The install share is what makes it plausible; it is
  still the weakest assumption in the India plan and one phone call settles it.
- **Claimd's liveness.** Every tier routes to a waitlist. If it has not launched,
  AED 349 is not a validated price point, and the GCC ladder is resting on a
  competitor that may not exist.
