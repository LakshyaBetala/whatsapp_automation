# Competitors and product-market fit

**Date:** 1 November 2026
**Caveat on sources:** US pricing below comes from vendor-adjacent review
roundups and conflicts between them. Treat every number as directional and
confirm on the vendor's own pricing page before quoting it to a customer.

---

## 1. India

| Competitor | Position | Price | Where ASVA wins / loses |
|---|---|---|---|
| **CredFlow** | The funded leader. Tally/Busy sync, cashflow analytics, drifting into lending. ~$13M raised (reports vary $5.7M-$13.1M), Stellaris / Omidyar / Flourish. | mid | **Loses** on breadth, capital and brand. **Wins** on focus and on reliability - sync failure and vanished support are the leader's two loudest complaints, which is why "reliability is the only claim to defend" in the 24 Oct GTM doc is the right call. |
| **Kenso** | Credit limits, buyer risk scoring | - | Genuinely better at risk scoring. ASVA should not compete there. |
| **Takkada** | Sits on top of an existing Tally install | low | Closest architectural analogue. |
| **TallyDekho, Kapittx, Growfin** | Various AR tools | - | Growfin/Kapittx are upmarket finance-team tools, not shop tools. |
| **TallyPrime itself** | Ships basic outstanding reports and reminders | bundled | **The real competitor.** "WhatsApp reminder software" is a commodity and arguably a Rs 150/month Tally feature. |

**The positioning consequence is already correct in the GTM doc and worth
restating:** do not compete inside "WhatsApp reminder software". ASVA is *the
collections agent for Tally shops* - it runs the chase, reads the reply, posts
the receipt into Tally, and tells the owner who to call. The receipt write-back
and the reply understanding are the parts Tally's own reminders and a generic
WhatsApp blaster cannot do.

**CredFlow being funded is validation, not a wall.** It proves the market pays,
and their move upmarket into lending leaves the Rs 3,000-15,000/month segment
underserved. Do not try to out-feature them; out-reliable them.

## 2. US and UK - the price band

| Competitor | Position | Price | Gap it leaves |
|---|---|---|---|
| **Paidnice** | QuickBooks/Xero AR automation, SMB | **from $69/mo** | Email-only reminders. The floor. |
| **BILL (AR)** | Broad AP/AR suite | $49-89/user/mo | Per-user pricing punishes teams. |
| **Chaser** | Reminders **plus escalation to human collectors** | **$259/mo** (also quoted GBP 199-899) | Human escalation is their moat and their cost. |
| **Invoiced** | Mid-market, QBO/Xero/NetSuite | **from ~$499/mo** | Too heavy and too expensive for an SMB. |
| **Upflow** | Finance teams, one-way QBO sync | on request | Upmarket. Not the same buyer. |
| **Kolleno** | AR platform | unknown | No reliable data found. |

**The gap is explicit: $69 buys email, $259 buys humans, and nothing in between
buys an AI phone call.** ASVA at **$199 with voice** sits exactly there, and the
voice agent already exists. That is the entire US positioning.

Secondary observation: Chaser's human-escalation tier proves customers will pay
~$259 for *someone else doing the chasing*. An AI doing it at $199 with better
margin is the same promise at a better price - and it is the same "legal
escalation" revenue line the GTM doc already identified for India.

## 3. Product-market fit: an honest read

PMF is not yet demonstrated. What exists is a strong *problem* signal and a
weak *purchase* signal.

**Evidence for:**
- The problem is enormous and worsening in both markets. India: ~Rs 8.1 lakh
  crore locked in MSME delayed payments, 73-day average settlement against a
  45-day statutory ceiling. US: 59% of small businesses carry 30+ day overdue
  invoices, up from 47%, $17,700 average owed.
- The value is arithmetic, not taste. Rs 1.28 lakh/month of recurring value on
  the live customer against a Rs 1,499 price (see pricing doc).
- The buyer and the payer are the same person, and the ROI is visible in their
  own books.
- The lead research independently records the pain in the customer's own terms:
  *"owner personally phones 40 parties a day to collect."*
- A real technical moat where it counts: Tally's HTTP XML quirks took months to
  get right and are now encoded and tested. Code is cheap in 2026; this
  integration knowledge is not.

**Evidence against - and this is the part to be strict about:**
- **One paying customer.** Everything above is a hypothesis with a sample of
  one. 13 business rows, 11 suspended, several of them tests.
- **No retention data.** No shop has been paying long enough to prove it renews,
  which is the only question that matters for a subscription.
- **No measured DSO improvement.** The 20% assumption underpinning the entire
  value argument is modelled. **The before/after DSO curve on RISHAB is the
  single most valuable missing datum in the business, and it costs nothing to
  collect.**
- **Two shipped features have never run for real** (payments inbox, photo-bill
  OCR). Plausible is not working.
- The failure rate is 582 of 1,021 messages in the last 7 days, worsening -
  one bug, but it means the product is not yet safe to put in front of fifty
  shops.

**Verdict:** this is a pre-PMF product with a post-PMF codebase. The engineering
is roughly a year ahead of the commercial evidence. That asymmetry is the
founder's actual problem, and it is why every gate in the master strategy is a
*customer* count, not a feature.

## 4. What would falsify the plan

Worth writing down in advance, so it is not rationalised later.

1. **Ten India calls at Rs 2,999+ produce zero trials.** Then the value story is
   wrong, and no channel fixes it.
2. **RISHAB's measured DSO improvement is under 8%.** Then the recurring value
   is a fraction of the model and the price cannot hold at any tier. Measure
   this early.
3. **RISHAB churns.** One customer churning out of one customer is a total
   signal, not a 100% churn rate to shrug at.
4. **Both app-store listings go live and send under 50 installs in 60 days.**
   Then the marketplace distribution thesis - the core of the $1M plan - is
   wrong, and cold outbound to `intl_leads.csv` becomes the fallback rather than
   the afterthought.
5. **Tally partners decline at 30% recurring.** Then India has no scalable
   channel and should be run as a small, high-price, founder-sold book while the
   US carries the growth.

Any two of these together mean stopping and rethinking, not pushing harder.
