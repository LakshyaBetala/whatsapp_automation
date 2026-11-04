# Why ASVA is hard to sell, and the one thing happening right now that isn't

**Date:** 4 November 2026
**Status:** this is a recommendation to change what gets built next. It does not
supersede the pricing work - it changes what the pricing work is for.

---

## 1. The honest diagnosis: it was never the pitch

ASVA is hard to sell for four structural reasons, and none of them is fixed by a
better price, a better video, or a better channel.

| | ASVA | What sells easily |
|---|---|---|
| **Is it optional?** | Yes. A shop can keep phoning parties | **Mandatory.** A deadline, a law, a penalty |
| **Is the value visible before buying?** | **No.** "Your DSO will fall" is a promise | A number the buyer can already see is wrong |
| **Who sets the price?** | CredFlow and Takkada, at Rs 7,000-19,000/yr | Nobody. There is no comparison shelf yet |
| **Who owns the channel?** | Tally partners, who already carry Takkada | You do, or the deadline does |

Four for four on the wrong side. That is the whole story. **Efficiency products
in a price-capped market with a contested channel are the hardest thing in
software to sell**, and that is precisely what was built.

So the filter for anything next:

> 1. **Mandatory or revenue-generating. Never "efficiency."**
> 2. **Priced in dirhams or dollars. Never only rupees.**
> 3. **Billable before it is built.** The first money comes from work, not code.

## 2. What is actually happening in the world right now

There is a global forced-buying wave in e-invoicing, and it is enormous:

| Country | Deadline | Who |
|---|---|---|
| Belgium | **1 Jan 2026** (live) | all VAT-registered B2B, over Peppol |
| Poland | 1 Feb / 1 Apr 2026 | KSeF, phased by turnover |
| Greece | 1 Oct 2026 | all remaining taxpayers |
| Saudi (ZATCA) | rolling waves, Wave 24 by 30 Jun 2026 | by turnover band |
| **UAE** | **1 Jan 2027** (≥AED 50m), **1 Jul 2027** (everyone else) | **all B2B** |
| Oman | 1 Apr 2027 | large businesses |
| Germany | 2027-2028 | phased by turnover |
| Malaysia | Phase 4 from 1 Jan 2026 | penalty-free extended to Dec 2027 |
| EU (ViDA) | 1 Jul 2030 | intra-EU B2B |

This is a decade-long sequence of hard deadlines, each one creating a market
that did not exist the year before. **Every business in each country must buy
something by a date, or it cannot invoice.** That is filter 1 satisfied in the
strongest possible way.

### And it lands exactly where the existing Tally knowledge already is

The UAE is the next big one, and the UAE is **67,000+ TallyPrime businesses** -
the largest single installed base of any accounting product named in that
market. The same shops. The same ERP. The same partner network already mapped in
`out/channel_partners.csv`.

## 3. Where the actual gap is - and it is not where it looks

**Do not try to become the pipe.** The evidence is decisive:

- **54 to 80 Accredited Service Providers are already approved in the UAE.**
  Sources differ on the exact count because pre-approved and fully accredited are
  being conflated, but it is dozens either way. That layer is saturated.
- **It is also financially out of reach.** OpenPeppol membership is EUR 1,800
  sign-up plus EUR 2,750 a year at 1-10 staff, plus EUR 1,500-2,500 certification
  - roughly Rs 5-7 lakh in year one against Rs 2 lakh of capital. One vendor
  estimate puts running your own access point at **EUR 30,000-100,000 a year**
  all-in.
- **And the bar rises.** OpenPeppol has made **ISO 27001 mandatory for every
  Peppol service provider from 1 July 2027**, with interim evidence deadlines
  during 2026. That is another several lakh and months of work.

So the ASP layer is closed. **Which is exactly why the real gap is open.**

### The gap: Tally data will fail validation on day one

