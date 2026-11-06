# Inbound kit: everything to paste, send and record

**Date:** 6 November 2026. **For:** Lakshya. These are drafts. Nothing has been
sent or submitted. Each needs your account or your voice. Plan and reasons:
`PLAN-2026-11-06-moat-rank-inbound.md`.

Order: publish the site (step 0), then the listings (1), then ask for reviews
(2), then the demo (3) and outreach (4). Steps 1 to 4 need no new code.

---

## 0. Publish the site (5 minutes, blocks everything else)

Wrangler on this laptop is signed in as lakshbetala15@gmail.com. The `asva`
Pages project lives on the Almmatix account (almmatix@gmail.com). In
`C:\Users\laksh\asva-website`:

```
npx wrangler logout
npx wrangler login              # sign in with almmatix@gmail.com
npx wrangler@4 pages deploy . --project-name asva --branch main
```

This publishes the corrected /compare and the three new pages:
- /tallyprime-whatsapp-reminders
- /asva-vs-credflow
- /asva-vs-takkada

Then tell Claude "site is live". Claude pings IndexNow for Bing and checks each
page.

Google: open Search Console for tryasva.com, submit `sitemap.xml`, and use
URL Inspection, then "Request indexing", on the four pages above. If the site
is not yet in Search Console, add it as a Domain property (a DNS TXT record in
Cloudflare).

## 1. Directory listings (one evening)

Create the vendor accounts yourself, with almmatix@gmail.com. Use the same text
everywhere.

| Directory | Where to list | Why |
|---|---|---|
| SoftwareSuggest | softwaresuggest.com/vendors, "Add a Product"; ask to be added to "Tally Mobile Apps" (5 products) and Accounts Receivable | Short list, so a real listing ranks |
| Techjockey | Vendor sign-up; category Accounts Receivable, startups list (19 products) | CredFlow there has 13 reviews |
| Capterra India | capterra.in, vendor listing; category Accounts Receivable | Free basic listing |
| Slashdot / SourceForge | Self-serve "Add your product"; Accounts Receivable, India | Free, fast |

**Name:** ASVA

**Tagline (80 characters):** WhatsApp payment reminders for Tally that read the reply and stop the chasing

**Short description (160 characters):** ASVA reads your TallyPrime outstanding,
sends polite WhatsApp reminders from your own number, reads replies and pauses
customers who promise or pay.

**Long description:**

> ASVA is payment follow-up for Indian distributors and wholesalers who sell on
> credit and keep their books in TallyPrime. It reads your outstanding bills from
> Tally and sends each customer one WhatsApp reminder at a time, from your own
> number, with a UPI pay link to your own UPI ID. Reminders are timed to the
> customer's credit days and to the days that customer usually pays, learned
> from their receipts in Tally. When a customer replies, ASVA reads it: text,
> payment screenshots and voice notes. A promise to pay pauses that customer
> until the date. A questioned bill pauses them. "Paid" pauses them while you
> check. You are told each time on WhatsApp. When you confirm a payment, ASVA
> posts the receipt into Tally. There are no reminders on your holidays and none
> for small leftovers. ASVA never replies to your customers in your name, and it
> never touches your money. Yearly plans from Rs 7,999 + GST include the WhatsApp
> messages. 15-day free trial.

**Features:**
- Tally outstanding sync.
- Own-number WhatsApp reminders.
- UPI pay link.
- Reply reading (text, screenshots, voice notes).
- Promise-to-pay holds.
- Dispute pause.
- Pay-day timing.
- Receipt posting to Tally.
- Morning and evening WhatsApp summary.
- Phone app.
- Customer reliability score.
- Formal reminder letter (owner-approved).

**Pricing:** Lite Rs 7,999 a year (100 customers who owe, 500 messages a month).
Collect Rs 10,999 (250, 1,500). Recover Rs 14,999 (500, 3,000). All + GST.
Extra 1,000 messages Rs 399.

**Deployment:** Windows app for the Tally PC, a cloud service, and a phone app
installed from the browser. **Languages:** English, Hinglish.
**Integrations:** TallyPrime, WhatsApp, UPI. **Support:** WhatsApp +91 93441 10272.

**Screenshots (5):** take them from the dev demo data, never a real shop
(`dev/RUN_DEV.bat`, `dev/SEED_DEV.bat`, `/m?token=dev-agent-token`):
1. Phone Today tab.
2. A party page showing "How they pay".
3. "Questioned a bill, paused".
4. The customer's pay page.
5. The desktop Today screen.

## 2. Ask for reviews (after each shop has had 2 good weeks)

Only shops that really use ASVA. No gifts, no discounts for a review, no
writing it for them. Directories remove paid reviews, and one found out costs
every listing.

