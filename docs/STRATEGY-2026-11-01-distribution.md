# Distribution: India and US, inbound and outbound

**Date:** 1 November 2026
**Builds on:** `GTM-2026-10-24-distribution.md`, whose central insight - sell
through Tally partners, recruit five not fifty - is correct and retained. What
changes: the channel economics (see pricing doc), the target count (325 not
1,000), and the addition of a US track.

**Assets already in hand**, which the 24 October doc did not account for:

| Asset | Where | Size |
|---|---|---|
| Scored, verified Indian leads | `almmatix_sales_leads/out/verified_asva.csv` | **4,875** |
| A-tier + callable + decent | same, filtered | **989** |
| Named Tally partners, phones researched | `out/channel_partners.csv` | **14** |
| CA firms and Tally partners in list | same | 1,340 |
| International leads | `out/intl_leads.csv` | 500 |
| Lead engine (scrape, verify, enrich) | `almmatix_sales_leads/engine/` | 9 scripts |

The lead problem is solved. The calling problem is not.

---

## Part 1: India

### 1.1 The list, segmented

4,875 verified rows: 3,535 wholesale/distribution, 1,340 CA firms and Tally
partners. Tier A 2,680, B 1,571, C 624. Phone usable on 4,444. **989 are
A-tier AND marked decent AND phone-verified** - that is the call list, and it is
more than enough to find 200 customers.

Geography is already concentrated in the right places: Mumbai 453, Chennai 439,
Bengaluru 436, Pune 418, Hyderabad 414, Ahmedabad 413, Surat 396, Jaipur 389,
Rajkot 385, Indore 380, Coimbatore 377, Nagpur 375.

**Zero email addresses across all 4,875 rows.** Phone and WhatsApp are the only
outbound channels into this list. `engine/find_emails.py` exists; for this
segment it will stay mostly empty, and that is fine - these owners answer
WhatsApp, not email.

### 1.2 Outbound, in priority order

**O1. Tally partners - the primary channel.** 14 are already named with phones:
Yennes Infotec, cSoft, Rosewin, Mitsify, Umaa (Chennai); APM, Advent, Banyan,
Potout (Coimbatore); PrecisionTech (Madurai); Integrated Infosystem (Trichy);
Brilliant Technologies, Access 2, Ask Soft Tech (Hyderabad).

Start with **PrecisionTech** (already sells Tally-on-cloud at Rs 5,999/year, so
already sells recurring subscriptions - the easiest revenue-share conversation
on the list) and **Yennes** (largest client base in the home city). **Advent
Systems** appeared in Tally's own official partner video, the strongest
third-party signal present.

Terms: **30% recurring for life**, for the sale, the install and first-line
support. At the new ladder that is Rs 1,800-4,500/month per shop. Recruit five.
Do not recruit the sixth until one of the five has onboarded ten shops.
Cost: ~Rs 25,000 travel. *Kill: 10 pitched, 0 signed in 6 weeks.*

**O2. Direct founder calling, from the 989.** Not a scale channel - a learning
channel. Every objection heard here becomes partner-kit copy. 20 calls a day,
four days a week. Lead with the shop's own number: *"you are carrying roughly
Rs X stuck and phoning 40 parties a day."*
Cost: Rs 0. *Kill: 200 calls, under 5 trials.*

**O3. CA firms as prescribers - 1,340 already in the list.** A CA sees the
receivables problem in every client's books and has no product to point at.
Lower volume than partners, far higher trust. Referral fee only, no support
obligation. ICAI local chapters and study circles for reach.
Cost: ~Rs 10,000. *Kill: 25 pitched, under 3 referring.*

**O4. Trade-cluster associations.** Surat textiles, Ludhiana hosiery, Coimbatore
pumps, Rajkot engineering, Morbi tiles, Indore pharma. Each has an association
with WhatsApp groups of 200-2,000 owners. One demo at a monthly meeting is 50
warm leads, and these are the exact cities the lead list already clusters in.
Cost: ~Rs 30,000 travel. *Kill: 3 meetings, 0 trials.*

**O5. WhatsApp outbound to the 989.** The list has verified numbers and no
emails, so this is the natural channel - but it must be one message, from the
founder's own number, naming the shop and its trade, never a blast. Rs 0, and
reputationally expensive if done wrong.

### 1.3 Inbound, India

**I1. The 90-second video.** Item 6 of the SYSTEM doc's unfinished list: script
written, nothing filmed. It is the bottleneck for *every* channel above - the
partner kit needs it, the WhatsApp message needs it, the landing page needs it.
Shape already decided: the link, the bill, the payment, the phone menu. Film it
on a phone, in the shop, with RISHAB's real screen. **This is the single highest
-leverage three hours in the whole plan.**

**I2. Hindi and regional YouTube.** *"Tally me outstanding kaise nikaalein"*,
*"Tally se WhatsApp par bill kaise bheje"*. Tally tutorial content has large
audiences and almost no competition on the collections topic. Nobody technical
makes Tally content. Rs 0. *Kill: 10 videos, under 500 views each.*

**I3. Tally-adjacent SEO.** `tryasva.com` already ships `llms.txt` and
`llms-full.txt`, which is ahead of the market. Add comparison pages - *CredFlow
alternative*, *Kenso alternative*, *Takkada alternative*, *Tally collection
software* - because these are the highest-intent queries in the category and
they feed LLM answers as well as Google.

**I4. Tally partner and add-on directories.** Be listed where Tally users
already look for add-ons. Rs 0.

**I5. Fix the landing page's credibility leaks.** Live on tryasva.com today:
`Rs 0L+` and `0` placeholder stats, a `Rs 52,00,000+ collected` claim with no
methodology, and zero named customers. One real case study - RISHAB, named, with
the DSO curve - replaces all of it. Rs 0, and it gates every other channel.

