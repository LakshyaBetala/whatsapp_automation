# ASVA master strategy, 1 November 2026

**Written for:** the founder, as the controlling document. Supersedes the GTM and
economics docs of 24 October where they conflict; those remain accurate on COGS
and on the Tally-partner insight, and are cited rather than repeated.

**Goal being solved for:** $1M of personal net worth by age 25-30, from 100%
ownership, with under Rs 2 lakh of outside spend.

**State on 1 November 2026:** 1 paying shop, 1 trial, 11 suspended. 30,344 lines
of backend, 1,245 passing tests, Rs 40 lakh of receivables under management.
The product is real. The business is one customer.

> **CORRECTION, 2 November 2026.** This document was written using
> `SYSTEM-2026-11-01.md`'s figure of Rs 5.13 crore outstanding for RISHAB. The
> real figure is **Rs 40 lakh**. Section 3's ROI table and section 2's ARR mix
> are therefore wrong, and the conclusion that India should be repriced 5x does
> not survive the correction. **Read
> `STRATEGY-2026-11-02-markets-and-pricing.md` instead for all pricing and the
> market mix.** Sections 1 (the 1,000-shop arithmetic), 4 (the channel is
> underpaid), 5 (the three blockers) and 7 (what to stop) are unaffected and
> still stand.

---

## 1. The arithmetic that breaks the current plan

The 24 October GTM doc targets **1,000 paying shops by end of 2027**. Run that
to its conclusion at today's prices:

| | |
|---|---|
| 1,000 shops x Rs 999 x 12 | Rs 1.2 crore/yr |
| In USD at Rs 89 | **~$135k ARR** |
| At a bootstrapped 4x ARR | **~$540k** |

**The goal does not reach the goal.** 1,000 shops is the hardest number in the
plan and it still lands at roughly half of $1M. It also costs the most to run:
at ten minutes of support per shop per month it is two full-time people before
any growth, against a product that today has a known retry bug and no RLS.

There are only three levers on $1M: **price, volume, market.** The current plan
pulls only volume, the most expensive one, in the cheapest market.

## 2. The correction: fewer, bigger, and in dollars

| Track | Customers | Price | ARR |
|---|---|---|---|
| India, moved upmarket | 200 | Rs 6,000/mo avg | Rs 1.44 cr (~$162k) |
| US/UK on QuickBooks + Xero | 125 | $200/mo | $300k |
| **Combined** | **325** | | **~$462k ARR** |

At a bootstrapped 3.5-4.8x ARR that is **$1.6M-$2.2M**, wholly owned. It needs
**325 customers, not 1,000**, and 125 of them pay in a currency where this exact
product already sells for $69-499/mo.

This is not a pivot. It is the same engine, repriced and repointed. See
`STRATEGY-2026-11-01-pricing-and-value.md` for why the price holds and
`STRATEGY-2026-11-01-us-product.md` for what changes in the code.

## 3. Why upmarket, not downmarket, in India

From the value model (`models/value_model.py`, run 1 Nov 2026):

> **This section is superseded.** It used the wrong outstanding figure. Corrected
> table and conclusion in `STRATEGY-2026-11-02-markets-and-pricing.md` section 1.
> In short: on Rs 40 lakh, RISHAB's recurring value is Rs 13,867/month and
> Rs 1,499 is a 9.3x ROI - **close to correctly priced.** India ARPU is
> structurally capped near Rs 1,500-4,000, so the market mix, not the India
> price, is what has to change.

The structural point that survives: the ladder tiers on *debtor count*, a cost
metric, while value scales with *credit sales volume*. A Rs 2 crore distributor
and a Rs 12 lakh shop should not sit on the same tier, and today they can.

## 4. The channel cannot work at Rs 999

The GTM doc offers Tally partners 25-30% recurring: **Rs 250/month per shop.**

A Tally partner selling a licence earns thousands up front. Rs 250/month, in
exchange for the sale, the install *and* first-line support, is not worth their
drive to the shop. The channel is the right channel and it will fail at this
price.

At the revised ladder, 30% of Rs 6,000-15,000 is **Rs 1,800-4,500/month per
shop, recurring** - Rs 22,000-54,000 a year from one customer they already own.
That is a conversation a 5-star partner takes.

