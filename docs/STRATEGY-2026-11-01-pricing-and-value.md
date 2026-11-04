# Pricing and value: does month two still justify the price?

**Date:** 1 November 2026
**Model:** `models/value_model.py` - run it, change the assumptions, argue with it.
**Supersedes:** the plan ladder in `DECISIONS-2026-10-24-economics.md`. That
doc's COGS work is unchanged and still correct.

> **CORRECTION, 2 November 2026 - read this first.** Every rupee figure for
> RISHAB below assumed Rs 5.13 crore outstanding, taken from
> `SYSTEM-2026-11-01.md` section 15. **The real figure is Rs 40 lakh.** On the
> correct input, RISHAB's recurring value is Rs 13,867/month, not Rs 1,28,625,
> and Rs 1,499 is a 9.3x ROI at 10.8% of delivered value - **roughly correctly
> priced, not 8x underpriced.**
>
> **What survives:** all of sections 1-3 (the stock-vs-flow argument, why the
> flow does not decay, why churn stays low, and reporting DSO instead of money
> recovered) and section 4's structural point that the ladder tiers on the wrong
> axis. These do not depend on the magnitude.
>
> **What is dead:** the ladders in sections 5 and 6, and section 7's claim that
> net per shop rises 3.6x. Use
> `STRATEGY-2026-11-02-markets-and-pricing.md` for all prices.

---

## 1. The question

> They recover their old overdue invoices in the first month. In the second month
> the money recovered is less. Is the price still justified?

This is the right question and it kills most value-based pricing. The answer is
that **month one and month two deliver different kinds of value**, and only the
second kind should ever have been what the subscription was sold on.

- **Month 1 is a stock.** A pile of aged overdue bills gets chased for the first
  time. Large, one-time, never repeatable.
- **Month 2 onward is a flow.** Outstanding refills every month from new credit
  sales. Holding DSO down is permanent work, so it has permanent value.

Pricing a subscription on the stock guarantees it looks overpriced by month
three. Pricing it on the flow means it never does.

## 2. The flow does not decay - the arithmetic

A distributor selling `S` per month on `T` days of credit carries roughly
`S x DSO / 30` outstanding at steady state. That stock is **not** drained by
collections; it is continuously refilled by new sales. The only durable thing
ASVA changes is **DSO**, and the moment it stops, DSO drifts back.

Measured on the live customer (1 November 2026):

| RISHAB TRADING | **corrected (Rs 40 L)** | ~~as first written (Rs 5.13 cr)~~ |
|---|---|---|
| Outstanding | **Rs 40,00,000** | ~~Rs 5,13,65,171~~ |
| Implied credit sales / month | **Rs 16,00,000** | ~~Rs 1,71,21,724~~ |
| DSO, before -> held | **75 -> 60 days** | ~~90 -> 72~~ |
| **Working capital freed** | **Rs 8,00,000, permanently** | ~~Rs 1,02,73,034~~ |
| Month 1 one-off aged recovery | **Rs 4,08,000** | ~~Rs 57,32,353~~ |
| Month 2+ carry saved (13% OD) | **Rs 8,667 / month** | ~~Rs 1,11,291~~ |
| Month 2+ owner time saved | **Rs 5,200 / month (10 h)** | ~~Rs 17,333 (35 h)~~ |
| **Month 2+ recurring value** | **Rs 13,867 / month** | ~~Rs 1,28,625~~ |
| Price today | Rs 1,499 | Rs 1,499 |
| **Recurring ROI** | **9.3x** | ~~85.8x~~ |

The month-2 figure is not a decayed version of month 1. It is a different,
smaller, *permanent* number - and it is still 86 times the price.

**The owner-time line is independently sourced.** The lead research for this
exact segment records the pain as *"60-75 day DSO. Owner personally phones 40
parties a day to collect."* Forty calls a day is ~35 hours a month of the
owner's own time. That alone exceeds the price at every tier.

## 3. Why churn stays low

Retention does not depend on the monthly number being big. It depends on the
customer being able to **see the regression if they stop.**

Stop ASVA and DSO drifts back to 90 within two or three months, and Rs 1 crore
re-locks. That is measurable, by the owner, in his own Tally.

Two things follow, and both are product work, not sales work:

1. **Report DSO, not "payments received today."** The current end-of-day digest
   reports activity, which is noise. A monthly line - *"your DSO was 90 days in
   June, it is 71 today, that is Rs 1.02 crore not stuck"* - is the renewal
   conversation, and it arrives before the invoice. The 24 October GTM doc
   already chose *Money Recovered Through ASVA* as the north star; **DSO is the
   better metric, for exactly the reason in section 1.** Money Recovered falls
   after month one by construction and therefore reads as decline. DSO does not.
2. **Chase forward, not just backward.** A product that only chases overdue
   bills does genuinely run out of work. ASVA already sends a bill minutes after
   it is created and reminds on a cadence derived from each party's credit
   period - that is prevention, and prevention is the recurring half of the
   value. Lean the messaging on it.

## 4. The ladder is tiered on the wrong axis

Today's tiers are **active debtors**: 100 / 250 / 500. Debtor count is a *cost*
metric - it predicts message volume and therefore COGS. It does not predict
value.

