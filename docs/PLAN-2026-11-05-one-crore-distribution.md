# The ₹1 crore plan: a finite list, a free report, and 250 phone calls

**Date:** 5 November 2026
**For:** Lakshya, starting from zero connections.
**This replaces:** nothing. It is the execution plan under
`STRATEGY-2026-11-04-the-next-thing.md`.

---

## 0. First: the target is much smaller than it feels

₹1 crore ARR = ₹1,00,00,000 a year. At the prices already worked out:

| Market | Price | **Customers for ₹1 crore ARR** |
|---|---|---|
| **UAE** | AED 449/mo = ₹1,30,390/yr | **77** |
| US | $99/mo = ₹1,05,732/yr | 95 |
| India | Rs 11,999/yr | 834 |

> **77 customers in the UAE. Over five years that is 1.3 customers a month.**

Not 77 a month. Not 770. **Seventy-seven, total, in five years.** One new
customer every three weeks and the target is hit with eighteen months to spare.

This is the single most important line in this document. The target was never the
hard part. Believing it was is what made it feel impossible.

## 1. The one rule that has been missing

Distribution has felt impossible because it has been treated as a **channel**
question - ads, SEO, partners, content. All of those need money, time or an
audience that does not exist yet.

> **Distribution is not a channel. It is a finite list of named humans, and a
> daily quota of conversations with them.**

The reason this has not worked yet is that the list was "SMEs in India" - which
is infinite, so no amount of work ever feels like progress. An infinite list is
indistinguishable from no list.

**A finite list is completable.** If there are 250 names and 20 are contacted a
day, the list is finished in 13 working days. At the end of it, the answer is
known for certain - which is worth more than another year of guessing.

## 2. The product decision, made

**One list. One free offer. Two paid things.**

- **Free offer (the door):** *"Will your Tally invoices pass the UAE 2027
  e-invoicing check? Here is a free two-page report."*
- **Paid thing 1 (one-time):** fix the data that will fail.
- **Paid thing 2 (recurring):** ASVA collections - sold to someone who is
  already a paying, trusting customer with their Tally already connected.

Why this order: the free offer is **mandatory and deadline-driven**, so it gets
replies. ASVA is discretionary, so it never did. **Sell what they must buy, then
sell what they should buy.** Nothing already built is thrown away.

## 3. Sell to Tally PARTNERS, not to shops

This is the correction that makes the whole plan work.

A UAE trading business will not let a 20-year-old stranger in India connect to
their accounts. That trust barrier killed the direct version of this plan.

**But a UAE Tally partner already has access to all of their clients' Tally
data, already has the relationship, and is about to have a serious problem:**
every one of their clients must be e-invoicing compliant by 1 July 2027, and if
the partner cannot deliver that, they lose the client to a partner who can.

| | Selling to shops | **Selling to Tally partners** |
|---|---|---|
| List size | ~67,000 - infinite in practice | **~50-200 - finite** |
| Access to Tally | must be earned, slowly | **they already have it** |
| Each win is worth | 1 customer | **50-500 clients** |
| Urgency | "my DSO is high" | **"I will lose my client base"** |

## 4. Build the list - exact free sources, no paid tools

**List A - UAE Tally partners.** Official and free:
`https://tallysolutions.com/mena/partners/` ("Locate a Partner"). Also
`https://tallysolutions.com/mena/locate-a-bookkeeper/`.

**List B - UAE Accredited Service Providers.** Official and free, and the page
**carries accreditation numbers and contact details**:
`https://mof.gov.ae/en/about-us/initiatives/einvoicing/einvoicing-accredited-service-providers-asps/`
plus the pre-approved list at
`https://mof.gov.ae/en/about-us/initiatives/einvoicing/pre-approved-einvoicing-service-providers/`.
Counts reported range from 41 to 80 depending on the month and on whether the
source means pre-approved or fully accredited. **Use the MoF page, not a blog.**

**List C - top-ups, all free.** Google `"Tally partner" Dubai`, then repeat for
Sharjah, Abu Dhabi, Ajman, Ras Al Khaimah, Umm Al Quwain, Fujairah. Google Maps
for the same terms - Maps gives a phone number for almost every result. LinkedIn
free search for `Tally` + `United Arab Emirates`.