The UAE Ministry of Finance published its mandatory-fields specification
(Version 1.0, 23 February 2026). A tax invoice carries roughly **50 mandatory
fields** - 51 by one count, 49 for a commercial invoice - across invoice
details, seller details, buyer details, totals, tax breakdown and line items.

> **Missing even one mandatory field causes the invoice to fail ASP validation.**

And Tally's position is that it does not close this itself. The only
Tally-attributed statement found says **PINT AE mapping "will require either an
integration layer or a third-party ASP connector"**, with support arriving as "a
combination of product updates and partner ASP connectors." Even the vendor
pages claiming TallyPrime 7.0 has a built-in Peppol access point concede that
**PINT AE field configuration is still required** - customer TRN, VAT ledger
mapping, UN/CEFACT unit codes, structured addresses, specific item descriptions.
Older versions (TallyPrime 4.x, Tally ERP 9) are not ready at all.

Now consider what 67,000 real Tally companies actually hold: customer masters
with no TRN, addresses typed as one free-text blob instead of line 1 / city /
country subdivision / country code, stock items with no UNECE unit code, missing
tax category flags. **Dozens of ASPs will sign these customers and then discover
their invoices bounce.**

**Nobody among those 54-80 ASPs specialises in Tally.** They are pipes. They do
not clean master data.

## 4. The recommendation

> **Build the UAE e-invoicing readiness and connector layer for TallyPrime, and
> sell it to the accredited ASPs rather than to 67,000 shops.**

Three things, in this order:

1. **A readiness report** (days of work, because the Tally reader already
   exists). Point it at a company and it outputs: which of the ~50 mandatory
   fields are missing, how many customers have no TRN, how many items have no
   unit code, how many addresses are unstructured, and what will fail.
2. **A remediation tool** - fix that master data in bulk rather than by hand
   across thousands of ledgers.
3. **A connector** that emits PINT AE and hands off to whichever ASP the
   customer has appointed.

### Why this fixes the distribution problem rather than restating it

**The 80 ASPs are the channel, and they are 80 prospects, not 2,000.** One person
can call 80. Every one of them has the same problem - inbound Tally data that
fails validation - and none of them wants to build a Tally reader, because Tally
speaks XML over HTTP and nobody outside India has that expertise.

That is the first time in this entire analysis that **the channel has a reason to
want the product that is stronger than the commission.**

### Why it is profitable from day minus one

The readiness report is **billable before the connector exists.** It is a
read-only audit against a published government specification. No build risk, no
delivery-rate risk, no "trust me, your DSO will fall" - the output is a list of
fields that are objectively missing, measured against a Ministry of Finance PDF.

That is the opposite of ASVA on every one of the four axes in section 1.

### And it inverts the ASVA problem instead of abandoning it

This is the part worth sitting with. Selling a **mandatory** product puts you
inside the same customer's Tally, with their trust and their money already
committed. **ASVA then becomes an upsell to an existing paying customer rather
than a cold sale to a stranger.**

Sell the thing they must buy. Then sell the thing they should buy.

Nothing built so far is wasted: the Tally reader, `allocate_fifo`, the payment
page, the scorecard all survive. What changes is which door you knock on.

### And the playbook repeats

Oman is April 2027. Germany is 2027-2028. Greece, Poland, Belgium and Malaysia
are live or landing. **"The ERP-to-mandate readiness layer" is a business that
has a new country every year until at least 2030.** The UAE is simply the one
where existing Tally knowledge is worth the most.

## 5. What to do in the next 30 days

**Week 1 - build the audit, not the product.**
Download the MoF mandatory-fields PDF (V1.0, 23 Feb 2026) and the PINT AE data
dictionary. Write a read-only report on top of the existing Tally reader. Target
is a two-page PDF per company. Ship it ugly.

**Week 1-2 - get five real reports.**
Run it free on five UAE Tally businesses through the Gold Partner contacts
already on disk. Free, because the reports are the sales asset, not the revenue.