| Shop | Outstanding | Recurring value/mo | Price | Justified at 10% of value |
|---|---|---|---|---|
| Small | Rs 12 L | Rs 5,200 | Rs 699 | Rs 520 |
| Mid | Rs 60 L | Rs 19,500 | Rs 1,499 | Rs 1,950 |
| RISHAB | Rs 40 L | Rs 13,867 | Rs 1,499 | **Rs 1,387 - already there** |

Rs 699 for the small shop is right. The large shop is underpriced ~8x. Both can
sit on the same tier, because 286 debtors and 1,000 debtors are the same price
band while Rs 12 lakh and Rs 5 crore of exposure are not.

### Do not tier on outstanding either

The obvious fix - tier on outstanding - is a trap. ASVA's job is to *reduce*
outstanding, so the customer would get a price cut for success and ASVA would
have an incentive against working. Tier on **monthly credit sales**: it is the
throughput that generates the value, it is stable or growing, and it is already
in the Tally sync.

## 5. The new ladder, India

Tiered on monthly credit sales. Debtor and message caps stay as **safety rails**
inside each tier, not as the price axis.

| Tier | Monthly credit sales | Price/mo | Replaces |
|---|---|---|---|
| Lite | under Rs 10 L | Rs 999 | Lite 699 |
| Collect | Rs 10 L - 50 L | Rs 2,999 | Collect 999 |
| Recover | Rs 50 L - 2 cr | Rs 7,999 | Recover 1,499 |
| Scale | over Rs 2 cr | Rs 14,999 | Custom |

Blended ARPU at a realistic mix lands near **Rs 6,000**, which is the number the
master strategy's 200-shop India plan is built on.

- **Annual stays 11x monthly.** Best retention tool available, plus the float.
- **Add a one-time onboarding fee of Rs 10,000-25,000**, scaled to tier, named
  for what it is: *backlog recovery and setup*. It captures the month-1 stock
  honestly, front-loads cash when cash is scarcest, and - the real reason -
  **separates the one-off from the recurring so month two is not read as a
  decline.**
- **Grandfather RISHAB.** One paying customer is worth more as a reference and a
  case study than as Rs 6,500 of extra ARR. Raise at renewal, with the DSO
  number in hand.

### Enforce the tiers

Every live row is on `pro` today regardless of what it pays, so the cap actually
in force is 500 debtors for everyone. The new ladder is worth nothing until
`PLAN_LIMITS` is enforced against the row the customer actually bought.

## 6. The new ladder, US

The US band for this exact product, from competitor pricing (see
`STRATEGY-2026-11-01-competitors.md`): Paidnice from **$69**, BILL AR $49-89/user,
Chaser **$259**, Invoiced **$499+**.

| Tier | Monthly invoiced | Price/mo | Why |
|---|---|---|---|
| Starter | under $25k | $79 | At Paidnice, the email-only floor |
| Growth | $25k - 150k | **$199** | Above Paidnice, below Chaser. **Voice calls included.** |
| Pro | over $150k | $399 | Multi-entity, priority |
| Bookkeeper | per client | $89/client, min 5 | Channel pricing, see distribution doc |

$199 is the load-bearing tier. It is justified not on interest saved - US DSO is
29 days, not 90 - but on **labour**: a US owner or bookkeeper spends 4-6 hours a
month chasing at $50-100/hour, which is $200-600 of cost against $199 of price,
before any cash-flow benefit. The average US small business is owed **$17,700**
and 59% have invoices 30+ days overdue.

**Voice is what holds $199.** Paidnice at $69 is email reminders. Chaser at $259
escalates to humans. An AI follow-up *call* at $199 sits in the gap, and the
voice agent already exists in `ai_voice_agent`.

## 7. What this does to COGS

The 24 October economics doc models 76-85% margins at Rs 999-1,499 with COGS of
Rs 141-365. Those COGS are per-shop and do not move when the price triples -
message volume is driven by debtor count, which the safety rails still cap.

| | Old | New |
|---|---|---|
| Collect price | Rs 999 | Rs 2,999 |
| COGS (unchanged) | Rs 225 | Rs 225 |
| Partner share @ 30% | Rs 250 | Rs 900 |
| **Net to ASVA** | **Rs 524** | **Rs 1,874** |

**Net per shop goes up 3.6x while the partner's cut goes up 3.6x too.** This is
the single change that makes the Tally-partner channel economically real.

## 8. Open risks

- **Rs 2,999 is a 3x raise and will be tested on the first ten calls.** If it
  does not land, the failure is the value story, not the number: the DSO figure
  must be on screen before the price is said. Sell the Rs 1.02 crore first.
- **The 10% of value heuristic is a heuristic.** It is defensible and
  conventional; it is not a law. The justified-price column is a ceiling to aim
  at, not a floor to hold.
- **Owner-hour at Rs 500 is an assumption**, not a measured wage. The model is
  deliberately conservative on it; the carry-interest line carries most of the
  value at every tier above Lite.
- **DSO_GAIN of 20% is modelled, not measured.** ASVA has one customer and no
  before/after DSO series yet. **Measuring the real DSO curve on RISHAB is the
  highest-value data collection available, and it is free.** Do it before the
  price raise if there is time, and after it regardless.