**Already on disk, do not forget it:** `out/channel_partners.csv` - 14 named
Tally partners with phone numbers, including Advent (in Tally's own official
partner video) and PrecisionTech.

**Target: 250 named companies with a phone number.** Spend three hours a day for
one week. Columns: company, city, contact name, phone, WhatsApp yes/no, list
(A/B/C), date contacted, reply, next action.

A plain spreadsheet is fine. **Do not spend a rupee on tooling and do not use
any paid data credits** - these lists are published by Tally and by the UAE
government for free.

## 5. The exact daily routine

Three hours, five days a week. UAE works Monday-Friday, same as India, and is
1.5 hours behind IST - so UAE business hours are roughly 09:30-19:30 IST. The
timing below is already correct for that.

| Time (IST) | What |
|---|---|
| **10:00-11:00** | Add 20 new names to the list |
| **11:00-12:00** | Send 20 first messages (WhatsApp, voice note if no reply to text) |
| **14:00-15:00** | Follow up with everyone messaged 3 days ago and 7 days ago. Run any free reports that were requested |

**Friday 16:00-17:00:** write one short post about what that week's reports
found. Post it on LinkedIn. Not a pitch - a finding.

That is the whole job. **100 first messages a week, 400 a month.** Nothing in
this routine depends on luck, money, or anyone replying.

## 6. The exact messages

Short. No pitch. One question. WhatsApp, because Gulf trade runs on it and it
costs nothing from India.

**To a Tally partner (List A - the main one):**

> Hi [Name], I build Tally integrations. Quick question - with UAE e-invoicing
> going live 1 July 2027, have you checked whether your clients' Tally data will
> actually pass PINT AE validation? Most files I have looked at are missing
> customer TRNs and unit codes, and one missing mandatory field fails the whole
> invoice. I have a free tool that audits a company's Tally data and tells you
> exactly what will fail. Happy to run it on one of your clients at no cost so
> you can see it. Want me to?

**To an ASP (List B):**

> Hi [Name], I saw [Company] on the MoF accredited list. I build TallyPrime
> integrations - Tally has ~67,000 UAE businesses and it is the biggest ERP you
> will be onboarding. Their master data mostly is not PINT AE ready: no customer
> TRN, free-text addresses, no UNECE unit codes. That means failed validations
> in your week one. I have built a Tally readiness audit and I am looking for
> one ASP to be the Tally layer for. Worth 15 minutes?

**Follow-up at day 3 (same thread, no apology):**

> Hi [Name], bumping this in case it got buried. The free audit takes me about
> 20 minutes and costs you nothing. Want me to run one?

**Follow-up at day 7 (last one):**

> Hi [Name], I will stop here so I am not a nuisance. If e-invoicing readiness
> comes up later, I am around. Good luck with 2027.

**Rules:** never send a second message in the same minute. Never send a PDF
before they reply. Never write more than six lines. If there is no reply after
the day-7 message, stop - and mark the row "no reply", because that is data.

## 7. The free report is the unfair advantage

Everyone else cold-messaging sends a brochure. **A report about their own data
is a different category of thing**, and it is buildable in days because the
Tally reader already exists.

Build this first, before any messaging:

1. Download the UAE MoF mandatory-fields specification (V1.0, 23 February 2026)
   and the PINT AE data dictionary.
2. Point the existing Tally reader at a company and count, for each of the ~50
   mandatory fields: how many customers have no TRN, how many addresses are
   unstructured, how many stock items have no UNECE unit code, how many invoices
   would fail.
3. Output **two pages**. Page 1: a single number - *"X% of your invoices will
   fail validation today."* Page 2: the list of what to fix.

**Ship it ugly.** It does not need to be pretty, it needs to be true.

**And the reports compound into the thing that replaces connections.** After 20
of them there is a dataset nobody else on earth has: *"I audited 20 UAE Tally
companies. 83% will fail PINT AE validation on day one. Here is the breakdown."*
That single sentence is the LinkedIn post, the ASP pitch, and the credibility
that a person with no connections otherwise has to wait years for.

