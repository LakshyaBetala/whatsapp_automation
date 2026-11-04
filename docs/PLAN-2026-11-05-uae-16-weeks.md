# The 16-week UAE plan, in plain words

> **ON HOLD - starts only after the India week-12 decision (29 January 2027),
> and only if 3+ of the 13 shops that left are paying again.** See `DO-THIS.md`.
> Reason: no UAE business will buy a product that has never worked anywhere. The
> content below stands; only the start date moved. Read section 1 onwards when
> the India gate passes.

**Start (original, superseded):** Monday 9 November 2026. **End:** Friday 26 February 2027.
**Evidence behind every line:** `AUDIT-2026-11-05-uae.md`.
**Leads already saved:** `newwww/uae-einvoicing/leads/uae-accredited-service-providers.csv`
(84 companies from the UAE Ministry of Finance list, with names, emails and phones).

---

## 1. What we are building - one paragraph

**ASVA for UAE Tally businesses.** It reads who owes money from TallyPrime every
day. It sends a polite reminder from the shop's own WhatsApp number. Then it does
the part nobody else does: **it reads every reply** - "will pay Friday", "send the
statement", "cheque ready on the 20th", "already paid" - logs each promise,
follows up on the promised day, stops the moment Tally shows the money, and every
morning tells the owner exactly who to call. Tally can send a reminder. **ASVA
handles what happens next.**

What we are **not** building: an e-invoicing tool (TallyPrime 7.2 already does
it), a reminder blaster (Tally, Zoho and a free plugin already do it), anything
called "debt collection" (WhatsApp bans it), legal notices (not on WhatsApp, not
in the UAE).

## 2. Who we contact - in this order

| # | Who | How many | Where the list comes from |
|---|---|---|---|
| 1 | **UAE Tally partners** (resellers) | ~40 | `tallysolutions.com/mena/partners/` - see "how to pull it" below |
| 2 | **UAE accounting firms on the MoF list** | 14 | the CSV, rows marked `A` |
| 3 | **PrecisionTech** (has a Dubai practice) | 1 | already in `out/channel_partners.csv` |
| 4 | **UAE trading businesses directly** | ~100 | Google Maps, free (below) |
| 5 | **UAE accountants on LinkedIn** | ~50 | LinkedIn free search (below) |

**Why partners and accounting firms first:** between now and July 2027 they will
touch **every** client for the e-invoicing upgrade. They are already in the room.

**How to pull the Tally partner list (5 minutes, by hand):** open
`tallysolutions.com/mena/partners/` -> Country: **U.A.E** -> Search. Copy every
result (name, city, phone, email) into the sheet. Repeat with Location set to
Dubai, Sharjah, Abu Dhabi, Ajman.

**Google Maps searches for direct businesses** (copy name + phone):
`foodstuff trading Deira`, `building materials trading Sharjah`,
`auto spare parts Sharjah industrial area`, `electronics wholesale Dubai`,
`FMCG distributor Ajman`, `hardware trading Al Ras`.

**LinkedIn searches:** `Accountant Tally United Arab Emirates`,
`Finance Manager trading company Dubai`.

**Free community lists:** Indian Business & Professional Council Dubai, Indian
Business & Professional Group Abu Dhabi, the IBPC Sharjah - member directories
and event attendee lists.

## 3. The rule for weeks 1-6: talk, don't sell

You have **zero UAE customers and no UAE reference.** So the first six weeks are
**30 conversations to find out if UAE businesses will pay** - before spending
eight weeks changing code.

A "yes" that counts is a **pilot commitment**: the business agrees to (a) connect
their Tally, (b) connect their WhatsApp, and (c) a call on day 30 to decide
whether to pay.

## 4. The messages - copy, paste, change the name

**To a UAE Tally partner (WhatsApp):**

> Hi [Name], I'm Lakshya - I build Tally integrations from India. With
> e-invoicing landing in July you'll be upgrading most clients to TallyPrime 7.2.
> Quick question: when your clients send payment reminders from Tally, who handles
> the replies - "pay Friday", "send statement", "cheque on the 20th"? I've built
> something that reads those replies, tracks every promise and tells the owner who
> to call each morning. I'm looking for 3 UAE businesses to pilot it free. Do you
> have a client who'd want that?

**To an accounting firm from the MoF list (WhatsApp or email):**

> Hi [Name], I saw [Firm] on the Ministry of Finance accredited list - you'll be
> onboarding SME clients for e-invoicing before July. Separate question: how many
> of your clients struggle with late payments from their own customers? I've built
> a Tally add-on that handles customer replies to payment reminders and tracks
> every promise. I'm looking for 3 UAE pilot businesses, free for 30 days. Worth a
> 10-minute call?

**To a trading business directly (WhatsApp):**

