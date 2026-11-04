# Markets and pricing, corrected

**Date:** 2 November 2026
**Supersedes:** the plan ladders in `STRATEGY-2026-11-01-pricing-and-value.md`
and the ARR mix in `STRATEGY-2026-11-01-master.md`.

> **SUPERSEDED IN PART, same day.** Sections 3-5 (the ladders) were built on
> review-aggregator prices that turned out to be wrong: the Indian market sells
> annually at Rs 292-833/month equivalent, so ASVA is already the most expensive
> product in its category there. **Use `STRATEGY-2026-11-02-pricing-verified.md`
> for all pricing.** Sections 0-2 (the RISHAB correction, the value model, the
> market-friction ordering) and 6-9 stand. The decay argument in the
pricing doc is unaffected and still holds.

---

## 0. The correction that forced this

`SYSTEM-2026-11-01.md` section 15 records RISHAB TRADING's outstanding as
**Rs 5,13,65,171**. The real figure is **Rs 40 lakh** - off by roughly 13x.

That number was load-bearing. It produced an 86x ROI and the claim that Rs 1,499
was underpriced by 8x. **Both were artefacts of the bad input.** Re-run on
Rs 40 lakh:

| RISHAB, corrected | |
|---|---|
| Outstanding | Rs 40,00,000 |
| Implied credit sales/mo | Rs 16,00,000 |
| DSO 75 -> 60 frees | Rs 8,00,000 (permanent) |
| Month 2+ recurring value | **Rs 13,867/mo** |
| Price | Rs 1,499 |
| **Price as % of value** | **10.8%** |
| **ROI** | **9.3x** |

**Rs 1,499 is close to correctly priced.** The original pricing instinct was
right and the recommendation to triple it was wrong.

**Also fix the source.** Section 15's Rs 5.13 crore is still in the system doc
and will mislead the next reader - most likely it sums synthetic `OB-<name>`
opening-balance bills, or aggregates all 13 business rows rather than RISHAB
alone. Find which, and correct the doc.

## 1. What the corrected model says

Full output in `models/value_model.py`. `carry_rate` is the local cost of
working capital (India OD ~13%, GCC ~7%, US ~9%); owner-time is scaled by FX
because an owner-hour is worth more in a richer market.

| Market | Scenario | Recurring value/mo | Price | ROI | Justified @10% |
|---|---|---|---|---|---|
| India | small, Rs 12 L | Rs 5,200 | Rs 999 | 5.2x | Rs 520 |
| India | **RISHAB, Rs 40 L** | Rs 13,867 | Rs 1,499 | **9.3x** | Rs 1,387 |
| India | large, Rs 2 cr | Rs 56,333 | Rs 3,999 | 14.1x | Rs 5,633 |
| **GCC** | **Dubai, AED 1.5M** | **Rs 1,68,190** | **AED 499** | **13.9x** | **AED 695** |
| US | small, $17.7k | Rs 1,56,630 | $199 | 8.8x | $176 |
| US | mid, $120k | Rs 4,01,687 | $399 | 11.3x | $451 |

Three readings that matter:

1. **India ARPU is structurally capped**, at roughly Rs 1,500-4,000. Not a
   pricing failure - the businesses are genuinely this size. A Rs 40 lakh book
   cannot support a Rs 8,000 subscription no matter how it is sold.
2. **The India small tier is the weakest in the book.** Rs 999 is 19.2% of
   delivered value at 5.2x ROI. Rs 699 was defensible; Rs 999 is the ceiling.
   Do not go below Rs 12 lakh of outstanding as a target customer.
3. **The same product is worth 8x more in Dubai**, because the business is
   larger and the owner's hour costs 24x more. Nothing about the software
   changes.

## 2. The market ladder, ordered by engineering friction

This is the central decision. The US is **not** the next market - it is the
third, because it requires rebuilding both of the two hardest things already
built.

| | India | **GCC** | US / UK |
|---|---|---|---|
| Tally XML reader | works | **works unchanged** | **rebuild** -> QBO/Xero REST |
| WhatsApp transport | works | **works unchanged** - WhatsApp is the dominant business channel in the Gulf | **rebuild** -> email + SMS + voice |
| Payment link | UPI | **rebuild** - local rails | **rebuild** - Stripe/ACH |
| Language | EN/Hinglish/HI/TA | EN serves expat traders; **Arabic needed** for local firms | EN |
| Compliance | GST | VAT/TRN on invoices | 10DLC, CAN-SPAM, FDCPA posture |
| Desktop app | required | **required** (Tally is local) | **eliminated** |
| ARPU | Rs 1,500-4,000 | **AED 299-999 (Rs 7,200-24,000)** | $79-399 |