> **This is how someone with no network builds one: publish a finding nobody
> else has.** Not opinions. Findings.

## 8. The numbers that have to be true

400 first messages a month. Two cases:

| | Conservative | Base |
|---|---|---|
| Reply rate | 5% | 10% |
| Replies/month | 20 | 40 |
| Agree to a free report | 7 | 15 |
| Convert to paid | 2 | 4 |
| **Paid customers/year** | **24** | **48** |

**These rates are estimates, not measurements.** They are the first thing to
replace with real numbers - after month one, use the actual figures and redo
this table. Expect month one to be worse than the conservative case, because
the first hundred messages will be badly written. That is normal and it is not a
reason to stop.

Even the conservative case reaches **77 customers inside four years**, and the
partner route multiplies it, because one partner win carries 50-500 clients.

## 9. The five-year shape

| Phase | When | Goal |
|---|---|---|
| **Build the audit** | weeks 1-2 | the two-page report works on one real company |
| **Finish the list** | weeks 1-2 | 250 named companies with phones |
| **Work the list** | weeks 3-16 | all 250 contacted, 20+ free reports run, first paid work |
| **Publish the finding** | week 12 onward | one post a week; the dataset becomes the pitch |
| **Year 1** | | 15-25 paying customers. ~Rs 20-30 lakh ARR. First ASP or partner deal signed |
| **Year 2** | | 40-60 customers. Oman (Apr 2027) added. ~Rs 50-70 lakh ARR |
| **Year 3** | | **77+ customers. Rs 1 crore ARR.** ASVA now selling as the second product into the installed base |
| **Years 4-5** | | the next mandate - Germany, then the ViDA wave. Same playbook, new country |

## 10. Kill criteria - this is what makes it failure-tolerant

**No plan is foolproof, and anyone who promises one is selling something.** What
this plan has instead is **checkpoints that are measured in weeks, not years**,
so a wrong bet costs three months and not two years.

Check these honestly:

| Checkpoint | If it fails |
|---|---|
| **Week 2:** does TallyPrime 7.0 already ship a native Peppol access point? | If Tally fully closes the gap, the connector is dead - but the **master data** problem survives, because Tally cannot invent a TRN its user never typed. Keep the audit, drop the connector |
| **Week 6:** have 50 messages produced at least 2 replies? | The message is wrong, not the market. Rewrite it once and send 50 more. Only after **two** rewrites fail, change the list |
| **Week 12:** have 5 free reports been run? | If nobody will let you near their data even for free, the partner route is wrong. Switch to selling to ASPs only |
| **Week 16:** has anyone paid anything at all? | **This is the real one.** If all 250 have been contacted and nobody has paid a rupee, stop. The thesis is wrong, and you will know it with certainty instead of hope |

If week 16 fails, the next move is not another product built on a guess. It is
to take the 250 conversations already had and ask the ten friendliest people
**what they would actually pay for.** That answer is worth more than any idea
either of us can generate from here.

## 11. Tomorrow morning, in order

1. Open `https://tallysolutions.com/mena/partners/`. Copy every UAE partner into
   a spreadsheet. Stop when there are 50 rows.
2. Open the MoF ASP page. Add every provider with a contact. Stop at 40 rows.
3. Open `out/channel_partners.csv`. Add those 14.
4. Download the MoF mandatory-fields PDF. Read it once, end to end.
5. Write down which of those ~50 fields the existing Tally reader can already
   see. That list is the first version of the report.

That is day one. No code, no spending, no permission needed from anyone.

## 12. The two hard truths

**One.** The reason distribution has felt like the problem is that the list was
infinite and the product was optional. Both are now fixed - a 250-row list and a
government deadline. **The work is boring and finite now.** 100 messages a week
for 16 weeks. That is the whole secret, and it is why most people do not do it.

**Two.** The delivery fix still has to happen. ASVA at 46% delivery cannot be
the second product sold to a customer who already trusts you - it would burn the
relationship the audit bought. Four weeks, and it runs in parallel, because the
e-invoicing calendar is fixed and the delivery fix is not.
