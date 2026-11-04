# Strategy index

Read in this order. Nothing is deleted; where a newer doc disagrees, the
disagreement is stated in the newer one and the older is left intact as the
record of what was believed at the time.

**The one thing to carry out of all of this:** the 1-2 November docs were written
assuming a demand-side problem. `STRATEGY-2026-11-02-moat-and-icp.md` shows the
problem was supply-side - the product delivered 46% of its reminders. Fix that
before acting on any channel or pricing conclusion.

## Current

| Doc | Answers |
|---|---|
| `DO-THIS.md` | **START HERE. Open every morning. The decision: continue ASVA, prove it in India first.** 12 weeks: Meta Cloud API (wk 1-4), 95% delivery for 14 days (wk 5-6), win back the 13 shops that left (wk 7-8), trials and day-30 pay decision (wk 9-12). Week-12 rule: 3+ paying -> UAE plan; 1-2 -> fix and re-decide; 0 -> stop ASVA. |
| `PLAN-2026-11-05-bundled-messaging.md` | **Current pricing and billing.** Lite Rs 7,999 / Collect Rs 10,999 / Recover Rs 14,999 a year + GST with 500 / 1,500 / 3,000 WhatsApp messages a month included, Rs 399 per extra 1,000, 15-day trial capped at 500 messages. Resellers: Rs 2,999 setup + 10% of every year. Billing under ASVA via a Meta Multi-Partner Solution (shop keeps its own account). Embedded Signup v4 built (`wa_connect.py`, `meta_signup.py`), switched off until the Cloud API transport exists. Model: `models/annual_plan_model.py`. |
| `PLAN-2026-11-05-india-sales-kit.md` | The tools for the India plan: **payment reminders are UTILITY** per Meta's own two criteria (Rs 0.115 vs Rs 0.8631 marketing) - but `apply_discount()` and the prospecting template would make messages marketing; Meta API steps (fix the "recovery agent" website wording first); who pays Meta (the shop, ~Rs 144/month); reseller terms (Rs 0 install, 30% of year one); why inbound stopped (traffic, not the button); the free **Money Stuck Report** (upload any software's outstanding Excel) as the one thing that sells fastest; messages. Leads: `almmatix_sales_leads/out/asva_target_leads.csv` (1,046) and `asva_tally_resellers.csv` (82). |
| `PLAN-2026-11-05-uae-16-weeks.md` | **ON HOLD until the India week-12 gate passes.** The UAE execution plan. 16 weeks to 26 Feb 2027: who to contact (UAE Tally partners, 14 accounting firms from the MoF list, direct businesses), every message word for word, the discovery call questions, three video shot lists, UAE prices (AED 249/449/749 + Meta charges, tested on calls not published), how to get paid (Skydo/Xflow + Razorpay international), Meta Cloud API step by step, legal to-do, week-by-week list, gates, worst-case numbers. |
| `AUDIT-2026-11-05-uae.md` | **The evidence.** (1) **TallyPrime 7.2 already ships UAE e-invoicing and Tally is ASP no. 162503 - the e-invoicing product is dead.** (2) Reminders are built into Tally and Zoho Books - sell what happens *after* the reminder. (3) **Meta's policy prohibits "debt collection"** irrespective of licences - reverses the bundled-WABA advice; each shop owns its own account. (4) **ASVA drops every UAE phone number** (verified by running it). Full code audit with 13 fixes (~6-8 weeks), competitors, UAE/India law, payments, other software, other countries, risk register. |
| `STRATEGY-2026-11-04-the-next-thing.md` | **SUPERSEDED on its product** - the e-invoicing readiness layer is already inside TallyPrime 7.2. Its diagnosis of why ASVA is hard to sell, and its three filters, still stand. |
| ↳ 4 Nov detail (record only) | *Superseded 5 Nov - kept as the record of what was believed.* Recommended changing what gets built next. Why ASVA is structurally hard to sell (optional + value invisible before buying + price set by competitors + channel owned by someone else - four for four on the wrong side). The three filters for anything next: **mandatory or revenue-generating, priced in hard currency, billable before built.** Then the opportunity: the **global e-invoicing mandate wave** (UAE 1 Jan / 1 Jul 2027, Oman Apr 2027, Germany 2027-28, a new country every year to 2030) landing on **67,000+ UAE TallyPrime businesses**. Do NOT become an ASP (54-80 already accredited, Rs 5-7 lakh year one, ISO 27001 mandatory from Jul 2027). **The gap: ~50 mandatory PINT AE fields and missing one fails validation - and no ASP specialises in Tally.** Build readiness report -> remediation -> connector, and **sell to the 80 ASPs, not 67,000 shops** - 80 is callable by one person, and they want it more than a commission. **Billable from day minus one**, and it turns ASVA into an upsell to an existing paying customer. 30-day plan, rejected alternatives, and the kill-or-continue question (does TallyPrime 7.0 really ship a Peppol access point?). |
| `STRATEGY-2026-11-02-iteration4-platform.md` | **START HERE.** The full per-market cost sheet (what the customer pays, Meta cost, AI, infra, reseller, net), the **multi-ERP connector plan** (Tally -> QuickBooks -> Zoho Books; **Busy is harder than QuickBooks - no public API**), **Meta direct onboarding step by step**, **how to guarantee UTILITY not MARKETING** (Meta's classifier reads the body; since 9 Apr 2025 it silently approves as marketing at 7.5x - so build a category-drift monitor), US messaging stack and costs, and **the mode nobody can copy**: bill-level receipt truth (`allocate_fifo`) -> a **DSO guarantee**, plus the self-propagating distribution loop (25,000 debtor businesses/month land on ASVA's payment page). India repriced UP to **Rs 6,999/11,999/18,999** on verified volume (CredFlow Saver is 7,000 credits for the YEAR). **Margin target: 60-70% blended, so India must stay under a third of revenue.** |
| `STRATEGY-2026-11-02-iteration3-bundled.md` | **START HERE. Supersedes every pricing and market-ordering conclusion below.** Messages are **bundled into one all-inclusive price** (4/debtor/month allowance, 9-17% of the fee) because CredFlow and Takkada both quote one number. ASVA owns the WABAs and pays Meta direct at Rs 0.115 utility / Rs 1.40 UAE - **never through a BSP**, since 360dialog is EUR 49/number/month. **Two reversals: the US has NO differentiator left** (Paidnice ships AI reply reading, promise-to-pay, 2-way SMS) and the smallest pain (7.8 days late vs India's 60-75 DSO), so it goes last and cheap; **the Gulf has the only real one** - 67,000+ UAE Tally businesses and neither Claimd nor Debtics reads Tally - so it goes **first and sells DIRECT** ($112/customer vs $73 through a reseller, worth $3,900/mo on 100). India **Rs 5,999/9,999/15,999** per year (up, because CredFlow Lite is email-only), GCC **AED 249/449/749**, US **$49/99/179**. **$10k/mo net = 100 Gulf + 60 India, no US at all.** Runnable: `models/pricing_model.py`. |
| `STRATEGY-2026-11-02-pricing-final.md` | **START HERE for pricing. Read section 0b and 1b - Revision B.** Every price is at or under a named competitor price; nothing is backfilled from the target. **Install fee is zero** - no competitor publishes one. **Debtor bands are 100/250/500**, because the old 150 floor admitted 2 of ASVA's 8 shops. **ASVA pays nothing per WhatsApp message** - it sends from the customer's own number, so Meta bills the customer; neither Takkada nor CredFlow meters WhatsApp either, they meter voice (Takkada per connected minute, CredFlow IVR credits at 18 paise). India **Rs 4,999/8,999/14,999** per year, GCC **AED 299/499/799**, US **$69/149/249**. Net per customer: **India $5 (40-60%), GCC $100 (68%), US $152 (95-99%)** -> $10k/mo needs **2,027 India, 100 GCC, or 66 US.** Runnable: `models/pricing_model.py`. |
| `STRATEGY-2026-11-02-moat-and-icp.md` | **START HERE.** Why 13 of 14 shops left (46% delivery, bill-on-creation firing 0.3% of the time, markers reporting success on failure) - so **distribution was never the bottleneck.** The real moat (measured delivery, which no competitor dares publish), the 150+-debtor ICP, Lite retired, install+annual pricing for that ICP, cut the US / do the Gulf, costs, and the order of operations. **Supersedes the premise of every doc below.** |
| `STRATEGY-2026-11-02-pricing-verified.md` | Verified competitor pricing (read off their own pages): India has no price headroom, value != features, the install-fee-plus-renewal restructure that makes the Tally partner channel work. **Its ladder is refined by the moat doc for the narrow ICP.** |
| `STRATEGY-2026-11-02-markets-and-pricing.md` | The RISHAB correction and the market-friction ordering. **Its ladders are superseded above;** its market analysis stands. |
| `STRATEGY-2026-11-01-master.md` | Why 1,000 shops at Rs 999 does not reach $1M. Blockers, sequence, kill criteria, what to stop. **Sections 2-3 superseded by the markets doc.** |
| `STRATEGY-2026-11-01-pricing-and-value.md` | Does month two still justify the price? The DSO flow vs the backlog stock - **this argument stands.** **Its ladders are superseded by the markets doc.** |
| `STRATEGY-2026-11-01-distribution.md` | Every channel, India and US, inbound and outbound, ranked with costs and kill signals. Uses the 4,875 verified leads and 14 named Tally partners already on disk. |
| `STRATEGY-2026-11-01-us-product.md` | What the US version is, what changes in the code, the build order, and the three ceilings to raise before it scales. |
| `STRATEGY-2026-11-01-competitors.md` | India and US competitive maps, an honest PMF read, and what would falsify the plan. **Its "nothing buys an AI call" claim is false** - Paidnice ships recorded, transcribed calls; see the verified-pricing doc. |
| `STRATEGY-2026-11-01-video.md` | Three shot lists, ready to film. Unblocks nine of eleven channels. |
| `models/pricing_model.py` | Bottom-up pricing and margin model. Anchored prices, COGS by market, and what $10k/mo net requires in each. Self-checking. |
| `models/value_model.py` | The runnable value model behind the pricing argument. Change the assumptions and argue with it. |

## Superseded in part, retained as record (24-25 October 2026)

| Doc | Still correct | Superseded by |
|---|---|---|
| `DECISIONS-2026-10-24-economics.md` | COGS, infra costs, margin analysis, the active-debtor insight | the plan ladder, by the pricing doc |
| `GTM-2026-10-24-distribution.md` | Tally partners as the channel, recruit five not fifty, no Meta ads, WhatsApp-forward before new connectors, brand and trust signals | the 1,000-shop goal and the 25-30% of Rs 999 terms, by the master and pricing docs |
| `MVP-READINESS-2026-10-25.md` | readiness checklist | - |
| `STRATEGY.md` | earlier thinking | the docs above |

## System of record

`SYSTEM-2026-11-01.md` - the product, the stack, the live database state, and the
six findings. Every number in the strategy docs traces back to it. Read Finding 1
and section 18 before touching anything.

## The three things that block everything else

1. **The retry gate** (SYSTEM Finding 1). Unsafe to add shops until it is closed.
2. **The video** (SYSTEM item 6). Unfilmed. Blocks the partner kit and both listings.
3. **Plan tiers are not enforced** - every row is on `pro`. Revenue leaks at customer two.