**Pricing is not a separate workstream from distribution. It is the thing that
makes distribution possible.**

## 5. Three blockers before any selling

These are not polish. Each one scales into damage.

1. **The retry gate (Finding 1, SYSTEM doc).** Six dead numbers hit six times an
   hour, forever: 678 failures in 30 days, worsening. It burns plan quota, makes
   the owner's numbers lie, and is a textbook WhatsApp ban signal. One clause in
   `_already_sent` plus the escalate-branch party gap. **Onboarding 50 shops on
   top of this bug bans 50 shops' business numbers, and they will blame ASVA.**
2. **Baileys is the whole transport.** No Meta Business API in the live path.
   Acceptable at one shop; an existential dependency at a hundred, and the
   official API is already assumed by the COGS model. Migrate before 25 shops.
3. **Every live row is on `pro` regardless of what it pays.** The ladder is not
   actually enforced, so the cap in force is 500 debtors for everyone. Revenue
   leaks the moment a second customer exists.

Also outstanding and cheap: no RLS (one forgotten `business_id` from a
cross-tenant read), and the scheduler inside the web process (one worker is a
hard ceiling; move jobs out before ~20 shops).

## 6. Sequence

Phase gates are kill criteria, not milestones. Miss one and stop, do not push.

**Phase 0 - weeks 1-3. Earn the right to sell.**
Close the retry gate. Enforce plan tiers. Tell the owner about unreachable
numbers. Film the 90-second video (script is written, nothing is shot - item 6
of the SYSTEM doc's unfinished list). Ship the new ladder.
*Gate: failure rate under 5% on RISHAB for seven straight days.*

**Phase 1 - weeks 3-12. Ten paying shops at the new price, and five partners.**
Sell personally from the 989 qualified A-tier leads. Recruit five Tally partners
from the 14 already researched. Do not recruit the sixth until one of the five
has onboarded ten shops.
*Gate: 10 paying at Rs 4,000+ ARPU by week 12. If nobody pays Rs 4,000, the
value story is wrong, not the price.*

**Phase 2 - weeks 8-24. Build and list the US version.**
Channel adapter refactor, QuickBooks + Xero OAuth, email/SMS/voice, Stripe.
Submit both app-store listings. Runs in parallel with Phase 1 because India
sales are calls, not code.
*Gate: both listings live by week 24.*

**Phase 3 - weeks 24-52. Ten US customers at $149+, then document everything.**
*Gate: 10 paying US customers within 90 days of listing. If installs come but do
not convert, the problem is onboarding, not traffic.*

**Year 2-3.** 200 India + 125 US. Then hold (~Rs 3.5 cr/yr) or sell (~$1.6M+).

## 7. What to stop

- **The 1,000-shop goal.** More work than the 325-customer plan, for half the
  money. Retire the number.
- **New products.** The ITC experiment, standalone ITC Shield, BUSY/Marg/Vyapar
  connectors, and the other ~20 repos. The GTM doc is already right that
  WhatsApp-forward plus Gemini beats four ERP connectors; that still holds, and
  it is still not the priority. One product, two markets.
- **DoItForMe.** 7,800 users, no revenue, a famously bad business. It proves the
  founder can acquire users. It is not a business, and it is the largest
  competitor for his attention.
- **Hackathons and LeetCode.** 9.60 CGPA, 284 problems and three wins optimise
  for being hired. A different game than this one.

## 8. The one-line version

> The product is built and underpriced. Fix the retry bug, triple the India
> price, take the same engine to QuickBooks and Xero where it already sells for
> $69-499, and get to 325 customers instead of 1,000.

---

Companions: `STRATEGY-2026-11-01-pricing-and-value.md`,
`STRATEGY-2026-11-01-distribution.md`, `STRATEGY-2026-11-01-us-product.md`,
`STRATEGY-2026-11-01-competitors.md`. Prior art, still current on COGS and the
partner thesis: `DECISIONS-2026-10-24-economics.md`,
`GTM-2026-10-24-distribution.md`. System of record: `../SYSTEM-2026-11-01.md`.