### 1.4 Not doing, and why

- **Meta ads.** The 24 October decision stands: *"uses TallyPrime"* is not
  targetable. Correct, and still correct.
- **Building BUSY / Marg / Vyapar connectors.** Also already decided correctly:
  WhatsApp-forward plus Gemini OCR covers every ERP at zero integration cost
  per platform. Ship that before any second connector.

---

## Part 2: US and UK

The whole reason for this track is in the pricing doc: the same product sells
for $69-499/mo there. 125 customers at $199 is $300k ARR.

### 2.1 Why marketplaces are the answer, not ads

An Indian founder with Rs 2 lakh cannot buy US SMB attention. But both platforms
that own the customer relationship run app stores where buyers arrive
**pre-qualified, already authenticated, and already holding the data ASVA needs.**

And the platforms publish the demand themselves: **Intuit's own 2026 Small
Business Late Payments Report** says 59% of businesses carry invoices 30+ days
overdue, up from 47%, average $17,700 owed, and 55% of those on net-30 terms
have overdue invoices against 26% on immediate terms. **Xero** publishes the
payment-times series. ASVA gets to cite Intuit's research to Intuit's users
inside Intuit's marketplace.

### 2.2 Channels, in priority order

**U1. QuickBooks App Store.** The primary channel. Millions of QBO subscribers,
borrowed trust, platform SEO, one-click OAuth onboarding. Budget ~Rs 30,000 for
app review and the security questionnaire; Intuit's security review is the most
likely thing to add a month.
*Kill: 60 days live, under 50 installs.*

**U2. Xero App Store.** Same play, historically lighter review, and strong in
UK/AU/NZ where late payment is also severe. ~Rs 15,000.
*Kill: 60 days live, under 30 installs.*

**U3. The first 20 reviews.** Reviews are *the* ranking lever in both stores and
the first twenty decide the next two years. Ask every trial personally, by name,
after their first recovered payment. Rs 0 and pure hustle.

**U4. Bookkeepers and QuickBooks ProAdvisors.** The US mirror of the CA channel
and bigger. Each manages 20-100 QBO clients, and they cluster in large Facebook
groups and the ProAdvisor directory. One bookkeeper is twenty accounts. Needs
the `$89/client, min 5` tier and a multi-client dashboard. ~Rs 15,000.
*Kill: 20 pitched, under 3 trialling.*

**U5. Free tools for search and LLM answers.** *Invoice aging report generator*,
*late payment fee calculator by state*, *payment reminder email generator*,
*DSO calculator*. These rank on Google and get cited by ChatGPT, Claude and
Perplexity, which is increasingly where SMB buyers ask "best tool for X". Under
-contested today. Rs 0. *Kill: 90 days, under 300 visits/month.*

**U6. Comparison and alternative pages.** *Chaser alternative*, *Paidnice
alternative*, *best QuickBooks collections app*, *Invoiced vs*. Highest-intent
SEO that exists in this category, and the existing `compare.html` is already
58 KB of groundwork. Rs 0.

**U7. G2, Capterra, GetApp.** Free listings that rank for *best accounts
receivable software* and feed LLM answers. Rs 0.

**U8. One vertical, chosen deliberately.** Construction subcontractors, dental
and medical practices, or marketing agencies. Vertical copy converts several
times better than generic, and construction has the worst late-payment profile
in the US. Pick one after the first ten customers say which they are.

**U9. Build in public, LinkedIn first.** A 20-year-old in India automating AR
for US businesses is a genuinely good story, and there is currently **zero**
search footprint for the founder's name beyond GitHub - all upside. LinkedIn
outperforms X for SMB B2B. Rs 0. *Kill: 90 days, under 1,000 followers.*

**U10. Cold email - later, and only then.** The `intl_leads.csv` 500 exist, but
outbound before ten marketplace customers is premature: there is no proven pitch
to send. Secondary domains, verified list, tracking off. ~Rs 15,000.
*Kill: 500 sent, under 2% reply.*

**U11. AppSumo lifetime deal - probably never.** Gets 500-2,000 users and
reviews fast, but LTD revenue is one-time, support load is brutal, and acquirers
discount LTD users hard, which directly damages the exit that is the point of
this plan. Listed for completeness.

### 2.3 Sequencing the US track

Build U1 and U2 during India Phase 1 (code, not calls, so it runs in parallel).
Then U3 and U5 continuously. U4 once the multi-client dashboard exists. U8 after
ten customers. U10 after twenty.

---

## Part 3: Budget

Total under Rs 2 lakh, phased so India revenue funds the US listing.

| Phase | Spend | Line items |
|---|---|---|
| 0 - de-risk | Rs 35,000 | Official WhatsApp API + business verification; CA, GST + LUT; landing-page fixes; **film the video** |
| 1 - India channel | Rs 45,000 | Tally partner travel 25k; CA chapters 10k; partner kit + collateral 10k |
| 2 - US product | Rs 55,000 | QuickBooks review 30k; Xero 15k; 10DLC + Stripe + one hour of US counsel 10k |
| 3 - US channel | Rs 35,000 | Bookkeeper channel 15k; AI/API credits 20k (COGS - cache hard, route small models first) |
| Reserve | Rs 30,000 | **Do not spend.** |

**Rs 0 on paid ads, in either market.** Every channel above is structural. If
paid acquisition is needed, the product or the pitch is not ready.

## Part 4: The honest constraint

Nine of the eleven channels above cost nothing but time, and all of them are
gated on two things that are not money: **the video, which is unfilmed**, and
**the retry-gate bug, which makes it unsafe to add shops at all.** Three weeks of
engineering and one afternoon with a phone camera unblock the entire plan.