> Hi [Name], I'm Lakshya, I build software for businesses on Tally. Not selling
> anything yet - I'm speaking to 30 UAE trading businesses this month about one
> thing: when you send payment reminders, who handles the replies and the
> follow-up calls - you or your accountant? Could I ask you 5 questions on a
> 10-minute call?

**Email subject lines that work for this:** `Who handles the replies?` /
`Tally reminders - question` / `3 UAE pilots`.

**Day 3 follow-up:** *"Hi [Name], bumping this in case it got buried - 10 minutes
whenever suits you."*
**Day 7 follow-up (last):** *"Hi [Name], I'll stop here. If late payments come up,
I'm around."*

**Rules:** six lines maximum. No PDF before they reply. Send between **11:00 and
18:00 IST** (UAE is 1.5 hours behind, Monday-Friday). Never message the same
person twice in one day.

### The discovery call - ask these, in order, then shut up

1. When a customer pays late, what happens today - who does what?
2. Do you send reminders from Tally? What happens **after** you send them?
3. How many hours a week do you or your accountant spend on replies and calls?
4. How many customers buy on credit? How many are late right now?
5. Do you take post-dated cheques? What happens when one bounces?
6. If something read every reply, tracked every promise and told you each morning
   who to call - what would that be worth per month?

Then: **"Would you try it free for 30 days on your own Tally?"** Write down the
exact words they use - those words become your website and your video script.

## 5. The videos - make them only once the product really works

Do **not** fake a demo. Record from a real flow (the India customer's data with
permission and names blurred, or a demo Tally company). Tools: **OBS** (free) for
the screen, your phone for your face, **CapCut** (free) to edit.

**Video 1 - "What happens next" (90 seconds, record in week 4):**

| Time | Show | Say |
|---|---|---|
| 0-10s | A real WhatsApp reply: "will pay Friday" | "Tally sends the reminder. Here's what happens next." |
| 10-30s | ASVA logs the promise with its date on the owner's list | "ASVA reads the reply and writes down the promise." |
| 30-45s | Friday, no payment, a polite follow-up quoting the promise | "If Friday passes, it reminds them of their own promise." |
| 45-60s | Receipt booked in Tally; ASVA ticks the bill off | "The moment Tally shows the money, it stops." |
| 60-80s | The owner's morning WhatsApp: promised today, disputed, call these 4 | "Every morning you get one list: who to call." |
| 80-90s | Logo + "free 30-day pilot" | "From your own number. Reads Tally, never changes it." |

**Video 2 - Setup (4 minutes, record in week 10):** install the ASVA agent on the
Tally PC -> pick the company -> press "Connect WhatsApp" (Meta's own sign-up
window) -> choose which customers to follow up -> "your first morning list arrives
tomorrow."

**Video 3 - For partners (2 minutes, record in week 12):** what the client sees,
how the install takes five minutes, and what the partner earns (30% of the first
year, plus their own setup fee kept in full).

## 6. Prices - a test, not a promise

**UAE** (say these on calls; **do not publish until 3 businesses accept them**):

| Plan | Customers on credit | Price |
|---|---|---|
| Starter | up to 100 | **AED 249/month** |
| Growth | 101-250 | **AED 449/month** |
| Scale | 251-500 | **AED 749/month** |

- **Plus WhatsApp message charges, billed by Meta directly to the shop.** At about
  US$0.0157 per UAE utility message, 1,000 messages is roughly US$16 (AED 58).
  Say this up front - a surprise bill loses the customer.
- **Pay yearly: 10 months' price for 12.**
- **Pilot: 30 days free, no card.**
- **Partner commission: 30% of the first year**, paid when the customer pays.
  Partners keep 100% of any setup fee they charge.

Why each shop pays Meta itself: WhatsApp bans "debt collection". If all customers
sat under one ASVA account and Meta ever flagged it, **every customer would stop at
once.** One account per shop means one problem stays one problem.

**India:** keep the existing customer happy. No India sales push in these 16
weeks. The India prices from `STRATEGY-2026-11-02-iteration4-platform.md` stand for
later.

## 7. Getting paid

1. **Open a Skydo or Xflow business account** - it gives you UAE bank details, so a
   UAE business pays you like a local transfer and you receive rupees with a FIRA.
2. **Enable international payments on Razorpay** for customers who want to pay by
   card.
3. **Invoice in AED or USD**, marked "export of services", with your LUT number if
   you are GST-registered.
4. **Save every FIRA** in one folder. Your CA will ask.
5. Do **not** apply for a UAE payment gateway - they want a UAE company.

## 8. Meta WhatsApp API - step by step

0. **Your business must be registered** (Udyam at minimum). Meta checks documents
   against an exact legal name.
1. Create a **Meta Business Portfolio** in that exact legal name.
2. **Business verification:** Business Settings -> Security Centre. Upload the
   registration documents. Takes 1-10 working days - **start in week 1.**