English:
> Namaste {name} ji, ASVA has been following up your payments for a few weeks
> now. If it has helped, would you write two lines about it here? {link}. It
> takes 2 minutes and helps other shops like yours find us. If something is not
> working, tell me first and I will fix it. Thank you, Lakshya

Hinglish:
> Namaste {name} ji, ASVA kuch hafte se aapke payments follow up kar raha hai.
> Agar kaam aaya ho, to yahan 2 line likh dijiye: {link}. 2 minute lagenge aur
> aap jaise dukaan walon ko humein dhoondhne me madad hogi. Kuch theek nahi chal
> raha ho to pehle mujhe batayiye, main theek karunga. Dhanyavaad, Lakshya

Target: 10 reviews across SoftwareSuggest and Techjockey before 29 Jan 2027.

## 3. The 60-second Hindi demo

Shoot it on the dev demo data, phone screen recording plus your voice. No real
customer names or numbers anywhere.

| Time | Screen | Voice (Hindi) |
|---|---|---|
| 0-5 s | Tally outstanding, Rs 18 lakh | "Tally me 18 lakh baaki. Roz kaun yaad dilaye?" |
| 5-15 s | Customer's WhatsApp gets a reminder with a pay link, from the shop's own number | "ASVA aapke apne number se, har customer ko uski date par, ek polite reminder bhejta hai." |
| 15-30 s | The customer replies "Sir Monday pakka bhej dunga". Cut to the owner's phone: "Patel Agencies promised by 9 Nov, paused" | "Customer ne jawab diya, to ASVA padhta hai. Monday tak usse koi message nahi. Aapko turant pata chalta hai." |
| 30-40 s | A voice note "bill me rate galat hai". Owner's phone: "Questioned a bill, paused" | "Voice note bhi samajhta hai. Bill par sawaal hai? Chasing ruk jaati hai, jab tak aap baat na kar lein." |
| 40-50 s | Party page, "Usually pays: 1st to 7th of the month" | "Aur ye seekhta hai ki kaun customer kab paisa deta hai, us din se pehle yaad dilata hai." |
| 50-60 s | End card: tryasva.com, 15 days free, "Tally sends reminders. ASVA listens." | "TallyPrime ke saath. 15 din free. tryasva.com" |

Cut four 15-second shorts from it: scenes 2, 3, 4 and 5, each with the end card.

## 4. Outreach messages (you send them, from your own accounts)

**Tally educators on YouTube** (Tally Guruji, Accounts Advice, SK Learning, via
the email on their channel's About page):
> Subject: A WhatsApp-reminder demo your viewers keep asking about
>
> Hi {name}, I make ASVA, a TallyPrime add-on for distributors. Your viewers ask
> how to send payment reminders from Tally on WhatsApp. TallyPrime's own feature
> sends them, but by Tally's help page it cannot schedule them or read replies.
> ASVA does both, from the shop's own number. Here is a 60-second demo: {link}.
> If it helps your audience, I can give you a free year for your own business
> and set up a test company for a video. No script and no payment asked, just an
> honest look. Lakshya, ASVA (tryasva.com)

**Tally partners** (from `almmatix_sales_leads/out/asva_tally_resellers.csv`;
after the 29 Jan gate):
> Namaste {name} ji, I make ASVA, WhatsApp payment follow-up for Tally clients.
> Your clients who sell on credit pay you Rs 2,999 for setup, and you get 10% of
> every year they renew. I do your first 3 installs with you. Can I show you in
> 15 minutes? Demo: {link}. Lakshya

**AI Accountant's "Tally WhatsApp" article** (aiaccountant.com/blog/tally-whatsapp,
updated 18 Aug 2026; contact via the site):
> Hi, your Tally WhatsApp guide says your bot does not send reminders and points
> readers to TallyPrime's own feature or TDLs. For readers who want reminders
> sent on a schedule from their own number, with replies handled, ASVA does
> that: tryasva.com/tallyprime-whatsapp-reminders. If it fits, a line in the
> article would help them. Happy to answer any question. Lakshya, ASVA

## 5. Record where leads come from (every Monday, 10 minutes)

Every website button pre-fills a tagged message, for example "I want to try
ASVA (TallyPrime guide)", "(vs CredFlow page)" or "(vs Takkada page)". The pay
page link carries `?ref=pay`. Keep one line per lead in a sheet:

| Date | Name | Came from (the tag) | Trial started | Paid |
|---|---|---|---|---|

Also each Monday:
- Search Console clicks for the four new pages and the queries "tally whatsapp
  payment reminder" and "outstanding payment reminder tally".
- Directory profile views.
- Review count.