**GCC is the highest ARPU per unit of new engineering in the whole plan.** The
two components that took months - the Tally HTTP XML quirks and the Baileys
transport - carry over untouched. What needs building is a payment link and
Arabic templates, not a second product.

Why the Gulf fits beyond the code:

- Tally runs a **Dubai regional HQ for MENA** and a Nairobi HQ for sub-Saharan
  Africa, so the partner channel structure already exists there.
- **TallyPrime UAE retails around AED 2,340** (~Rs 56,700) against roughly
  Rs 22,500 in India. Tally itself charges ~2.5x more in that market, which is
  the cleanest possible precedent for ASVA doing the same.
- The problem is as bad or worse: Atradius puts **~2 in 5 UAE B2B invoices
  settled late** in 2026 (the 2025 edition said ~60%), median B2B DSO ~56 days,
  and bad-debt write-offs just over 2% of receivables. A Saudi proxy figure puts
  ~58% of credit sales paid late.
- Much of Dubai's wholesale trade is run by the Indian expat business community:
  same Tally, same English, same credit culture, same WhatsApp habit.

**Honest caveat: GCC is low-code, not zero-code.** Payment rails, Arabic, VAT
fields and collecting AED from an Indian entity are all real work. Call it
6-8 weeks, against 16 for the US.

## 3. India pricing - the new ladder

Tier on **monthly credit sales**, not debtor count. Debtor and message caps stay
as safety rails inside each tier. Never tier on outstanding - ASVA's job is to
reduce it, so that would cut the price for succeeding.

| Tier | Monthly credit sales | Price/mo | Was |
|---|---|---|---|
| Lite | under Rs 8 L | **Rs 999** | Rs 699 |
| Collect | Rs 8 L - 40 L | **Rs 1,999** | Rs 999 |
| Recover | Rs 40 L - 1.5 cr | **Rs 3,999** | Rs 1,499 |
| Scale | over Rs 1.5 cr | **Rs 7,999** | contact |

- RISHAB sits in **Collect at Rs 1,999** on its Rs 16 lakh/month - a 33% rise
  from Rs 1,499, not a 5x one. Raise it at renewal, with the measured DSO curve
  in hand, or grandfather it; one reference customer is worth more than Rs 500.
- **Blended ARPU lands near Rs 2,200**, not the Rs 6,000 in the 1 November doc.
- **Annual stays 11x monthly.** Strongest retention tool available.
- **One-time onboarding fee of Rs 5,000-15,000**, scaled to tier, named *backlog
  recovery and setup*. It captures the month-1 one-off (Rs 4.08 lakh for RISHAB)
  honestly and keeps month 2 from reading as a decline.
- **Enforce the tiers.** Every live row sits on `pro` today, so the cap actually
  in force is 500 debtors for everyone. The ladder is worth nothing until
  `PLAN_LIMITS` is checked against what the customer bought.

## 4. GCC pricing

| Tier | Monthly credit sales | Price/mo | ~Rs |
|---|---|---|---|
| Starter | under AED 150k | **AED 299** | 7,200 |
| Collect | AED 150k - 750k | **AED 549** | 13,300 |
| Recover | over AED 750k | **AED 999** | 24,200 |

Observed competitor band validates this: **Claimd starts at AED 349/mo** with
WhatsApp + email reminders and Arabic/English templates; Pemo sits at AED 29/mo
as spend management with reminders bolted on. AED 549 sits above the collections
floor and below the enterprise tools, which is where the Tally-native +
own-number + receipt-write-back combination belongs.

## 5. US / UK pricing

| Tier | Monthly invoiced | Price/mo |
|---|---|---|
| Starter | under $25k | **$79** |
| Growth | $25k - 150k | **$199** |
| Pro | over $150k | **$399** |
| Bookkeeper | per client | **$89/client**, min 5 |

$199 is justified at 11.3% of value, and the model says the Pro tier has room
($451 justified against a $399 price). Note **the US value is labour, not
carry** - at 29-38 day DSO there is almost no interest to save, so the pitch is
hours, not working capital. That is the opposite of the India and GCC pitch and
the messaging must change accordingly.

**Voice holds $199.** Paidnice is $69 email-only; Chaser is $259 with human
collectors. An AI call sits in that gap and `ai_voice_agent` already exists.

## 6. Competitors, by country