3. At developers.facebook.com, create a **Business-type app** and add **WhatsApp**.
4. Register as a **Tech Provider** (free).
5. Submit **App Review** for `whatsapp_business_management` and
   `whatsapp_business_messaging`.
6. Build **Embedded Signup** into ASVA's onboarding - the shop clicks "Connect
   WhatsApp" and links its own number.
7. The **shop adds its own payment method** in its WhatsApp account. Meta bills
   the shop.
8. **Templates:** every reminder is a **utility** template carrying the invoice
   number, invoice date, amount, due date and the shop's name. No "legal", no
   "final notice", no discounts, no pressure. English first, Arabic reviewed by a
   native speaker.
9. Point the **webhooks** at ASVA so replies reach the bot.
10. Turn on the **template-category monitor** (a template quietly moved to
    "marketing" costs more and signals trouble).
11. In the business profile, describe ASVA's messages as **"invoice and payment
    notifications from your supplier."** Never "collections", never "recovery".

## 9. Legal to-do

- [ ] Register the business in India if it is not registered (Udyam; GST when needed)
- [ ] One call with a CA: export of services, GST/LUT, FIRA, the FEMA realisation period
- [ ] One call with a UAE lawyer, three questions only:
  1. Do a creditor's own reminders sent through software need a collection licence?
  2. Is a data-processing clause enough for UAE customer data stored in India (PDPL)?
  3. What is my VAT position if a customer is not VAT-registered?
- [ ] A one-page customer agreement: *"ASVA is software. You are the creditor.
      Messages go out in your name, from your number."* Plus a data-processing clause.
- [ ] Stop the WhatsApp prospecting message in `templates.py:338-345`

## 10. The 16 weeks - the to-do list

**Daily:** 2 hours building, 1.5 hours outreach and calls (11:00-18:00 IST),
30 minutes supporting the India customer.

| Week | Build | Sell / prove | Gate |
|---|---|---|---|
| **1** (9 Nov) | Register business; start Meta verification; 3 days fixing the India customer's delivery | Pull 40 UAE partners; load the 14 accounting firms; send **10** messages | |
| **2** | Meta Tech Provider + App Review; start the Cloud API transport | Send **20** messages; book calls | |
| **3** | Cloud API transport + Embedded Signup | **5** calls done | |
| **4** | Move the India customer onto Cloud API; delivery report | Record **Video 1**; **10** calls done | Delivery measured from here |
| **5** | Template monitor; opt-in records | **20** calls done; ask a partner for a UAE TallyPrime test company | |
| **6** | - | **30** calls done | **GATE B** |
| **7-9** | UAE port: phones, timezone, currency, pay page, legal off, English+Arabic templates, AED renewal | Keep 10 messages a week going; lawyer call | |
| **10** | Live test on a real UAE Tally company; fix | Record **Video 2** | |
| **11** | - | Onboard pilot 1 | **GATE C** |
| **12-13** | Daily check of pilot delivery and replies | Onboard pilots 2 and 3; record **Video 3** | |
| **14** | - | Day-30 call with pilot 1: ask for the yearly plan | |
| **15** | - | Day-30 calls with pilots 2 and 3 | |
| **16** (26 Feb) | - | Collect payments | **GATE D** |

## 11. The gates - when to stop

| Gate | Week | Pass | If it fails |
|---|---|---|---|
| **A** | 4-6 | India customer at **95%+ delivery for 14 days** on Cloud API | **Stop all selling.** Nobody, anywhere, should be sold a product that does not deliver |
| **B** | 6 | **3+ UAE businesses** committed to a pilot out of 30 conversations | **Do not port.** Stay India-only, and re-read the call notes for what they *would* pay for |
| **C** | 11 | ASVA reads a **real UAE TallyPrime company** correctly and sends to a +971 number | Fix before any pilot touches it |
| **D** | 16 | **2+ UAE businesses have paid** for a year | **Stop the UAE.** Keep the Cloud API work and the India customer; switch with evidence |

## 12. Worst-case numbers - believe these, not the hopeful ones

- **Week 16, worst case:** 0 paying UAE customers. You lose 16 weeks but keep a
  reliable product, a Meta-compliant WhatsApp layer and 30 real conversations.
- **Week 16, realistic:** 1-2 paying.
- **Year 1, realistic:** 8-12 UAE customers -> AED 3,600-5,400/month ->
  roughly ₹0.9-1.3 lakh/month.
- **₹1 crore profit a year** needs about **92** UAE customers. At ~20 new customers
  a year after year 1, that is **year 4 to 5** - and only if Gate D passes.

## 13. The three most likely ways this fails

1. **You skip Gate B and start porting in week 2** because building feels better
   than calling. That is exactly how ASVA was built the first time.
2. **Tally adds reply handling.** You cannot stop it. Speed and the PDC features
   are the only defence.
3. **The India customer leaves** before the delivery fix lands. Week 1 protects
   it.