**Week 2-3 - call ten ASPs with evidence, not a pitch.**
Anonymise the five reports into one finding - *"here is what real Tally master
data looks like against the mandate; this share of your inbound Tally customers
will fail validation in week one"* - and take it to ten of the accredited
providers. The ask: be their Tally layer, either white-labelled or as a per-
connected-company licence.

**Week 3-4 - price discovery, not price setting.**
Go in with a range and let them tell you. There is **no verified competitor
pricing for a UAE Tally e-invoicing connector** - I looked and it does not exist
publicly, which is itself the signal. Anchors to reason from: TallyPrime UAE
itself sells from **AED 2,340**, and a deadline-driven mandatory purchase
commands more than a discretionary tool. **Do not publish a number before three
ASPs have told you what they would pay.**

**Running in parallel, unchanged:** the Phase 0 delivery fix. It is four weeks of
work that makes the existing product honest, and it is a prerequisite for the
upsell in section 4. It does not compete with the above - the e-invoicing work
is calendar-bound and the delivery fix is not.

## 6. What I considered and rejected, so the reasoning is auditable

| Option | Why not |
|---|---|
| **Become a Peppol access point / ASP** | Rs 5-7 lakh year one against Rs 2 lakh capital, ISO 27001 mandatory from Jul 2027, and 54-80 providers already accredited |
| **AI voice agents for US service businesses** | Genuinely hot and high-ticket, but zero domain knowledge, zero channel, and crowded with funded competitors. This is starting from nothing in a market that is already a knife fight |
| **AI automation agency** | Profitable from day one, and a real cash bridge - but it is a job. It does not compound and it cannot be sold at a multiple |
| **Micro-SaaS acquisition** | Rs 2 lakh is ~$2,250. It buys nothing with meaningful revenue |
| **Tally data API for MSME lenders** | Real budgets and a real moat, but NBFC sales cycles are 6-12 months. Fails filter 3 badly |

## 7. The risks, stated plainly

- **The window is short.** 1 Jan 2027 for large businesses, 1 Jul 2027 for the
  rest. The Tally segment is mostly the July wave, so there are roughly eight
  months of selling runway. This is a sprint. Treat it as a cash-and-credibility
  engine, not automatically a durable company - the durability comes from
  repeating it in Oman, then Germany, then the next mandate.
- **Tally might close the gap natively.** The TallyPrime 7.0 "built-in Peppol
  access point" claims come from one connector vendor's marketing and could not
  be confirmed against Tally's own release notes. **Verify this first - it is the
  single assumption the whole plan rests on.** Note that even if true, the master
  data problem survives, because Tally cannot invent a TRN its user never typed.
- **An ASP could build the Tally layer itself.** Likely, eventually. Which is why
  the sellable asset is the readiness and remediation data, not the pipe, and why
  speed matters more than polish.
- **Nothing here is validated with a buyer yet.** Five reports and ten calls
  settle it, and that is two to three weeks. **Do not build the connector before
  those calls.** That mistake - building before selling - is the one that
  produced the current situation.

## 8. Unverified, and it matters

- **The official FTA/MoF accredited ASP list** was not retrieved. Counts of 42,
  54, 70 and 80 all appear in third-party sources from different months. Get the
  real list from the Ministry of Finance before building a call sheet.
- **Whether TallyPrime 7.0 genuinely ships a Peppol access point.** One vendor
  says yes, another says TallyPrime 9 does not, and no Tally document confirms
  either. **This is the kill-or-continue question.**
- **UNECE unit code mapping** for Tally stock items - no source addressed it, and
  it may be the largest part of the remediation work.
- **UAE deadline details by wave.** The 30 Oct 2026 wave-1 ASP appointment
  deadline has passed; one source gives 31 Mar 2027 for the second group. Confirm
  against the FTA directly, because the whole sales calendar depends on it.
- **Any price point for this work.** None found publicly. Discover it on calls.