| Market | Competitors | Price band | The gap ASVA fits |
|---|---|---|---|
| **India** | CredFlow (~$13M raised, drifting into lending), Kenso (credit-limit/risk scoring), Takkada, TallyDekho, Kapittx, Growfin (upmarket), **TallyPrime's own reminders** | low | Reliability and focus. Sync failure is the leader's loudest complaint. |
| **GCC** | **Claimd (AED 349+, AI collections, Arabic)**, Debtics (Dubai SME debt collection), Pemo (AED 29, spend mgmt), Kema, **TallyPrime UAE's own ageing reports** | AED 29-349+ | **Nobody does Tally-native + shop's own WhatsApp number + receipt write-back.** Claimd and Debtics are collections-agency-shaped; Pemo is spend management; Takkada is India/UPI. |
| **UK** | **Chaser** (UK-based, GBP 199+), Satago, Paidnice | GBP 199+ | Crowded, and Chaser owns the category at home. Lowest priority. |
| **US** | Paidnice ($69), BILL AR ($49-89/user), Chaser ($259), Invoiced ($499+), Upflow (on request) | $49-499 | **$69 buys email, $259 buys humans, nothing buys an AI call.** |
| **AU/NZ** | Xero-native ecosystem, Paidnice | - | Same rebuild as US; reachable free via the Xero listing once built. |
| **Africa (Kenya, Ghana)** | Tally present (3,000+ Kenyan customers claimed, dated) | very low | Tally footprint without the willingness to pay. Skip. |

UK data for context: time-to-pay ~29.3 days, ~8.3 days late, and estimates of
unpaid invoices owed to SMEs ranging from GBP 26bn to GBP 70bn depending on
source. Real problem, wrong first market - Chaser is already there.

## 7. How to hit the target, all three markets

| Track | Customers | ARPU/mo | ARR | Share of ARR |
|---|---|---|---|---|
| India | 150 | Rs 2,200 | **~$44k** | 10% |
| **GCC** | **100** | **AED 550** | **~$180k** | **41%** |
| US / UK | 80 | $229 | **~$220k** | 49% |
| **Total** | **330** | | **~$444k** | |

At bootstrapped 3.5-4.8x ARR that is **$1.6M-$2.1M**, wholly owned, from **330
customers**.

**Read the last column.** India is 45% of the customers and 10% of the revenue.
That is the honest answer to whether India can carry this: **it cannot, and
chasing 1,000 Indian shops is the most work for the least money in the plan.**

### So how does India contribute?

Not as the volume play. As three other things, all of which it is better at than
either dollar market:

1. **The proving ground.** Fast iteration, customers who answer the phone, a
   founder in the same time zone. Every objection, template and onboarding fix
   discovered here ships free to the Gulf, where the product is identical.
2. **Cash flow that funds the rest.** 150 shops at Rs 2,200 is ~Rs 3.3 lakh a
   month - that pays for living, the GCC build and the US app-store work with no
   outside capital.
3. **Reference customers the Gulf will actually check.** A Dubai trader buys
   from the Indian vendor whose Indian customers vouch for him.

Revised India target: **150 shops, not 1,000.** Through 25-30 Tally partners at
30% recurring - at Rs 1,999-3,999 that is Rs 600-1,200/shop/month to the
partner, which is thin. **Pair it with a Rs 3,000-5,000 one-time install fee
kept entirely by the partner**; that is what makes the channel worth their drive
at Indian price points.

## 8. Sequence

| Phase | When | What |
|---|---|---|
| **0** | wks 1-3 | Close the retry gate. Enforce plan tiers. Ship the India ladder. **Film the video.** Correct the SYSTEM doc's Rs 5.13 cr. |
| **1** | wks 3-16 | India to 30 paying shops. Recruit 5 Tally partners. **Measure RISHAB's real DSO curve** - it is the input every price above depends on. |
| **2** | wks 10-20 | **GCC build: 6-8 weeks.** Payment rails, Arabic templates, VAT fields. Recruit Tally MENA partners in Dubai. |
| **3** | wks 20-40 | GCC to 30 customers at AED 549. This is where the money starts. |
| **4** | wks 36-64 | US build (16 wks): QBO/Xero OAuth, email/SMS/voice, Stripe. List on both app stores. |
| **5** | yr 2-3 | 150 / 100 / 80. Then hold (~Rs 3.3 cr/yr) or sell (~$1.6M+). |

## 9. What changed from 1 November

| Claim then | Claim now |
|---|---|
| RISHAB has Rs 5.13 cr outstanding | **Rs 40 lakh** |
| Rs 1,499 is 8x underpriced | **Rs 1,499 is ~correct; Rs 1,999 at renewal** |
| India ladder to Rs 14,999 | **Rs 999 / 1,999 / 3,999 / 7,999** |
| India ARPU Rs 6,000 | **Rs 2,200** |
| 200 India shops = $162k ARR | **150 shops = $44k ARR** |
| US is the second market | **GCC is the second market; US is third** |
| 325 customers, $462k | **330 customers, $444k** - similar total, very different mix |

The target holds. The route to it changed, and the single biggest reason is that
the Gulf runs the same Tally and the same WhatsApp at eight times the price.
